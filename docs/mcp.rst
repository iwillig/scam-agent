MCP servers
===========

SCAM connects to trusted Model Context Protocol servers over stdio or
streamable HTTP. Native tool calling is required. Define shared servers in
``scam.yml`` using the Pi-like ``mcpServers`` mapping::

   version: 1
   mcpServers:
     symbolic:
       command: symbolic
       args: [serve]
       exposure: direct
       description: Query the project fact base.
     docs:
       url: https://example.com/mcp
       headers:
         Authorization: "Bearer ${DOCS_TOKEN}"
   default_agent: coding
   agents:
     coding:
       model:
         model_name: your-model-id
         protocol: native

Tools are exposed as ``mcp__<server>__<tool>``. An agent can add or replace
servers in its ``mcp_servers`` mapping; use ``{enabled: false}`` to disable a
shared server for that agent. Stdio entries support ``command``, ``args``,
``cwd``, ``env``, and ``env_from``; HTTP entries support ``url``, ``headers``,
and ``headers_env``. ``timeout`` sets the tool-call timeout in seconds. A
relative ``cwd`` is resolved against the agent workspace. Values in ``env`` and
``headers`` may reference environment variables using ``${NAME}``; references
resolve when the server connects. ``env_from`` and ``headers_env`` map target
names to source environment-variable names. Do not put credentials in YAML.

Only direct exposure is implemented. Pi's OAuth, codemode, deferred exposure,
command substitutions and interactive MCP management are not implemented;
unsupported fields are rejected. Servers are connected for each run or chat
turn, and a connection failure stops the run.

Symbolic Tools
--------------

The project's example configuration uses ``symbolic serve``. Install the
Symbolic Tools executable from ``../symbolic-tools`` on ``PATH``.
``.symbolic/config.json`` specifies SCAM's indexed paths and local fact
database. The agent can call ``mcp__symbolic__parse`` and then inspect or query
the resulting facts. The generated database is ignored by Git.

.. warning::

   MCP servers execute on the host even if the agent environment uses Docker.
   Server code and commands are not sandboxed. Trust the server and its
   configuration before running it.
