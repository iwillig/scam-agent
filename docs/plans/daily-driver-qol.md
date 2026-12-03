# Plan: daily-driver quality of life

**Status:** In progress. Track each item with the checkboxes below; move
completed items to the stage's done list rather than deleting them.

## Goal and scope

Make SCAM usable as a daily coding agent while keeping one agent
implementation shared by chat, run, and evaluation. Every interactive
improvement must be observable in JSON trajectories and evaluation records so
the same agent can be measured, not a second batch-only variant.

Explicitly out of scope: a security sandbox, hard preemption of running model
calls or tools, and Pi feature parity.

## Baseline findings

- Chat, plain `run`, and evaluation already share one core loop
  (`DefaultAgent`). `InteractiveAgent` adds display sinks and cooperative
  stopping; evaluation uses the plain core.
- A TTY `run` uses a different path: `SupervisedAgent` runs an
  `InteractiveAgent` in a killable subprocess (`live_worker`) and the live
  view re-parses display strings by prefix (`[model:`, `[tokens]`,
  `[tools]`, `[tool]`). Display changes can silently break this view.
- Chat disables input while a turn runs; steering and queued follow-ups are
  not implemented. Stop is cooperative.
- Failed or stopped sessions cannot be resumed; `/new` is required by design
  to avoid replaying uncertain tool calls.
- Evaluation records store model calls, estimated cost, and messages, but not
  structured progress events, so interactive behavior is not measurable.

## Implementation stages

### 1. Structured core event stream

- [x] Add a bounded, thread-safe event log and optional sink to
  `DefaultAgent` (`emit_event`), cleared at the start of each run.
- [x] Emit events from the core: `model_call_start`, `model_call_end` (with
  usage), `tool_start`, `tool_end` (with returncode, or `interrupted` when a
  submit sentinel or user interruption ends the flow), `limit_exceeded`,
  `format_error`, `user_interrupt`, and `run_end`.
- [x] Record `events` and `events_omitted` in `scam_record` and in each
  evaluation case. Events contain names and status codes, not tool output.
- [x] Document the fields in `docs/records.rst`, `docs/evaluation.rst`, and
  the README.
- [x] Accept a submit-sentinel interruption as a completed tool: emit
  `tool_end` with `interrupted: true` before re-raising the flow exception.
- [x] Emit `run_end` at the end of `_run_loop` and re-save the trajectory so
  the JSON includes the complete event list.

Known limitation: the `SupervisedAgent` cancel path kills the worker process
group, so an interrupted subprocess run cannot record its final events; the
parent reports `UserInterruption` without an event log.

### 2. Consume events in the interfaces

- [x] Emit the events the views need: `usage` (cumulative totals with a
  preformatted display line), `run_summary` (tool calls and run totals),
  `model_stream` (transient, sink-only, not recorded in the bounded log),
  and a `target` field on `tool_start`.
- [x] Route the chat status and token/tool summary lines through the events
  instead of matching display-string prefixes.
- [x] Route the live view through events; forward events from the
  `live_worker` subprocess through `SupervisedAgent` as `type: event` lines.
- [x] Keep the plain `--no-live` output readable: strings are emitted there
  as before, with the same caps.
- [x] Add stop-request and queued-input events so runs record why they ended
  and what arrived during execution: `user_interrupt` covers stops,
  `input_queued` and `input_delivered` cover mid-turn requests, and queue
  counts live in the chat session record as `inputs_from_queue`.

### 3. Queued follow-ups and steering

- [x] **3a. Queueing:** let chat accept input while a turn runs; queue
  submitted prompts in order and run the next one when the current turn
  reaches a safe boundary.
- [x] Queue safety rules: never run a queued prompt while a tool or model
  call is in flight; hold (do not run) the queue after a failed turn or a
  stop request; `/new` clears it.
- [x] Record queue usage in the saved chat session
  (`inputs_from_queue`). Queue counts live in the session record rather than
  in trajectory events: `run()` clears the event log at the start of each
  turn, and evaluation has no interactive queue to measure.
- [x] Tests: queued requests run in order after the current turn, commands
  are rejected while a turn runs, the queue is held after a failure or a
  stop request, `/new` clears it, and the session record counts queue-sourced
  inputs.
- [x] **3b. Steering:** deliver a queued user message to the model between
  steps of the running turn, built in the shared core so `run --interactive`
  can use it later, not as a chat-only hook. A mid-turn request steers when a
  boundary arrives in time and runs as a follow-up turn otherwise.
- [x] Steering tests: delivery between steps (including a submission from
  another thread while a model call is running), in-order delivery of several
  requests, discard of stale input at run start, `input_delivered` recorded
  in trajectories, held queues after failure or stop, and `/new` clearing
  both the UI queue and the agent inbox. Message ordering in stored sessions
  is covered by the existing session-safety tests.

### 4. Recovery and limit UX

- [x] Show remaining step, time, and cost budget as events rendered by the
  chat and run views: the core emits a `budget` event before each model
  call, chat shows it in the status line, and the live view adds it to the
  elapsed line.
- [x] Reconsider whether a failed-but-clean turn can resume without replaying
  tool calls: implemented. A returned run (any exit status: submission, stop,
  limit stop, repeated format error) ends at a safe boundary with a complete
  tool record, so chat follow-ups and `--resume` now accept it. Errors,
  crashes, and storage failures still block; queued requests drain only
  after a Submitted turn.

### 5. Usability testing and evaluation feedback

- [x] Provide the checked-in example suite `evals/coding-basics.yml` (create
  a file, fix a failing module, edit a configuration value, add a function)
  with offline tests proving each check fails before and passes after the
  intended solution, a `just eval` recipe, and `docs/plans/usability-log.md`
  for recording friction.
- [ ] Run a small real-task pass (bug fix, feature change, navigation,
  multi-turn chat with resume) in disposable workspaces; log friction in the
  usability log. This pass makes live model calls, so run it with a
  configured provider: `just eval` plus manual chat and run sessions.
- [ ] Turn recurring friction from the log into evaluation cases under
  `evals/` so regressions surface through `eval run` rather than by hand.
- [x] Keep one agent: chat behavior changes update the core, and
  trajectory/evaluation records show the difference. Verified by the event
  and provenance pipeline; ongoing practice.

## Verification

- [x] `just check` (lint, format, typecheck, offline tests) passes for each
  stage.
- [x] `just docs` passes; trajectory and evaluation documentation mention
  each new field when it lands.
- [x] New behavior has offline tests with fake models; no live provider
  calls. (Live evaluation runs of the checked-in suite are separate, opt-in,
  and user-driven.)
