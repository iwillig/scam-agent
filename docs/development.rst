Development
===========

The project provides `just <https://just.systems/>`_ recipes that use Pipenv.
From the repository root, install the locked development dependencies and the
editable application, then run the quality checks::

   just setup
   just check

``just check`` runs lint, formatting checks, ty type checks, and the offline
tests. Use ``just lint``, ``just format-check``, ``just typecheck``, or
``just test`` to run one check. ``just format`` formats Python files in place.
GitHub Actions runs these checks on pushes and pull requests. ty checks the
project using the locked Pipenv environment and its installed dependencies.

Test coverage
-------------

Run ``just test-coverage`` to run the offline suite with pytest-cov and report
statement and branch coverage for the ``scam`` package. CI runs the same
coverage command. For a browsable report, run ``pipenv run coverage html``
afterward and open ``htmlcov/index.html``. Coverage data and HTML output are
ignored by Git. The report has no minimum threshold: use missing lines and
branches to find meaningful behavior to test, not as proof of correctness.
The live-provider test stays opt-in and is not covered by the offline run.

Property-based tests
--------------------

``just test-property`` runs the bounded Hypothesis tests. They generate storage,
configuration, provenance, CLI, and safe headless chat inputs using isolated
state and fake models. They do not provide a sandbox or cover terminal escape
sequences. CI runs these tests as part of ``just test``.

The tests set explicit maximum example counts: 8–15 for chat, 12 for CLI,
20–50 for other generated properties. Hypothesis can run fewer examples when
the input space is exhausted, or additional examples when shrinking failures.
For a longer local exploration, temporarily increase a test's ``max_examples``
and rerun it. Use ``pipenv run pytest -q tests/test_properties.py
--hypothesis-show-statistics`` to inspect generated examples. Hypothesis stores
reusable failure examples under the ignored ``.hypothesis/`` directory; keep it
private. To reproduce a failure, use the reported example or
``--hypothesis-seed=NUMBER`` when a seed is available. Add a focused regression
test for a discovered bug. Avoid printing sensitive generated values.

Headless Textual tests do not exercise a real terminal. A PTY or Bombadil smoke
test may be added separately if a terminal-specific issue needs coverage.

Use ``just --list`` to see the available recipes. ``just setup`` runs
``pipenv sync --dev`` and installs the project in editable mode. The Pipfile also defines a ``scam-agent`` script,
so ``pipenv run scam-agent --help`` runs the local ``python -m scam`` entry
point. The distributable console script is defined separately in
``pyproject.toml``.

Agent-facing guidance lives in ``AGENTS.md`` at the repository root: exact
check commands, offline-test and privacy rules, the one-agent principle, and
working habits for smaller models. Update it when workflows or rules change;
chat loads it as project instructions for workspaces that include it.

Run the editable version from your PATH
---------------------------------------

To expose the editable Pipenv installation as ``scam-agent`` outside the
checkout, first run ``just setup`` from the repository root. Then create a
symlink to the entry point in the Pipenv virtual environment::

   mkdir -p "$HOME/.local/bin"
   ln -s "$(pipenv --venv)/bin/scam-agent" "$HOME/.local/bin/scam-agent"
   scam-agent --help

Ensure ``~/.local/bin`` is on ``PATH``. The link command does not overwrite an
existing file or symlink: inspect any existing ``scam-agent`` command before
replacing it. This is a local development installation, not a PyPI install.
It imports the working checkout, so Python source edits take effect on the
next process start. Run ``just setup`` again after changing dependencies or
package entry points. If the Pipenv environment is removed or recreated at a
different path, remove the stale symlink and create it again. Moving or deleting
the checkout also breaks the editable installation.

SCAM searches for ``scam.yml`` from the current directory upward. When running
outside the project, select a config explicitly with
``scam-agent --config /path/to/scam.yml chat`` if needed.

Tests use fake models by default. The opt-in provider smoke test requires
credentials and network access and may incur charges::

   SCAM_LIVE_MODEL=your-model-id just test-live

A successful response does not prove that the chosen provider supports all
native tool-calling behavior.

Build this documentation::

   just docs

This runs ``pipenv run sphinx-build -W -b html docs docs/_build/html`` and
treats Sphinx warnings as errors.

To build and serve the guide on the local machine instead::

   just docs-serve

Open http://127.0.0.1:8000/ in a browser. Press Ctrl+C to stop the server.
Pass a different port with ``just docs-serve 8080``. The server binds to
``127.0.0.1`` only, so browsers on other machines cannot access it directly.
If SCAM runs on a remote machine, use SSH port forwarding, for example
``ssh -L 8000:127.0.0.1:8000 USER@HOST``.

The generated HTML also uses relative links and can normally be opened as a
file when the whole build directory is available; some file-preview tools do
not serve the accompanying assets. Build output is ignored by Git. The source
is reStructuredText and the Sphinx configuration is in ``docs/conf.py``.

The agent originated in Workshop and includes code adapted from mini-swe-agent.
SCAM is licensed under AGPL-3.0-or-later; see ``LICENSE``. The mini-swe-agent
MIT notice is in ``LICENSES/mini-swe-agent.txt``. The project also requires
System Prompt Builder, which is AGPL-3.0-or-later. The exact mini-swe-agent
revision used for the original Workshop adaptation has not been established.
The Workshop agent code already described itself as a mini-swe-agent
re-implementation in `commit 0e802da <https://github.com/iwillig/workshop/commit/0e802da6c9e5da91f69d8e9ae56f54f58a292600>`_.
That is evidence of the adaptation, not proof of the upstream revision or the
exact extraction point. Review attribution and applicable obligations before
distribution.
