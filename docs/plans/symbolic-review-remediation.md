# Plan: address the Symbolic-guided review

**Status:** Implemented. Offline tests, type checking, lint, and documentation build passed. The full format check is blocked by a pre-existing uncommitted formatting change in `tests/test_prompt_session_safety.py`; the changed Python files pass formatting.

## Goal and constraints

Improve local command lifecycle handling and the reliability of evaluation
results. The review used Symbolic to find relevant code, then checked source and
tests. It reproduced the first three issues with temporary files and fake agents.
The setup-error finding came from source inspection and needs a regression test.

Keep existing evaluation records readable. Prefer additive result fields and
avoid a database schema migration unless it is demonstrably required. Do not
use a real user database or call a live provider in tests. Local commands and
checks are not sandboxed; none of these changes should claim otherwise.

## 1. Handle background processes after command exit

**Files:** `scam/agent/environments.py`, related local execution tests and
safety documentation.

- [x] Add a POSIX regression test for a command that starts a background child
   with redirected output and then exits. Use a temporary marker and bounded
   synchronization. Ensure test cleanup kills any child even on failure.
- [x] Define the command lifecycle: background work in the command's process
   group should not continue after the tool call returns. Investigate process
   group cleanup after both successful exit and timeout. Preserve the shell's
   exit status, bounded output, and existing timeout observations.
- [x] Handle races and already-exited processes safely. Do not signal the agent's
   own process group. Check the interaction with Docker execution and the
   supervised worker's cancellation path before sharing any helper.
- [x] Test successful foreground commands, normal failures, timeout with partial
   output, a child holding the output pipe, and redirected background work.
   Document the non-POSIX limitation; non-POSIX process behavior was not
   tested in this environment.
- [x] Document that process-group cleanup is best effort, not isolation: a child
   can escape the group, delegate work, or cause remote side effects. Do not
   promise that all descendants or external work can be stopped.

## 2. Show evaluation limits in comparisons

**Files:** `scam/evaluation.py`, evaluation and CLI tests,
`docs/evaluation.rst`.

- [x] Add `limits_before` and `limits_after` to each comparison, plus clear
   warnings for differing or missing `step_limit`, `wall_time_limit_seconds`,
   and `check_timeout` values. Preserve existing comparison fields and exit
   behavior.
- [x] Treat missing or partial limits in older records and missing cases as
   unknown, not equal. Compare actual recorded effective limits, not merely
   requested CLI values.
- [x] Test equal limits, each changed limit, partial and legacy records, cases
   present on one side only, and CLI JSON output. Use fake agents and isolated
   temporary databases.
- [x] Document that different budgets can make pass rates and costs difficult to
   compare. Limits still do not guarantee a spending cap.

## 3. Warn about symlink-dependent fixture identity

**Files:** `scam/evaluation.py`, evaluation tests, `docs/evaluation.rst`.

- [x] Keep the existing identity hash policy: hash symlink text without following
   arbitrary host paths. Record additive per-case metadata indicating whether
   the copied fixture contains symlinks; do not record target contents.
- [x] Warn in comparisons when either fixture contains symlinks because target
   content may change without an identity change. For old records without the
   new metadata, report that symlink status is unknown, not that it is safe.
- [x] Test identical fixtures without links, internal and external links, dangling
   links, changed target content with the same link text, changed link text,
   and old or missing records. Verify no target is opened for hashing.
- [x] Explain the warning and retain the existing warning that fixture copies are
   not a sandbox. Do not claim the warning detects every external dependency.

## 4. Preserve results when case setup fails

**Files:** `scam/evaluation.py`, `scam/agent/cli.py`, evaluation and storage
integration tests, `docs/evaluation.rst`.

- [x] Add regression tests for a multi-case suite where a later case fails
   during fixture copy, identity calculation, or agent construction.
- [x] Keep suite-level validation and shared prompt resolution fail-fast. Handle
   per-case setup failures inside the case loop: emit an `Error` result with
   the case ID, a bounded useful error, and explicit unknown values for data
   not established. Continue with later cases when safe. Do not execute a check
   or use agent metrics for a case whose setup failed.
- [x] Ensure the CLI saves the returned suite and exits nonzero when any case
   fails. Keep prior records and existing result fields readable. Review how
   comparisons handle unknown identity, limits, cost, and provenance for these
   error records; avoid inventing successful setup or comparable identity.
- [x] Test failure at each setup stage, a later case that still runs, successful
   cases before and after the error, cleanup of temporary workspaces, persisted
   records in an isolated database, and nonzero CLI exit status. Temporary
   cleanup on every failure path was not separately asserted. Do not swallow
   storage failures or interpreter-level exceptions.
- [x] Document the distinction between suite-level failures and recorded per-case
   errors. Long-running suite interruption and crash-safe incremental storage
   are separate work; this change alone cannot preserve results after a crash.

## Verification

- [x] Run focused pytest files for command execution, evaluation, comparison, and
   CLI/storage integration, including the new regression tests.
- [x] Run `just test` for the offline suite and `just docs` for documentation.
   Run the relevant lint, formatting, and type checks, accounting for unrelated
   working-tree changes without modifying them.
- [x] Check old evaluation record examples and the JSON comparison output for
   backward compatibility. Record test results and any platform-specific
   limitations. Do not run live provider tests without explicit authorization.
