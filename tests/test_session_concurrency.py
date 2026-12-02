import sqlite3
import threading
from contextlib import closing

import pytest
from sqlalchemy import event

from scam.storage import SCHEMA_VERSION, SessionConflictError, Storage


def test_storage_closes_connections_after_reads_and_writes(tmp_path):
    storage = Storage(tmp_path / "private" / "db")
    closed = []
    event.listen(
        storage.engine, "close", lambda connection, record: closed.append(True)
    )

    session = storage.start_session(tmp_path, "fake")
    assert len(closed) == 1
    storage.get_session(session)
    assert len(closed) == 2
    with pytest.raises(KeyError):
        storage.save_session("missing", "Submitted", {})
    assert len(closed) == 3


def test_competing_claims_and_stale_writer(tmp_path):
    path = tmp_path / "private" / "db"
    first, second = Storage(path), Storage(path)
    session = first.start_session(tmp_path, "fake")
    barrier = threading.Barrier(2)
    owners = []

    def claim(storage):
        barrier.wait()
        try:
            owners.append(storage.claim_session(session, 0, "running", {}))
        except SessionConflictError:
            owners.append(None)

    threads = [threading.Thread(target=claim, args=(s,)) for s in (first, second)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    owner = next(item for item in owners if item is not None)
    assert owners.count(None) == 1
    revision = first.save_session(
        session, "Submitted", {"conversation": []}, owner=owner
    )
    with pytest.raises(SessionConflictError):
        second.claim_session(session, 0, "running", {})
    new_owner = second.claim_session(session, revision, "running", {})
    with pytest.raises(SessionConflictError):
        first.save_session(session, "Submitted", {}, owner=owner)
    with pytest.raises(SessionConflictError):
        first.save_session(session, "Submitted", {})
    assert first.get_session(session)["owner"] == new_owner
    # A version 1 process may still have an open SQLite connection after upgrade.
    with pytest.raises(sqlite3.IntegrityError, match="session revision required"):
        with closing(sqlite3.connect(path)) as legacy, legacy:
            legacy.execute(
                "UPDATE sessions SET status='Submitted' WHERE id=?", (session,)
            )


def test_migrates_v1_without_losing_records(tmp_path):
    directory = tmp_path / "private"
    directory.mkdir(mode=0o700)
    path = directory / "db"
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.executescript("""
        CREATE TABLE sessions (id VARCHAR PRIMARY KEY, cwd TEXT NOT NULL,
          model TEXT NOT NULL, status VARCHAR NOT NULL, created_at VARCHAR NOT NULL,
          updated_at VARCHAR NOT NULL, record TEXT NOT NULL);
        CREATE TABLE evaluations (id VARCHAR PRIMARY KEY, created_at VARCHAR NOT NULL,
          record TEXT NOT NULL);
        INSERT INTO sessions VALUES ('id', '/tmp', 'fake', 'Submitted', 'a', 'b', '{}');
        PRAGMA user_version = 1;
        """)
    path.chmod(0o600)
    storage = Storage(path)
    saved = storage.get_session("id")
    assert saved["revision"] == 0
    assert saved["status"] == "Submitted"
    with storage.engine.connect() as connection:
        assert (
            connection.exec_driver_sql("PRAGMA user_version").scalar_one()
            == SCHEMA_VERSION
        )


def test_open_v1_connection_cannot_update_after_upgrade(tmp_path):
    directory = tmp_path / "private"
    directory.mkdir(mode=0o700)
    path = directory / "db"
    with closing(sqlite3.connect(path)) as legacy:
        with legacy:
            legacy.executescript("""
            CREATE TABLE sessions (id VARCHAR PRIMARY KEY, cwd TEXT NOT NULL,
              model TEXT NOT NULL, status VARCHAR NOT NULL, created_at VARCHAR NOT NULL,
              updated_at VARCHAR NOT NULL, record TEXT NOT NULL);
            INSERT INTO sessions VALUES ('id', '/tmp', 'fake', 'Submitted', 'a', 'b', '{}');
            PRAGMA user_version = 1;
            """)
        path.chmod(0o600)
        storage = Storage(path)
        owner = storage.claim_session("id", 0, "running", {})
        with pytest.raises(sqlite3.IntegrityError, match="session revision required"):
            with legacy:
                legacy.execute(
                    "UPDATE sessions SET status = 'Submitted' WHERE id = ?", ("id",)
                )
        assert storage.get_session("id")["owner"] == owner
        assert storage.get_session("id")["status"] == "running"


def test_failed_migration_rolls_back(tmp_path):
    directory = tmp_path / "private"
    directory.mkdir(mode=0o700)
    path = directory / "db"
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.executescript(
            "CREATE TABLE sessions (owner VARCHAR); PRAGMA user_version = 1;"
        )
    path.chmod(0o600)
    with pytest.raises(Exception):
        Storage(path)
    with closing(sqlite3.connect(path)) as connection, connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 1
        assert [
            row[1] for row in connection.execute("PRAGMA table_info(sessions)")
        ] == ["owner"]


def test_unsupported_database_version_is_not_changed(tmp_path):
    directory = tmp_path / "private"
    directory.mkdir(mode=0o700)
    path = directory / "db"
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute("PRAGMA user_version = 999")
    path.chmod(0o600)
    with pytest.raises(
        ValueError, match="Unsupported SCAM database schema version: 999"
    ):
        Storage(path)
    with closing(sqlite3.connect(path)) as connection, connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 999


def test_running_session_is_not_reclaimed_after_reopen(tmp_path):
    path = tmp_path / "private" / "db"
    first = Storage(path)
    session = first.start_session(tmp_path, "fake")
    first.claim_session(session, 0, "running", {"pending_task": "task"})
    reopened = Storage(path)
    current = reopened.get_session(session)
    assert current["status"] == "running"
    with pytest.raises(SessionConflictError):
        reopened.claim_session(session, current["revision"], "running", {})
