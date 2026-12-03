Getting started
===============

Install
-------

SCAM requires Python 3.15. The intended PyPI package and console command are
both named ``scam-agent``. Once the project is published to PyPI, install it
with pipx::

   pipx install scam-agent
   scam-agent --help

If pipx does not select Python 3.15 or later, use
``pipx install --python python3.15 scam-agent`` instead.

.. important::

   The project is not currently published on PyPI. Do not install an
   unfamiliar package using this name. Check the publisher and project URL
   before installing after a release.

For development from a local checkout, install the locked dependencies and
editable application::

   pipenv sync --dev
   pipenv run pip install -e .
   pipenv run scam-agent --help

To expose this editable Pipenv installation as ``scam-agent`` on your PATH,
follow :doc:`development`.

Alternatively, install the local checkout with ``pipx install --python
python3.15 .``. Configure a model supported by `LLM <https://llm.datasette.io/>`_.
A provider may require an LLM plugin, credentials, account access, and payment.
In the development environment, inspect models with ``pipenv run llm models
list``. Replace the placeholder below with a registered model ID.

Create ``scam.yml`` in the working directory or an ancestor::

   version: 1
   default_agent: coding
   agents:
     coding:
       agent:
         step_limit: 10
         wall_time_limit_seconds: 300
       environment:
         environment_class: local
         cwd: /path/to/disposable-workspace
         timeout: 30
       model:
         model_name: your-model-id
         protocol: native
       tools:
         read: {}
         edit: {}
         bash: {}

Use only a trusted, disposable workspace. The native protocol requires a model
and provider that support tool calling. The model can receive workspace data.

Start a chat or a one-task run::

   scam-agent chat
   scam-agent run --no-live --task 'List the files and summarize them.'

For a Pipenv development install, prefix these commands with ``pipenv run``.
Use ``scam-agent --config PATH chat`` to select a configuration explicitly.
For command options, run ``scam-agent chat --help``,
``scam-agent run --help``, or ``scam-agent eval --help``.

Run the checked-in example evaluation suite against a configured agent::

   scam-agent eval run evals/coding-basics.yml --agent coding-bench

The lean ``coding-bench`` agent uses the same model with the default prompt
and no MCP servers. See :doc:`evaluation` for task suites, saved runs,
comparisons, and their safety notes.

Hugging Face example
--------------------

From a development checkout, register the GLM model through the
OpenAI-compatible Hugging Face router::

   pipenv run llm openai endpoint add https://router.huggingface.co/v1 \
     -m zai-org/GLM-5.3-Flash --id hf-glm-5.3-flash --supports-tools

Set ``model_name: hf-glm-5.3-flash`` and ``api_key_env: HF_TOKEN`` under the
agent's ``model`` mapping. Export ``HF_TOKEN`` in the shell, with Inference
Providers permission. Do not put the token in YAML. SCAM reads the variable
at each model call. Provider availability, costs, and tool support must be
verified for your account.

.. warning::

   Local shell commands inherit the host environment and can read or transmit
   ``HF_TOKEN``. See :doc:`safety`.
