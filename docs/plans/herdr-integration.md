# Plan: Herdr chat integration

- [x] Report chat lifecycle state through Herdr's optional CLI interface.
- [x] Cover ordering, failures, queued turns, and exit with offline tests.
- [x] Document behavior and verify project checks.
- [ ] Verify state reporting end to end in a disposable Herdr session.
- [ ] Design and test safe session restore separately. SCAM cannot resume a
  running or failed session, and stale Herdr resume commands must be cleared
  before advertising restore.
