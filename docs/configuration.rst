Configuration
=============

SCAM searches the current directory and its parents for the nearest
``scam.yml``. Pass ``scam-agent --config PATH`` to select a file explicitly. Agent
definitions live under ``agents``; set ``version: 1`` and select a named agent
with ``default_agent`` or ``--agent``. Command-line options override the
corresponding configured values.

The principal agent sections are:

* ``model``: LLM model ID, protocol, model options, token prices, retry
  settings, and optionally ``api_key_env``.
* ``agent``: agent class, prompts, limits, output path, and parallel-tool
  settings.
* ``environment``: local or Docker execution, working directory and timeout.
* ``tools``: selected native built-in tools: ``read``, ``edit``, and ``bash``.
* ``mcp_servers``: agent-specific MCP entries. Shared entries use the
  top-level ``mcpServers`` mapping. See :doc:`mcp`.
* ``prompts`` and ``limits``: convenience mappings normalized into the agent
  configuration. ``prompts.system_file`` resolves relative to the YAML file.

Protocols
---------

``model.protocol: native`` uses the provider's tool-calling interface and is
required for explicit tool selection and MCP. Availability depends on the
model and provider. The default ``shell`` protocol expects exactly one fenced
``mswea_bash_command`` block per response and uses the inherited submission
sentinel. Commands run in separate shell processes: filesystem changes persist,
but shell variables and ``cd`` do not persist between commands.

Limits
------

The agent supports ``step_limit``, ``cost_limit``,
``wall_time_limit_seconds``, and ``max_consecutive_format_errors``. Zero disables
these limits. Defaults include no step or wall-time limit, a cost limit of
3.0, and three consecutive format errors. Checks happen between model calls;
they do not interrupt an in-flight request or command. The environment's
command timeout is separate.

Cost is estimated from provider-reported usage and configured
``input_cost_per_mtok`` and ``output_cost_per_mtok``. These default to zero, so
a cost limit is not a reliable spending cap without prices and usage. Check
provider billing independently. Chat limits cover the session, including idle
time.

Project instructions
--------------------

Chat loads ``AGENTS.md`` from the workspace and each ancestor, outermost first,
and shows the paths at startup. Each file is limited to 50,000 characters.
Instructions enter the model's system context; only use trusted projects.
This discovery currently applies to chat, not automatically to batch runs.
