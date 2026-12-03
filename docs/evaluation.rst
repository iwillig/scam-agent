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
timeout. Results, model-call counts, estimated costs, structured run events,
and messages are saved in the local database. Compare output includes case pass states and available
metrics. The evaluation command exits nonzero if any case fails. Each case has
at most 20 model calls and a 300-second cooperative wall-time limit by default.
Use ``--step-limit``, ``--wall-time-limit`` and ``--check-timeout`` to set
positive limits; stricter configured agent limits still apply. These limits do
not interrupt an active model request or tool, and they are not a spending cap.

New results hash the task, check and copied fixture, including file contents,
executable bits and symlink targets. The hash does not follow symlinks. A
comparison warns if identities differ or are missing; older records have no
identity. Cost is null when complete usage and prices are unavailable. Older
cost values may not distinguish an unknown cost from zero.

Checked-in example suite
------------------------

The repository contains a small example suite at ``evals/coding-basics.yml``
with fixtures under ``evals/fixtures/``: create a file, fix a failing
module, edit a configuration value, and add a small function. Use it as a
template for task suites of your own::

   scam-agent eval run evals/coding-basics.yml --agent coding

The checked-in ``scam.yml`` also defines a lean ``coding-bench`` agent:
same model, default inline prompt, no MCP servers, and a 20-step limit.
Run the suite with ``--agent coding-bench`` to benchmark coding behavior
without the development prompt and tooling of the default agent. Running
the suite performs live model calls and may incur charges; results are
saved and can be compared with ``eval compare``. Keep every case
mechanical: a shell ``check`` decides pass or fail, never the model's own
claim of success. The offline test suite verifies that each example check
fails before the intended solution and passes after it.

.. warning::

   A fixture copy is **not a sandbox**. The agent and checks run with your
   permissions and inherited environment; they can access files outside the
   copy and disclose secrets. Run only trusted suites in a disposable
   environment. Copies retain symlinks. Results may contain sensitive data.
