GitHub pull request review
==========================

The checkout's ``scam.yml`` includes an experimental ``pr-review`` agent. It
uses a named prompt and the official local GitHub MCP server with the existing
``run`` command. It asks for a local Markdown review; it does not post a review.
The agent exposes no built-in shell or edit tools. It selects two GitHub tools:
``pull_request_read`` and ``get_file_contents``.

Install the server
------------------

Install a trusted, version-pinned native release from the official
`GitHub MCP Server releases <https://github.com/github/github-mcp-server/releases>`_.
Choose the asset for your operating system and architecture. Verify the
published SHA-256 digest before extracting and installing it to a user-owned
location on ``PATH``. Do not overwrite an existing executable without inspecting
it. For this development machine, release ``v2.3.0`` was installed at
``~/.local/bin/github-mcp-server``; the Linux x86-64 archive's SHA-256 is
``c420926e6a59bf29b18eb80c36f0f48fafb733c3c008bb1d487c294f4d3c6fd7``.
Check the upstream release and checksum again when upgrading. To remove this
installation, remove that binary after confirming it is the one you installed.
The upstream project also documents container and source-build alternatives.

Check the installation with ``github-mcp-server --version`` and
``github-mcp-server stdio --help``. The configured server starts in
``--read-only`` mode and requests only the two tools above. Tool names and
server behavior may change between releases; check the selected version.

Credentials and use
-------------------

Use a separate fine-grained GitHub token with read-only permissions limited to
the repositories and data you intend to review. Set it in the environment as
``GITHUB_PR_REVIEW_TOKEN`` using your preferred secret manager. Do not put the
value in ``scam.yml``, command arguments, shell history, or logs. The server
receives it as ``GITHUB_PERSONAL_ACCESS_TOKEN``. Review provider setup and costs
before use; reviewing private source sends selected content to your model
provider. Only do so when authorized.

Set up a native tool-calling model with LLM. The example configuration uses
``hf-glm-5.3-flash`` and ``HF_TOKEN``; see the Hugging Face section in the
README. Then run, replacing the placeholder URL::

   pipenv run scam-agent run --agent pr-review --no-live \
     --task 'Review https://github.com/OWNER/REPO/pull/123'

Select another registered LLM model with ``--model MODEL_ID``. A model override
changes the model ID, not the rest of the agent's provider settings: the
checked-in configuration still reads ``HF_TOKEN``. For a different provider,
copy or change the model settings in a trusted SCAM configuration. The selected
model and provider must support native tool calls. Model calls may incur charges.

Limits and safety
-----------------

The server's read-only mode, SCAM's tool allowlist, and a restricted token are
separate layers. SCAM rejects calls to tools outside the configured allowlist;
it warns if selected tools are unavailable and continues with the available
ones. The warnings also reach the agent, which must report incomplete coverage.
The tool set is discovered at the start of each run or chat turn and remains
fixed for that connection; changes need a new connection.

These restrictions are **not a sandbox**. The MCP server runs as your user and
can access its environment and network. Trust the executable and configuration.
A read-only tool can disclose accessible data to the provider, and repository
content can contain malicious instructions. Other agents or MCP servers may
have different permissions. Use a limited token and trusted environment.

Review the answer and its source references. Output is free-form model text:
SCAM does not validate locations, guarantee a schema, capture an immutable PR
snapshot, or verify that every file was reviewed. A submitted answer is not an
approval or proof that no bugs remain. The prompt requests SHA checks, but
cannot guarantee them. Optional review memory, Logseq integration, automated
review quality benchmarks, and GitHub publishing are not implemented.

Use ``scam-agent prompt inspect github-review`` to inspect the prompt catalog
entry. The normal ``--output`` option saves a trajectory, not a validated
review report; it can contain private source, tasks, and tool output.
