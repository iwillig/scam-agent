"""Private SQLite storage for agent sessions and evaluation records."""

import json
import os
import stat
import uuid
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import (
    Column,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    create_engine,
    select,
)
from sqlalchemy.engine import URL
from sqlalchemy.pool import NullPool

metadata = MetaData()
sessions = Table(
    "sessions",
    metadata,
    Column("id", String, primary_key=True),
    Column("cwd", Text, nullable=False),
    Column("model", Text, nullable=False),
    Column("status", String, nullable=False),
    Column("created_at", String, nullable=False),
    Column("updated_at", String, nullable=False),
    Column("record", Text, nullable=False),
    Column("revision", Integer, nullable=False, server_default="0"),
    Column("owner", String, nullable=True),
)
evaluations = Table(
    "evaluations",
    metadata,
    Column("id", String, primary_key=True),
    Column("created_at", String, nullable=False),
    Column("record", Text, nullable=False),
)
SCHEMA_VERSION = 2


class SessionConflictError(ValueError):
    """A session changed or is owned by another turn."""


def default_path():
    root = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return root / "scam" / "scam.sqlite3"


def _now():
    return datetime.now(timezone.utc).isoformat()


class Storage:
    def __init__(self, path=None):
        self.path = Path(path or default_path()).expanduser().absolute()
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        if os.name == "posix":
            info = self.path.parent.stat()
            if info.st_uid != os.getuid() or info.st_mode & 0o077:
                raise PermissionError(
                    f"Database directory must be private: {self.path.parent}"
                )
        flags = os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(self.path, flags, 0o600)
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or (
                os.name == "posix"
                and (info.st_uid != os.getuid() or info.st_mode & 0o077)
            ):
                raise PermissionError(
                    f"Database must be a private regular file: {self.path}"
                )
        finally:
            os.close(fd)
        # Close each SQLite connection when its read or transaction ends.
        self.engine = create_engine(
            URL.create("sqlite", database=str(self.path)), poolclass=NullPool
        )
        with self.engine.begin() as connection:
            # SQLite otherwise may commit DDL outside the migration transaction.
            connection.exec_driver_sql("BEGIN IMMEDIATE")
            version = connection.exec_driver_sql("PRAGMA user_version").scalar_one()
            if version not in (0, 1, SCHEMA_VERSION):
                raise ValueError(f"Unsupported SCAM database schema version: {version}")
            if version == 1:
                connection.exec_driver_sql(
                    "ALTER TABLE sessions ADD COLUMN revision INTEGER NOT NULL DEFAULT 0"
                )
                connection.exec_driver_sql(
                    "ALTER TABLE sessions ADD COLUMN owner VARCHAR"
                )
            metadata.create_all(connection)
            # Reject writes from older clients that were opened before upgrade.
            connection.exec_driver_sql("""
                CREATE TRIGGER IF NOT EXISTS sessions_require_revision
                BEFORE UPDATE ON sessions
                WHEN NEW.revision != OLD.revision + 1
                BEGIN
                    SELECT RAISE(ABORT, 'session revision required');
                END
            """)
            if version != SCHEMA_VERSION:
                connection.exec_driver_sql(f"PRAGMA user_version = {SCHEMA_VERSION}")

    def start_session(self, cwd, model):
        session_id = uuid.uuid4().hex
        now = _now()
        with self.engine.begin() as conn:
            conn.execute(
                sessions.insert().values(
                    id=session_id,
                    cwd=str(cwd),
                    model=str(model),
                    status="new",
                    created_at=now,
                    updated_at=now,
                    record="{}",
                )
            )
        return session_id

    def claim_session(self, session_id, revision, status, record):
        """Atomically claim a new or completed session at the expected revision."""
        owner = uuid.uuid4().hex
        with self.engine.begin() as conn:
            result = conn.execute(
                sessions.update()
                .where(
                    sessions.c.id == session_id,
                    sessions.c.revision == revision,
                    sessions.c.status.in_(["new", "Submitted"]),
                    sessions.c.owner.is_(None),
                )
                .values(
                    status="running",
                    owner=owner,
                    revision=revision + 1,
                    updated_at=_now(),
                    record=json.dumps(record, default=repr),
                )
            )
            if result.rowcount != 1:
                raise SessionConflictError("Session changed or is already running")
        return owner

    def save_session(self, session_id, status, record, *, owner=None):
        payload = json.dumps(record, default=repr)
        with self.engine.begin() as conn:
            condition = (
                sessions.c.owner == owner if owner else sessions.c.owner.is_(None)
            )
            result = conn.execute(
                sessions.update()
                .where(sessions.c.id == session_id, condition)
                .values(
                    status=status,
                    updated_at=_now(),
                    record=payload,
                    revision=sessions.c.revision + 1,
                    owner=owner if status == "running" else None,
                )
                .returning(sessions.c.revision)
            )
            revision = result.scalar_one_or_none()
            if revision is None:
                if (
                    conn.execute(
                        select(sessions.c.id).where(sessions.c.id == session_id)
                    ).first()
                    is None
                ):
                    raise KeyError(session_id)
                raise SessionConflictError("Session is owned by another turn")
            return revision

    def get_session(self, session_id):
        with self.engine.connect() as conn:
            row = (
                conn.execute(select(sessions).where(sessions.c.id == session_id))
                .mappings()
                .one_or_none()
            )
        if row is None:
            raise KeyError(session_id)
        return dict(row) | {"record": json.loads(row["record"])}

    def list_sessions(self):
        with self.engine.connect() as conn:
            return [
                dict(row)
                for row in conn.execute(
                    select(
                        sessions.c.id,
                        sessions.c.cwd,
                        sessions.c.model,
                        sessions.c.status,
                        sessions.c.updated_at,
                    ).order_by(sessions.c.updated_at.desc())
                ).mappings()
            ]

    def save_evaluation(self, record):
        run_id = uuid.uuid4().hex
        with self.engine.begin() as conn:
            conn.execute(
                evaluations.insert().values(
                    id=run_id, created_at=_now(), record=json.dumps(record)
                )
            )
        return run_id

    def get_evaluation(self, run_id):
        with self.engine.connect() as conn:
            value = conn.execute(
                select(evaluations.c.record).where(evaluations.c.id == run_id)
            ).scalar_one()
        return json.loads(value)
