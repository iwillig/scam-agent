# SCAM (Small Coding Agent with Metrics)

**Note** This agent tool chain is under development. You should not
  use this, please instead use [PI Agent](https://pi.dev/) if you need
  something production worth.

This project defines a new coding agent designed to make benchmarking
and evaluation easier.

The goal is to build a agent tool, similar to PI Agent, but without
the plugin or ecosystem. Instead the focus in on building a Agent that
can be crafted to the user's needs and then evaluated for its
effectiveness.

SCAM can be configured via a YAML file. `scam.yml` defines all of the
agents and allows you to select any of the agents. SCAM offers a rich
command line interface via the Python Click library.

We model this tool on the `mini-swe-agent` but without the
[LiteLLM](https://www.litellm.ai/) dependency. Instead we use
[LLM](https://llm.datasette.io/en/stable/) and its library to interact
with reomte interfance engines/endpoints.

SCAM supports two major modes of interacting with the LLM Agent. One
is interactive mode. This is similar to the major coding agents
work. SCAM also supports a batch mode similar to how the
mini-swe-agent works.

## Installation

Python 3.15 is required. From the repository root:

```sh
pipenv sync --dev
pipenv run pip install -e .
pipenv run scam --help
pipenv run pytest
```

Configure a model supported by [LLM](https://llm.datasette.io/); the provider may require a plugin and credentials. Use `pipenv run llm models list` to inspect available models. Live provider calls may incur charges and transmit workspace information.

## Configure and run

Create `scam.yml` in the working directory or an ancestor:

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
      cwd: /path/to/disposable-workspace
      timeout: 30
    model:
      model_name: your-model-id
      protocol: native
      input_cost_per_mtok: 0.0
      output_cost_per_mtok: 0.0
    tools:
      read: {}
      edit: {}
      bash: {}
```

Run `pipenv run scam run --task 'Summarize this project' --no-live --output run.json`. Use `scam --config PATH run ...` to select a configuration explicitly; `scam run --help` lists overrides. CLI options take precedence over the selected agent configuration. Prompt files set with `prompts.system_file` resolve relative to `scam.yml`.

The default `shell` protocol expects one fenced `mswea_bash_command` per model response. `native` uses model tool calling and supports built-in tool selection and MCP servers. MCP server configuration supports `stdio` (`command`, optional `args`, `env`, `env_from`, `cwd`) and `http` (`url`, optional `headers_env`) transports. Only use servers and configurations you trust. See the [Workshop agent documentation at the source commit](https://github.com/iwillig/workshop/blob/65f1156c50237beab3f109851a862f6d23bd362f/docs/agent.rst) for detailed inherited behavior.

For a full-screen, multi-turn session, run `pipenv run scam chat`. Enter a request and press Enter; use Shift+Enter or Ctrl+J for a new line (terminal support varies). Follow-up requests retain the conversation context. Use `/help` to list commands, `/session` to view session status, `/new` to begin a new conversation, or `/exit` and `/quit` to leave. Ctrl+Q or Ctrl+C also quits when no turn is running. During a turn, Ctrl+C requests a stop at the next safe boundary. Unknown slash commands are not sent to the model. Agent responses render Markdown, including code blocks and lists; user input and tool progress remain plain text. Completed tool calls appear in full-width blocks: blue for success, orange for failure, and gray when the result is unknown. Each block includes a text status label and a bounded output preview. `scam chat --help` lists agent, model, and working-directory options.

Chat saves conversation state in a private SQLite database at `$XDG_DATA_HOME/scam/scam.sqlite3` (or `~/.local/share/scam/scam.sqlite3`). Use `/sessions` to list saved sessions and `scam chat --resume ID` to resume a safely completed session with the same model and working directory. Incomplete or stopped sessions cannot be resumed. Chat disables separate trajectory output and optional LLM response logging. Database contents can include sensitive prompts and tool output; filesystem permissions are not encryption, and providers may retain their own records. Chat currently requires the interactive agent class and a local environment. Limits apply to the entire conversation, including time spent waiting for input; use `/new` after a limit or other failure. Stopping does not interrupt an in-progress model request or tool: it finishes before the agent stops, and already-running parallel tools may also finish. Remote work or side effects cannot be undone. After stopping, use `/new` before the next request. You cannot quit from the UI until the current operation finishes. Changes to SCAM's own Python code require restarting SCAM to load them.

The `run` command remains a single-task foreground run; use `--no-live` for plain output. A `Submitted` status means the agent submitted an answer, not that the work is correct.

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

Trajectories retain the inherited `trajectory_format`, `info`, and `messages` fields. The additive `scam_record.version` is `1`: `started_at_unix` and `elapsed_seconds` identify timing; `outcome` is null until an exit; `model_calls` counts attempts; `usage.input` and `usage.output` are totals or null if unavailable; `estimated_cost` is null unless complete usage and nonzero input and output prices are available. Effective component configuration, status, and submission are in `info`; actions and observations are in `messages`. Records can represent incomplete runs and are not a resume mechanism.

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

Fixture paths are relative to the suite file. Run `scam eval run suite.yml --agent coding`; SCAM copies each fixture to a temporary directory, runs the agent there, and executes the check. A case passes only if the agent submits and the check exits zero. Results are saved to the SCAM database. Compare runs with `scam eval compare BEFORE_ID AFTER_ID`.

**A fixture copy is not a sandbox.** The agent and check run with your user privileges and inherited environment, can access files outside the copy, and can disclose secrets. Only run trusted suites in a disposable environment. A temporary copy is deleted after the case; check output and records may contain sensitive data.

## Testing and provenance

The offline tests use fake models. To opt into a live native-protocol provider smoke test, run `SCAM_LIVE_MODEL=your-model-id pipenv run pytest tests/test_provider_live.py`. It requires provider credentials and network access, and may incur charges. A successful response does not prove tool-calling support; verify that separately with a small task in a disposable workspace.

See [implementation-plan.md](implementation-plan.md) for the extraction plan and [PROVENANCE.md](PROVENANCE.md) for source attribution and the outstanding licensing review.
