# Usability log

Notes from real-task passes that drive SCAM as a daily coding agent. Record
one row per friction point while it is fresh; recurring items become
evaluation cases under `evals/` or updates to `docs/plans/daily-driver-qol.md`.

## How to run a pass

1. Copy a small project you are willing to let the agent change into a
   disposable workspace. Do not include secrets.
2. Run real tasks through both interfaces: `pipenv run scam-agent run --cwd
   /path/to/workspace --task '…' --no-live` and `pipenv run scam-agent chat
   --cwd /path/to/workspace`.
3. Record task outcome, wall time, model calls, and cost from the saved
   records (`--output run.json` or the session database).
4. Log every moment the agent or the interface got in the way, even small
   ones. Severity: blocker, annoying, cosmetic.

## Log

| Date | Interface | Task | Friction | Severity | Follow-up |
|------|-----------|------|----------|----------|-----------|
