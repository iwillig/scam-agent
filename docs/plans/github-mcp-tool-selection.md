# Plan: GitHub MCP server and per-agent tool selection

**Status:** Implemented locally, with live authentication and a real review still
unverified. The native server was installed from a verified release; no real
credentials, private repository data, model calls, or GitHub writes were used.

## Goal and decisions

Configure the existing SCAM agent to review GitHub pull requests using the
local official GitHub MCP server, instead of relying on an unrestricted shell.
Add general per-server MCP tool selection to SCAM so each configured agent can
expose only the tools it needs. Continue using `scam-agent run`, the existing
model selection, and the named review prompt; do not add a dedicated agent
implementation or review command.

Owner decisions:

- Prefer a locally installed, verified native server binary. Document container
  installation as an alternative, not the default.
- When an explicitly selected tool is unavailable, expose the available
  intersection and report the missing names clearly. Do not silently enable
  other tools. The review must not imply it had capabilities it lacked.
- The first review version remains local-output-only. Persistent memory is
  separate and optional; it is not needed for this change.

## Evidence and assessment

- `scam/mcp_config.py` validates server fields but has no individual tool
  filter. `scam/config.py` merges shared server definitions with per-agent
  overrides; only a small set of override fields currently merges without
  replacing the entire server.
- `MCPToolAdapter.discover` exposes every server tool and adds four local
  resource/prompt helper tools. `MCPRuntime.execute` routes by server prefix;
  a safe selection must be enforced at both discovery and dispatch, including
  those helpers. Filtering model-visible definitions alone is not sufficient.
