# AGENTS.md

SCAM is a small coding agent built around evaluations. Chat, single-task
`run`, and `eval` all drive one shared agent core. Keep it that way.

## Commands

Run these from the repository root with Pipenv:

```sh
just check                                  # lint + format check + typecheck + offline tests
pipenv run pytest -q tests/test_FILE.py     # focused test file
pipenv run pytest -q tests/test_FILE.py::test_name   # single test
just docs                                   # Sphinx build; warnings are errors
pipenv run ruff format .                    # format in place
```

`just check` is the gate. It runs `ruff check`, `ruff format --check`,
`ty check`, and the full offline suite. Line length is 88.

## Project rules

- Tests are offline. Fake models replace providers; a live-provider smoke
  test exists behind `SCAM_LIVE_MODEL` and stays skipped in normal runs.
- Never touch the user's real session database
  (`~/.local/share/scam/scam.sqlite3`). Tests use `tmp_path` and fixture
  databases. Stored records are private: keep their contents out of logs
  and output.
- Persist through SQLAlchemy 2.x Core in `scam/storage.py` with
  `engine.begin()` transactions and bound values. The project has no ORM.
- One agent principle: behavior lives in `scam/agent/default_agent.py`.
  `chat`, `run`, and `eval` are views over it. A behavior change counts as
  done when it is observable in `scam_record` (trajectories) or in
  evaluation records.
- Documentation and safety text state only tested behavior. Stops are
  cooperative; fixture copies are not sandboxes. Say what is true, not what
  sounds good; `just docs` fails on warnings, so keep cross-references valid.
- When changing the main chat layout, refresh `docs/_static/chat.png` with
  `pipenv run python scripts/chat_screenshot.py` (requires `rsvg-convert`).
  Inspect the image for readability and private data, update the README if
  needed, and share the screenshot with the user in the final response.

## Working style

For a fast, smaller model the highest-leverage habits are:

1. Read the target file and its existing tests before editing. Reuse the
   established fixtures and fakes (`ScriptedModel` in `tests/test_agent.py`,
   fake-agent chat tests in `tests/test_chat*.py`, `tmp_path` SQLite storage
   tests in `tests/test_storage_evaluation.py`) rather than inventing new
   harnesses.
2. Change one behavior at a time. Keep diffs small and matched to the
   surrounding style; leave unrelated code alone.
3. After each edit, run the focused test. Treat a saved file as unverified
   until a test proves it. If a test fails, read its actual output before
   changing code.
4. Verify claims with commands. Report the checks you ran and any you could
   not run.
5. Python is 3.15. Parenthesized exception tuples are optional:
   `except TypeError, ValueError:` is valid (PEP 758).
6. When updating docs, tests, or error expectations, copy strings exactly
   from the source instead of paraphrasing them.

## Current work

Use Markdown implementation plans in `docs/plans/` for planned work. Read the
relevant plan before starting, or create one if needed. Use checkboxes for
concrete tasks and update them only after verification.

Validate plan claims and completed items against the codebase with Symbolic:
refresh the scan, check its scope and completeness, and query the relevant
facts. The current scan does not include `docs/plans/`; read the plan directly.
Symbolic facts are bounded evidence, not proof of runtime behavior. Also read
the source and run relevant tests. If Symbolic cannot validate a claim, record
the limitation and use other evidence; do not mark an unverified item complete.
