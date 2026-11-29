Local evaluation
================

SCAM can run trusted task suites on disposable fixture copies. A suite is YAML
with a version and nonempty case list. Each case requires a unique ``id``, a
``task``, a ``fixture`` directory, and a shell ``check``::

   version: 1
   cases:
     - id: example
       task: Create result.txt containing hello.
       fixture: fixtures/example
       check: "grep -qx hello result.txt"

Fixture paths are relative to the suite file. Run and compare saved runs::

   scam-agent eval run suite.yml --agent coding
   scam-agent eval compare BEFORE_ID AFTER_ID

Each fixture is copied to a temporary workspace. SCAM runs the configured agent
locally, then executes the check there. A case passes only if the agent returns
``Submitted`` and the check exits zero. The check has a 30-second default
timeout. Results, model-call counts, estimated costs, and messages are saved
in the local database. Compare output includes case pass states and available
metrics. The evaluation command exits nonzero if any case fails.

.. warning::

   A fixture copy is **not a sandbox**. The agent and checks run with your
   permissions and inherited environment; they can access files outside the
   copy and disclose secrets. Run only trusted suites in a disposable
   environment. Copies retain symlinks. Results may contain sensitive data.
