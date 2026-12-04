# Research: SCAM integration with Herdr

## Scope and evidence

This note compares SCAM in this checkout with Herdr's documented stable
interface for version 0.9.5. The installed `herdr --version` also reports
0.9.5. This is source and documentation research, not an end-to-end test in
a Herdr pane. No changes were made to the running Herdr session or SCAM's
database.

## How integration works

Herdr offers two different paths:

1. For agents Herdr knows, it detects a process and applies screen detection
   rules. A separately installed integration can supply session identity and,
   for some agents, authoritative state.
2. An agent can report its own state and resume command through Herdr's CLI or
   socket API. Herdr says this does not require native process detection or a
   Herdr change. This is the better starting point for SCAM: its Textual screen
   can change independently of the underlying agent state.

Herdr's 0.9.5 agent documentation says local detection manifests override
rules for known agents; they do not register a new agent. SCAM is not in the
published supported-agent lists. A manifest alone is therefore not the
supported route to add SCAM. The installed `herdr agent start --help` also
lists built-in kinds and does not list SCAM; self-reporting should not be
assumed to add a new `agent start --kind` value.

Sources: [Herdr agents, v0.9.5](https://raw.githubusercontent.com/herdrdev/herdr/v0.9.5/docs/next/website/src/content/docs/agents.mdx),
[Herdr integrations, v0.9.5](https://raw.githubusercontent.com/herdrdev/herdr/v0.9.5/docs/next/website/src/content/docs/integrations.mdx),
[adding Herdr support, v0.9.5](https://raw.githubusercontent.com/herdrdev/herdr/v0.9.5/docs/next/website/src/content/docs/add-herdr-support.mdx).

## Reporting contract

The official agent-author guide specifies:

- Act only when `HERDR_ENV=1` and `HERDR_PANE_ID`, `HERDR_BIN_PATH`, and
  `HERDR_SOCKET_PATH` are set. Otherwise do nothing.
- Invoke `"$HERDR_BIN_PATH" pane report-agent "$HERDR_PANE_ID"` with a stable
  unique `--source`, a SCAM `--agent` label, and `--state idle`, `working`,
  or `blocked`. Do not use the reserved `herdr:` source prefix.
- Report `working` at turn start, `idle` when ready for input, and `blocked`
  when a user decision is needed. A block can include `--message`.
- Optional `--seq` values must increase across reports, agent sessions, and
  agent restarts for the source. Herdr ignores stale values. A timestamp is
  suggested by the guide, but a design must account for collisions and clock
  changes, especially with concurrent or delayed reporters.
- Send a resume command in the report after `--`, or separately with
  `pane report-agent-session` after acquiring the pane. Herdr requires a plain
  command name on PATH, no apostrophes or control characters in arguments,
  at most 64 arguments and 8 KiB total. An invalid resume command rejects the
  report, so it must not prevent state reporting.
- Release with `pane release-agent` on actual exit, not on a session switch.
  Herdr documents shell-prompt cleanup as a fallback, not a substitute.
- Keep reports off the critical path, use short timeouts, ignore failures, and
  discard obsolete queued states. Resume commands require Herdr 0.9.2 or later.

The CLI is the portable option. The same guide documents a direct socket API
for applications that need it; direct IPC needs separate compatibility and
platform investigation. Source: [Herdr agent-author guide, v0.9.5](https://raw.githubusercontent.com/herdrdev/herdr/v0.9.5/docs/next/website/src/content/docs/add-herdr-support.mdx).

## Fit with SCAM

- SCAM has no Herdr-specific code in the tracked source found by searching for
  `herdr` and `herder`. Its installed entry point is `scam-agent`; the Pipenv
  development command can instead launch Python through `python -m scam`
  (`pyproject.toml`, `Pipfile`). Self-reporting avoids relying on the observed
  process name, but has not yet been tested with either launch form.
- `AgentChat.on_mount` is a candidate for initial idle reporting.
  `_begin_turn` sets `busy` after the storage claim succeeds; that is a
  candidate for working. `on_turn_finished` saves the session and then may
  start queued work. Avoid a false idle transition between queued turns and
  report idle only after the final relevant state is known. A failed save or
  agent error changes what the user can do and needs an explicit state policy.
  `/new` replaces session state without exiting. Quit can occur through more
  than one path, so release belongs in a common lifecycle cleanup path.
  These are design candidates, not verified integration behavior
  (`scam/agent/chat_view.py`).
- Chat creates a database session on the first turn, not at app startup.
  `/new` clears its session ID. Session records can be resumed only after a
  safe boundary with a saved model conversation, and `chat --resume` checks
  the working directory and model. The existing `scam-agent --config FILE
  chat --agent NAME --model MODEL --cwd DIR --resume ID` option ordering
  matters: `--config` belongs before `chat`. See `scam/agent/cli.py` and
  `scam/agent/chat_view.py`.
- Do not advertise an unsafe or stale resume ID during a running turn, after
  `/new`, or after a failed save. The protocol's exact method for clearing or
  replacing a previously reported resume command needs verification before
  implementation. Herdr restart while a turn is running is especially
  important: SCAM intentionally rejects running sessions, so automatic restore
  cannot promise to recover an interrupted turn. A fresh-chat fallback must
  not silently claim that the prior conversation was recovered.
- SCAM's chat says tools run without approval. Do not equate ordinary user
  input, stopped turns, queued input, or errors with Herdr `blocked` without
  defining and testing what user decision is required. A stopped or failed
  session may still need attention, but its semantics should not be guessed.
- `run` has a separate live-view/supervised-worker path and may transition
  into chat. Decide whether initial support covers only chat or also `run`;
  do not report duplicate lifecycle owners from both parent and child
  (`scam/agent/cli.py`, `scam/agent/live_worker.py`).

## Suggested next steps

1. Confirm the user's exact launch command and failure symptoms. Reproduce in
   a disposable named Herdr session; inspect `herdr pane get`, `herdr agent
   list`, and `herdr agent explain`. Do not read or change the user's existing
   panes or database for a test.
2. Implement a small optional reporter with injected environment and process
   runner. Test missing environment, missing binary, errors, timeout, ordering,
   release, and operation outside Herdr. Do not expose prompt text, tool output,
   credentials, or other private record data in reports.
3. Add chat lifecycle tests using existing fake-agent fixtures. Cover initial
   idle, work, queued turns, stopping, error, `/new`, and all exits. Keep UI
   reporting separate from the shared agent core and its evaluation behavior.
4. Design and test resume separately: safe saved session, model/config/cwd
   options, unavailable session, invalid argv, `/new`, interrupted run, and
   restart while working. Prefer no claimed restore over a misleading restore.
5. Run the offline suite and a manual end-to-end check in a disposable named
   session with a temporary data directory and fake model. Verify status,
   wait behavior, cleanup, and only then test restart/restore. The official
   guide gives the isolated named-session procedure.

Open questions: which SCAM modes the user needs, whether restore is required in
the first iteration, and whether their Herdr environment exposes all four
variables. None has been verified in the user's actual pane.