- The official [GitHub MCP server README](https://github.com/github/github-mcp-server)
  and [server configuration guide](https://github.com/github/github-mcp-server/blob/main/docs/server-configuration.md)
  document `--tools`, `--toolsets`, and `--read-only`. Toolsets and individual
  tools are additive, and default toolsets may apply; verify actual behavior
  for the pinned release. Read-only mode filters write tools, but is not a
  sandbox or a guarantee against data disclosure.
- The machine has Docker and Podman clients, but no `go` or
  `github-mcp-server` executable was found on `PATH` during this inspection.
  No daemon, download, authentication, or live server operation was tested.
  Verify upstream release assets and supported OS/architecture before choosing
  a native installation procedure; do not assume an asset or checksum exists.
- SCAM's current review configuration uses `bash` and `read`. Bash can bypass
  MCP restrictions and use inherited credentials. The selected review agent
  must not include `bash`, `edit`, or another unrestricted server if this plan
  is to reduce its attack surface. A model prompt alone cannot enforce this.

## 1. Define and implement MCP selection

- [x] Add an optional per-server `allowed_tools` field to shared and per-agent
  server configuration. Use exact **unprefixed** names, for example
  `pull_request_read`, not model-visible `mcp__github__pull_request_read`.
  Document that omission retains existing behavior, while `[]` exposes no
  tools. No glob patterns, implicit matching, or automatic future tools.
- [x] Validate a list of unique, nonempty supported-name strings. Reject
  invalid types, duplicates, malformed names, and unknown configuration fields
  with actionable errors. Ensure the field is consumed by SCAM, not sent to
  the MCP transport or server process.
- [x] Define agent overrides so an agent can override only `allowed_tools` on a
  shared server without repeating its command, environment, or transport.
  Preserve existing disable/replace semantics and backwards compatibility;
  test normalized configuration, omitted fields, explicit empty lists, shared
  servers, agent overrides, and stdio/HTTP transports.
- [x] Filter both advertised tools and actual dispatch. A direct model/tool
  request for an unlisted tool, including a known server-prefixed tool that
  was never advertised, must fail before invoking the remote server. Ensure
  newly discovered or renamed tools are not allowed unless explicitly listed.
- [x] Treat SCAM's `list_resources`, `read_resource`, `list_prompts`, and
  `get_prompt` as separately selectable helper names. With `allowed_tools`
  present, expose or call a helper only if explicitly listed. Prevent name
  collisions and ensure helpers cannot bypass the selected policy. When the
  field is omitted, preserve existing behavior.
- [x] Compare requested names with discovered tools after complete paginated
  discovery. Expose available names only and clearly report each missing name
  without logging credentials. Report whether the run has degraded
  capabilities; keep an empty or entirely missing selection empty, not a
  fallback to all tools. Decide how to show the warning in both foreground and
  chat/live views, and record it where existing provenance permits.
- [x] Define whether the currently discovered tool set is frozen for the run
  and how `tools/list_changed` or reconnection is handled. Do not permit a
  newly advertised tool to bypass the configured allowlist. Review tool schema
  provenance and avoid breaking older records.

## 2. Install the local GitHub MCP server

- [x] Identify the machine's OS and architecture, inspect upstream releases,
  and choose a supported official version-pinned native binary. Verify origin,
  published checksum/signature when available, and release provenance before
  installation. If upstream does not offer a verifiable suitable binary, stop
  and ask before using a different installation method; do not silently install
  Go or switch to an unpinned container.
- [ ] Install in a user-owned location on `PATH`, without overwriting an
  existing executable. Record the installed version and upgrade/removal steps.
  Test `--help` and a local stdio MCP initialization without printing secrets.
  Server startup may require authentication; do not assume it can initialize
  unauthenticated.
- [ ] Ask the owner to provide a separate fine-grained, read-only GitHub token
  scoped to the intended repositories, with only permissions required by the
  chosen tools. Do not reuse or print the existing `gh` token, place a token in
  YAML, shell history, logs, or a trajectory, or access private repositories
  without explicit authorization. Document environment-variable handling and
  inheritance; SCAM starts MCP servers with access to its host environment.
- [x] Configure the pinned server's documented stdio read-only mode and the
  smallest set of PR/source reading tools. Confirm exact tool names, argument
  semantics, release-specific flags, default toolsets, and whether compound
  tools have write-capable methods before relying on them. Independently use
  least-privilege credentials; server filters are defense in depth.

## 3. Connect the existing review configuration

- [x] Configure `pr-review` using existing `scam.yml` agent selection and
  `run --model`. Use the server and its `allowed_tools`, disable shared servers
  not explicitly needed, and select no built-in `bash` or `edit` tools. Decide
  whether local `read` adds value; it can expose any file within the workspace
  and is not limited to the requested PR.
- [x] Update the named SPB review prompt to use the available GitHub tools,
  request base/head SHAs and changed files, seek surrounding source and tests,
  and report missing tools, incomplete or truncated data, stale PR head,
  unverified claims, and tests not run. Preserve the local Markdown review
  format; never claim code locations or review output were mechanically
  validated if they were not.
- [x] Warn that even read-only GitHub access can read and transmit accessible
  data to the model provider, tool filtering is not process or network
  isolation, server code is trusted, and PR content can contain prompt
  injection. Avoid promising repository-specific isolation unless credentials
  and the implementation actually enforce it.
- [x] Clarify how users choose a different model and its credentials: the
  existing `--model` override does not replace `api_key_env` or other provider
  settings. Do not store access tokens in configuration or examples.

## 4. Test and document

- [ ] Use fake MCP servers and models for offline tests: discovery pagination,
  missing names and warnings, mixed allow/deny lists, empty allowlists, server
  helpers, duplicate names, direct dispatch attempts, same tool names across
  servers, changed tool lists, and per-agent overrides. Assert denied calls
  never reach the server.
- [ ] Test that `pr-review` advertises only intended MCP tools and no shell or
  edit tool, that its prompt and task reach a fake model, and that model
  override and normal agents still work. Include startup/credential failures,
  degraded tool discovery, output truncation, and server cleanup.
- [ ] Add a fake or local stubbed GitHub MCP integration test that reviews a
  fixture PR without network, credentials, or writes. Do not claim model
  output is automatically verified merely because tool access is restricted.
- [ ] Run focused pytest, `just test`, lint, formatting, type checking, prompt
  validation, and `just docs`. Keep provider/model calls and real GitHub tests
  opt-in. A live read-only smoke test needs explicit approval for the specific
  repository, credential, provider, source disclosure, and any cost; never
  perform a write test on a real repository.
- [x] Update the README, MCP guide, GitHub review guide, and configuration
  examples with installation, missing-tool warnings, available-tools behavior,
  safety boundaries, and removal/upgrade instructions. Update the existing
  review plan to distinguish delivered capabilities from remaining immutable
  snapshot, structured-output validation, and evaluation work.

## Acceptance criteria

A user can configure a native GitHub MCP server and run the existing
`pr-review` agent with an explicitly selected model. SCAM advertises and
executes only selected server tools, warns about unavailable tools without
expanding access, and exposes no shell or edit tool in this agent. Offline
integration tests demonstrate these boundaries. The review stays local and its
limitations are explicit; this does not assert that an LLM cannot disclose
accessible data or that a trusted server cannot perform side effects.
