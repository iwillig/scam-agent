# SCAM (Small Coding Agent with Metrics)

**Experimental:** SCAM is under development and is not ready for production use. If you need a production-ready tool, consider [Pi](https://pi.dev/).

SCAM is a configurable coding agent built to make agent experiments and evaluations easier. It supports single-task runs, multi-turn terminal chat, and local evaluation suites. YAML configuration selects the model, tools, environment, and limits for each agent.

SCAM builds on ideas from mini-swe-agent. It uses [LLM](https://llm.datasette.io/) to connect to model providers instead of LiteLLM. See the [user guide](docs/index.rst) for details.

**Safety:** The local agent can run commands without confirmation, with your user privileges and environment variables. Use a disposable workspace, trusted tasks, and no secrets. See [Safety and limits](#safety-and-limits) before running an agent.

## Interactive chat

![SCAM chat showing a sample request, test result, status area, and input](docs/_static/chat.png)

*Example rendered with a fake agent and sample data; no model or tools were run.*

## Installation

The distribution and console command are named `scam-agent`. The project is not currently published on PyPI. After publication, the intended installation command is `pipx install scam-agent`, followed by `scam-agent --help`. Use `pipx install --python python3.15 scam-agent` if pipx selects an older Python. Verify the publisher before installing a package by this name.

Python 3.15 is required. System Prompt Builder 0.5.0rc1 is a required dependency
and includes DeepEval and its dependencies. SCAM supports named SPB catalog
prompts as well as the existing inline and file prompt configuration.

From the repository root:

```sh
pipenv sync --dev
pipenv run pip install -e .
pipenv run scam-agent --help
pipenv run pytest
```

Configure a model supported by [LLM](https://llm.datasette.io/); the provider may require a plugin and credentials. Use `pipenv run llm models list` to inspect available models. Live provider calls may incur charges and transmit workspace information.

## Quick start: run an agent

These steps use the checkout and Pipenv installation above. Run the commands from the repository root. Model calls require network access and may cost money.

1. **Set up a model.** List the models known to LLM:

   ```sh
   pipenv run llm models list
   ```

   Choose a model that supports native tool calling. Follow its provider's LLM setup instructions to install any plugin and configure credentials. The [Hugging Face example](#hugging-face-inference-providers) below shows one provider setup.

2. **Create a disposable workspace and configuration.** For example, copy a small project that you are willing to let the agent change. Do not include secrets. Create a file named `my-agent.yml` in the SCAM checkout:

   ```yaml
   version: 1
   default_agent: coding
   agents:
     coding:
       agent:
         step_limit: 10
         wall_time_limit_seconds: 300
       environment:
         environment_class: local
         timeout: 30
       model:
         model_name: your-model-id
         protocol: native
       tools:
         read: {}
         edit: {}
         bash: {}
   ```

   Replace `your-model-id` with the ID or alias from `llm models list`. For the Hugging Face setup below, use `hf-glm-5.3-flash` and add `api_key_env: HF_TOKEN` under `model`. This example does not enable an MCP server.

3. **Ask the agent to inspect the project.** Replace `/path/to/disposable-workspace` with the copy you created:

   ```sh
   pipenv run scam-agent --config my-agent.yml run \
     --cwd /path/to/disposable-workspace \
     --task 'List the important files and explain how to run the tests.' \
     --no-live
   ```

   SCAM sends the task to the model, runs any tools the model requests, and prints progress and the final response. Review the answer and any commands or changes; a submitted answer is not proof of correctness. The model can receive file contents and tool output.

4. **Try a change or start a conversation.** For a single task that can edit files:

   ```sh
   pipenv run scam-agent --config my-agent.yml run \
     --cwd /path/to/disposable-workspace \
     --task 'Add a short section to the project README explaining how to run its tests.' \
     --no-live
   ```

   Check the changes yourself, for example with `git -C /path/to/disposable-workspace diff`. For follow-up questions in a full-screen session, instead run:

   ```sh
   pipenv run scam-agent --config my-agent.yml chat --cwd /path/to/disposable-workspace
   ```

   Enter a request such as `Explain the test layout`, then ask a follow-up such as `Which test should I run first?` Use `/help` to see chat commands and `/exit` to leave. Chat saves sessions locally; see the privacy details below.

The `--config` option must appear before `run` or `chat`. SCAM otherwise searches for `scam.yml` in the current directory and its ancestors. CLI options override the selected agent configuration. Use `pipenv run scam-agent run --help` or `pipenv run scam-agent chat --help` for more options. Prompt files set with `prompts.system_file` resolve relative to the configuration file.

## Review a GitHub pull request

The checkout includes an experimental `pr-review` agent. After configuring `gh` and the model described below, run:

```sh
pipenv run scam-agent run --agent pr-review --model hf-glm-5.3-flash --no-live \
  --task 'Review https://github.com/OWNER/REPO/pull/123'
```

The agent produces a local Markdown review using the local GitHub MCP server in read-only mode. It has no shell or edit tool, but the server runs with your user privileges and can expose accessible data to the model provider. Use a trusted environment and a restricted read-only token. Review output and source locations yourself. See the [GitHub review guide](docs/github-review.rst) for server setup, credentials, model selection, and limitations.

## Examples from this repository

The checked-in [scam.yml](scam.yml) defines the `hf-glm` agent. It uses the `hf-glm-5.3-flash` LLM alias, the `HF_TOKEN` environment variable, native tool calling, the `read`, `edit`, and `bash` tools, and the `project-assistant` prompt. It also enables the `symbolic` MCP server. This is a real development configuration, not a safe default: it permits local commands and sets a 10,000-step limit. A lean `coding-bench` agent uses the same model with the default inline prompt, no MCP servers, and a 20-step limit, for comparable evaluation runs with `scam-agent eval run evals/coding-basics.yml --agent coding-bench`.

Inspect the prompt catalog without a provider call:

```sh
pipenv run scam-agent prompt list
pipenv run scam-agent prompt inspect project-assistant
```

For a single-task experiment, configure the model and MCP server as described below, then run from a **disposable copy** of this repository:

```sh
pipenv run scam-agent --config /path/to/scam.yml run \
  --cwd /path/to/disposable-copy \
  --task 'Explain how the local evaluation suite checks whether a case passed.' \
  --step-limit 5 --no-live --output run.json
```

This makes provider calls and may incur charges. The selected configuration still starts its enabled MCP servers; the checked-in configuration requires `symbolic` on `PATH`. The task and tool output may be sent to the provider and saved in `run.json`. Inspect the result; a submitted answer is not proof that it is correct.

To explore the same feature without a model or network access, run its offline test:

```sh
pipenv run pytest tests/test_storage_evaluation.py::test_local_suite_uses_copy_and_requires_check
```

That test uses a fake agent, a temporary fixture, and a shell check. It verifies that a passing case leaves the original fixture unchanged. The [evaluation guide](docs/evaluation.rst) explains how to create and compare your own suites.

The default `shell` protocol expects one fenced `mswea_bash_command` per model response. `native` uses model tool calling and supports built-in tool selection and MCP servers. See the MCP configuration section below. Only use servers and configurations you trust. See the [Workshop agent documentation at the source commit](https://github.com/iwillig/workshop/blob/65f1156c50237beab3f109851a862f6d23bd362f/docs/agent.rst) for detailed inherited behavior.

For a full-screen, multi-turn session, run `pipenv run scam-agent chat`. Enter a request and press Enter; use Shift+Enter or Ctrl+J for a new line (terminal support varies). Follow-up requests retain the conversation context. Use `/help` to list commands, `/session` to view session status, `/new` to begin a new conversation, or `/exit` and `/quit` to leave. Ctrl+Q or Ctrl+C also quits when no turn is running. During a turn, Ctrl+C requests a stop at the next safe boundary. Requests typed during a turn are queued and delivered to the running task between steps. Unknown slash commands are not sent to the model. Agent responses render Markdown, including code blocks and lists; user input and tool progress remain plain text. Completed tool calls appear in full-width blocks: blue for success, orange for failure, and gray when the result is unknown. Each block includes a text status label and a bounded output preview. `scam-agent chat --help` lists agent, model, and working-directory options.

The chat status area shows the configured system prompt source. A resumed session shows its recorded prompt reference when available, or `saved session (unknown)` for records without one; `/new` switches to the current configuration.

Chat saves conversation state in a private SQLite database at `$XDG_DATA_HOME/scam/scam.sqlite3` (or `~/.local/share/scam/scam.sqlite3`). Use `/sessions` to list saved sessions and `scam-agent chat --resume ID` to resume a session that ended at a safe boundary with the same model and working directory. Sessions that ended while running or with an error cannot be resumed: SCAM does not replay uncertain tool calls. Chat disables separate trajectory output and optional LLM response logging. Database contents can include sensitive prompts and tool output; filesystem permissions are not encryption, and providers may retain their own records. Chat currently requires the interactive agent class and a local environment. Limits apply to the entire conversation, including time spent waiting for input. Stopping does not interrupt an in-progress model request or tool: it finishes before the agent stops, and already-running parallel tools may also finish. Remote work or side effects cannot be undone. A turn that ended without an error, including a stop or a limit stop, keeps its context: send a follow-up to continue, or use `/new` to reset. After an error, use `/new` before the next request. You cannot quit from the UI until the current operation finishes. Changes to SCAM's own Python code require restarting SCAM to load them.

The `run` command normally performs a single-task foreground run; use `--no-live` for plain output. To open chat after an initial task finishes or fails, use `scam-agent run --task 'Review this project' --interactive`. The initial task runs with plain progress output. Chat keeps successful context; after an error or non-submission outcome, use `/new` before another task. This mode requires the interactive agent class and a local environment. A `Submitted` status means the agent submitted an answer, not that the work is correct.

### MCP servers

Shared MCP servers can be defined under `mcpServers` in `scam.yml`, using a Pi-like YAML format:

```yaml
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
```

All enabled shared servers are available to agents using `model.protocol: native`. A named agent can add or replace entries under its existing `mcp_servers` mapping; `{enabled: false}` disables a shared server for that agent. Stdio servers accept `command`, `args`, `cwd`, `env`, and `env_from`; HTTP servers accept `url`, `headers`, and `headers_env`. `${NAME}` references in `env` and `headers` resolve at connection time, not when loading the YAML. `env_from` and `headers_env` map names directly to environment-variable names. `cwd` is relative to the agent workspace; `timeout` sets the tool-call timeout in seconds.

This is a subset of Pi's MCP configuration: tools are exposed directly as `mcp__<server>__<tool>`. OAuth, codemode, deferred exposure, shell-command substitutions, and runtime `/mcp` management are not implemented. Unsupported fields are rejected. Connections are opened for each agent run or chat turn, and a server connection failure stops that run. MCP servers run on the host, even when the agent uses Docker, and are not sandboxed. Only configure trusted servers; do not put credentials directly in YAML.

The project `scam.yml` configures `symbolic serve`; ensure the Symbolic Tools executable from `../symbolic-tools` is installed on `PATH`. `.symbolic/config.json` selects the files to index. The first parse creates a local ignored database in `.symbolic/`; SCAM's agent can call `mcp__symbolic__parse` and then query the resulting facts. A server can execute code and read or modify files available to your user.

### Hugging Face Inference Providers

Register the model with `llm` once (omit `--key` when using an environment variable):

```sh
pipenv run llm openai endpoint add https://router.huggingface.co/v1 \
  -m zai-org/GLM-5.3-Flash --id hf-glm-5.3-flash --supports-tools
```

Set `model.model_name: hf-glm-5.3-flash` and `model.api_key_env: HF_TOKEN` in `scam.yml`. Export `HF_TOKEN` in the shell before running SCAM; the token needs Hugging Face Inference Providers permission. SCAM reads the variable for each model call and fails if it is missing or empty. The configuration stores the variable name, not its value. Provider availability and tool support must still be verified with an authenticated call.

**A local agent command inherits `HF_TOKEN` and can read or transmit it.** Run only trusted tasks in a disposable environment, or use an execution environment that does not forward the token.

## Safety and limits

**Local execution is not a sandbox.** Commands run without confirmation with the user's privileges and inherited environment; they can read secrets or change files outside the workspace. Docker execution is not hardened isolation. Use a disposable workspace and do not expose secrets. MCP servers and configured Python class paths execute trusted code.

Tool output is bounded, but MCP transports can still receive larger messages. Step and wall-time limits are checked between model calls, not during an active model call or command. Command timeouts are separate. Cost limits depend on model-reported usage and configured token prices; zero/default prices do not reliably limit spending.

## Run records and privacy

`--output PATH` opts into writing a JSON trajectory. The file is updated during execution and overwritten if it exists; no automatic retention or deletion is provided. Protect the file and its parent directory: it may contain tasks, prompts, commands, outputs, configuration, and secrets. Optional `llm.logging` also stores sensitive provider interactions; it is disabled by default. Provider-side retention is separate.

Trajectories retain the inherited `trajectory_format`, `info`, and `messages` fields. The additive `scam_record.version` is `1`: `started_at_unix` and `elapsed_seconds` identify timing; `outcome` is null until an exit; `model_calls` counts attempts; `usage.input` and `usage.output` are totals or null if unavailable; `estimated_cost` is null unless complete usage and nonzero input and output prices are available. Effective component configuration, status, and submission are in `info`; actions and observations are in `messages`. Records can represent incomplete runs and are not a resume mechanism. A bounded `events` list records model calls with usage, remaining step/time/cost budget, tool starts and completions, limit stops, format errors, user interrupts, and delivered user input; `events_omitted` counts entries dropped when the cap is reached. Events contain names and status codes, not tool output.

## Project instructions

Chat loads `AGENTS.md` files from the workspace and its ancestor directories, from outermost to innermost, and shows the loaded paths on startup. These files are included in the model's system context. Only use trusted workspaces: instructions can influence tool use and may be sent to the model provider. Files over 50,000 characters are rejected.

## Local evaluation suites

A suite contains trusted tasks, fixture directories, and shell checks. For example:

```yaml
version: 1
cases:
  - id: example
    task: Create a file named result.txt containing hello.
    fixture: fixtures/example
    check: "grep -qx hello result.txt"
```

Fixture paths are relative to the suite file. Run `scam-agent eval run suite.yml --agent coding`; SCAM copies each fixture to a temporary directory, runs the agent there, and executes the check. A case passes only if the agent submits and the check exits zero. Results are saved to the SCAM database. Compare runs with `scam-agent eval compare BEFORE_ID AFTER_ID`.

**A fixture copy is not a sandbox.** The agent and check run with your user privileges and inherited environment, can access files outside the copy, and can disclose secrets. Only run trusted suites in a disposable environment. A temporary copy is deleted after the case; check output and records may contain sensitive data.

## Testing and provenance

The offline tests use fake models. To opt into a live native-protocol provider smoke test, run `SCAM_LIVE_MODEL=your-model-id pipenv run pytest tests/test_provider_live.py`. It requires provider credentials and network access, and may incur charges. A successful response does not prove tool-calling support; verify that separately with a small task in a disposable workspace.

See [implementation-plan.md](implementation-plan.md) for the extraction plan and [docs/development.rst](docs/development.rst) for source attribution and licensing notes.

## Documentation

The Sphinx user guide starts at [docs/index.rst](docs/index.rst). For an editable development command on your PATH, including setup and symlink instructions, see [docs/development.rst](docs/development.rst). With [just](https://just.systems/) and Pipenv installed, set up the project and build the HTML documentation with:

```sh
just setup
just docs
```

To build and serve the guide locally, run `just docs-serve` and open <http://127.0.0.1:8000/>. Press Ctrl+C to stop it, or use `just docs-serve 8080` to choose another port. The server listens only on the local machine. Run `just test` for the offline tests and `just --list` for all recipes. Each recipe uses Pipenv; for direct commands and the opt-in live provider test, see [docs/development.rst](docs/development.rst).
