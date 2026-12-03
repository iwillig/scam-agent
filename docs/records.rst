Records and privacy
===================

Chat sessions and local evaluation records use SQLite through SQLAlchemy. The
default database is ``$XDG_DATA_HOME/scam/scam.sqlite3``, or
``~/.local/share/scam/scam.sqlite3`` when ``XDG_DATA_HOME`` is unset. On POSIX,
SCAM requires the database and its final directory to be private and owned by
the current user. Protect parent directories, backups, and SQLite sidecar
files too. Filesystem permissions are not encryption.

Opening a version 1 database upgrades it to schema version 2. Back up the
private database before upgrading. Older SCAM versions reject version 2; use a
backup to return to an older version. A running turn claims its session in the
database. Competing or stale clients cannot overwrite it. After a crash, a
running session remains unsafe to resume; it is not reclaimed automatically.
A session whose turn returned at a safe boundary — any exit status, including
a stop or a limit stop — keeps a complete tool record and can be resumed or
continued. If saving fails after a tool has run, its changes may already have
happened. SCAM stops the turn and blocks continuation or resume of that
session. Inspect any side effects before starting a new session; SCAM does
not undo them.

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

``scam_record`` also includes a bounded ``events`` list of structured run
milestones: model calls with token usage and remaining step, time, and cost
allowances, tool starts and completions (including tool flows ended by a
submit sentinel), limit stops, format errors, user interruptions, and
delivered user input. ``events_omitted`` counts older events dropped when
the configured ``event_log_limit`` is reached. Events contain names,
counters, and status codes, not tool output.

Prompt provenance
-----------------

New prompt provenance records use version 2. They include available catalog
identity, source and component hashes, instruction paths and hashes, the final
system-message hash, package versions, model, protocol, and tool metadata.
They do not add prompt text or template variable values to provenance. The
existing messages and trajectory configuration can still contain sensitive
content. Paths and names can also be sensitive, and hashes are not encryption.

An artifact's source and component identities are claims from its manifest;
artifact verification checks the rendered bytes, not those source files or the
manifest's author. Missing legacy metadata remains unknown. Older records are
still readable and evaluation comparisons warn about unavailable or differing
fields. Keep records private and review them before sharing.

The exact ``system_sha256`` always hashes the message sent to the model. New
records also contain a comparison hash that normalizes workspace paths only in
SCAM-generated instruction headers. Prompt text, instruction contents and
external instruction paths are not normalized. Matching comparison hashes do
not mean the exact messages or full run inputs are identical. Older records may
not have this comparison hash.

Optional LLM response logging is separate and disabled by default. When
enabled it also stores sensitive provider interactions. Chat disables this
separate log and batch trajectory output.
