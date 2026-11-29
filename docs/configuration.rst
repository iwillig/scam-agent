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
* ``system_prompt``: experimental SPB catalog reference for native-protocol
  agents. It cannot be combined with a legacy system prompt.
* ``project_instructions``: optional boolean controlling ``AGENTS.md`` loading
  for every run mode. Omit it for the legacy chat-only default.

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

Named system prompts (experimental)
-----------------------------------

The named-prompt integration currently requires an unreleased SPB resolver; it
is not supported by the published SPB 0.4 package. For local development only,
configure a catalog in the ``.spb`` directory next to ``scam.yml`` and set an
agent's ``system_prompt`` to its catalog key. Use ``scam_agent`` as the SPB
harness and ``model.protocol: native``. SPB source entries may fetch Git skills;
artifact entries require a matching manifest hash. A matching hash does not
prove the prompt's author. Treat both catalogs and prompt content as trusted.

``scam-agent prompt list`` and ``scam-agent prompt inspect NAME`` inspect the
catalog without rendering, reading artifacts or fetching skills. Inspection
shows variable names but not values. New sessions resolve a prompt; continued
sessions retain the stored conversation. Evaluation suites resolve a named
prompt once per suite. Source and artifact content is literal, not Jinja.

Project instructions
--------------------

Chat loads ``AGENTS.md`` from the workspace and each ancestor, outermost first,
and shows the paths at startup. Each file is limited to 50,000 characters.
Instructions enter the model's system context; only use trusted projects.
When ``project_instructions`` is omitted, discovery applies to chat, not
ordinary batch runs. Set it to ``true`` or ``false`` for consistent behavior
across run modes. A new session reloads the applicable instructions.
