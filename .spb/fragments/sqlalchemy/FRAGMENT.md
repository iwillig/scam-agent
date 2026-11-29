## SQLAlchemy and storage

SCAM uses SQLAlchemy 2.x Core with SQLite, not an ORM. Inspect `scam/storage.py` and storage tests before changing persistence. Use the existing table metadata and SQLAlchemy expressions with bound values; do not interpolate user input into SQL. Follow the existing `engine.begin()` transaction pattern for writes and scoped connections for reads. Preserve database privacy checks, JSON record handling, and schema-version validation.

Use isolated temporary databases in tests. Cover persistence, errors, and compatibility for schema changes. Do not modify a user's live database or introduce a migration without understanding and documenting the compatibility impact.

The authoritative table definitions (`sessions` and `evaluations`), `SCHEMA_VERSION`, default path, and initialization are in `scam/storage.py`. The default database is `$XDG_DATA_HOME/scam/scam.sqlite3`, or `~/.local/share/scam/scam.sqlite3` if unset or empty. Inspect definitions in source first; if runtime inspection is needed, use a temporary database or an explicitly authorized read-only connection. Stored records can contain private data: avoid printing them or exposing them in logs.
