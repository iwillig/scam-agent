Records and privacy
===================

Chat sessions and local evaluation records use SQLite through SQLAlchemy. The
default database is ``$XDG_DATA_HOME/scam/scam.sqlite3``, or
``~/.local/share/scam/scam.sqlite3`` when ``XDG_DATA_HOME`` is unset. On POSIX,
SCAM requires the database and its final directory to be private and owned by
the current user. Protect parent directories, backups, and SQLite sidecar
files too. Filesystem permissions are not encryption.

Records can include prompts, instructions, tool arguments, file contents,
outputs and other sensitive information. Provider-side logging and retention
are separate. Do not deliberately place credentials in configuration or task
text. There is no automatic retention or deletion policy.

Batch trajectories
------------------

``scam-agent run --output PATH`` opts into a JSON trajectory. The file is updated
during the run and overwritten if it exists. Protect its directory and review
the file before sharing. The inherited fields include ``trajectory_format``,
``info``, and ``messages``.

The additive ``scam_record.version`` is 1. It includes ``started_at_unix``,
``elapsed_seconds``, ``outcome``, ``model_calls``, input/output usage totals,
and ``estimated_cost``. Usage is null when unavailable; estimated cost is null
unless complete usage and nonzero input and output prices are available.
The ``info`` and ``messages`` fields hold configuration, status, actions and
observations. A trajectory can represent an incomplete run and is not a
resume mechanism.

Optional LLM response logging is separate and disabled by default. When
enabled it also stores sensitive provider interactions. Chat disables this
separate log and batch trajectory output.
