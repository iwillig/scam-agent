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

The checked-in ``scam.yml`` enables ``symbolic serve`` for native agents.
Symbolic Tools is optional for SCAM in general, but the checked-in agent cannot
start if its enabled server is unavailable. Install Symbolic Tools separately;
see the `Symbolic Tools installation guide <https://github.com/iwillig/symbolic-tools#install>`_.
For a local source build, follow the sibling repository's build instructions and
put its ``_build/default/rel/symbolic_tools/bin`` directory on ``PATH``. The
release and its dependencies must remain available at that location.

From the SCAM repository root, check the executable and create the index::

   symbolic --help
   just symbolic-parse
   just symbolic-overview
   symbolic search-functions load_config_file
   symbolic query 'defines(load_config_file, A, _, F, L)'

``.symbolic/config.json`` indexes ``scam/``, ``tests/``, ``readme.md``, and
``pyproject.toml``. It writes an ignored database and related files under
``.symbolic/``. The index can contain source text: protect it like the source.
Run ``just symbolic-parse`` again after changes. The CLI prints the extracted
facts; ``just symbolic-overview`` summarizes the persisted database.

The MCP server discovers the project from its working directory. Start one
server per project; SCAM runs the configured server in the agent workspace by
default. An agent can call ``mcp__symbolic__parse``, check ``scan_complete``
and ``failed_files``, then use ``mcp__symbolic__overview``,
``mcp__symbolic__search_functions``, ``mcp__symbolic__schema``, and
``mcp__symbolic__query``. After an external CLI parse, call MCP parse to refresh
the running server's snapshot. If the workspace is another project, give it
its own Symbolic configuration or disable the server for that agent.

Python extraction is syntax-only. Function arity counts declared parameters,
including ``self`` and defaults; it is not the runtime argument count. Call
facts omit many Python call forms and do not resolve names. Missing facts do
not prove behavior is absent. Read the source and tests to verify results. The
configured scan does not index the reStructuredText user guide. See the
`Python extraction contract <https://github.com/iwillig/symbolic-tools/blob/main/docs/tree-sitter-python.md>`_
for details.

.. warning::

   MCP servers execute on the host even if the agent environment uses Docker.
   Server code and commands are not sandboxed. Trust the server and its
   configuration before running it.
