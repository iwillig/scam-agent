# SCAM agent extraction implementation plan

## Objective

Extract the Workshop coding agent into SCAM as the starting point for a configurable coding agent designed for benchmarking and evaluation. Preserve working behavior first, then evolve the product and evaluation interfaces independently.

This plan is based on Workshop commit [`65f1156c50237beab3f109851a862f6d23bd362f`](https://github.com/iwillig/workshop/tree/65f1156c50237beab3f109851a862f6d23bd362f).

## Recommendation

Copy the working Workshop agent and relevant tests into a new `scam` package, then remove Workshop-specific integrations at the boundaries. Do not pull the entire Workshop application into SCAM or make broad behavioral changes during the initial extraction.

## Current state

### SCAM

- `readme.md` describes a configurable coding agent focused on benchmarking and evaluation, using Python Click and Datasette's `llm` library.
- `Pipfile` and `Pipfile.lock` define dependencies and Python 3.15.
- There is no application package, CLI entry point, test suite, or packaging metadata yet.

### Workshop agent

The implementation extends beyond `workshop/agent`:

| Area | Implementation | Extraction assessment |
| --- | --- | --- |
| Agent loop | `agent/default_agent.py` | Core starting point: model calls, action execution, limits, errors, and trajectory saving |
| Models | `agent/models.py` | Keep `llm` integration, shell and native tool protocols, usage and cost accounting |
| Execution | `agent/environments.py` | Keep local and Docker environments, with existing safety caveats |
| Tools | `agent/builtin_tools.py`, `mcp_*` | Keep read/edit/bash and MCP support; retain explicit tool selection |
| Configuration | `agent_config/`, parts of `workshop/config.py` | Extract agent-specific configuration and remove unrelated project settings |
| CLI and display | `agent/cli.py`, `interactive.py`, `live_*`, `supervised.py` | Adapt to `scam`; the interactive display is a foreground run, not yet a multi-turn chat |
| Tests and docs | `tests/test_agent*.py`, `docs/agent.rst` | Port relevant tests and current documentation alongside the code |

The agent supports fenced-shell and native tool-call protocols, bounded tool output, configurable limits, and optional JSON trajectories. Existing tests cover much of the behavior needed for a baseline.

## Gaps and risks

1. **Interactive mode:** Workshop's live terminal view reports progress for a single task; it is not a persistent conversational coding session. SCAM's README describes interaction similar to major coding agents. Do not label the existing view a complete implementation of that goal.
2. **Metrics:** Workshop records model calls, reported usage, configured-price costs, messages, and exit status. Benchmark and evaluation packages are separate. Copying the agent alone does not provide SCAM's full benchmarking workflow.
3. **Configuration coupling:** The builder imports `research_context` GitHub and Git review tools, and agent selection depends on broader `workshop/config.py` code. Extract the agent-specific behavior explicitly. Remove those integrations initially or introduce a clean optional boundary; do not retain imports into Workshop.
4. **Execution safety:** Local commands run without confirmation using the user's permissions and environment. Docker is not a hardened sandbox. Trajectories and optional model logs can contain sensitive information. Document these behaviors prominently.
5. **Limits:** Cost depends on provider usage and configured prices; defaults do not reliably constrain spending. Step and wall-time limits are checked between calls, not while a model request or tool is running.
6. **Dependencies:** Workshop uses Jinja2, Pydantic, and version-constrained MCP/Textual APIs; SCAM's current Pipfile does not explicitly declare all of these or matching constraints. The MCP client uses an SDK-private import, making version compatibility particularly important.
7. **Provenance and licensing:** The loop identifies itself as ported from mini-swe-agent. Preserve attribution and verify applicable licenses and notices before distributing the extraction; the complete licensing chain has not yet been established.

## Implementation phases

### 1. Establish the extraction baseline

- Record the Workshop source commit and inventory the files and tests being copied.
- Add SCAM packaging metadata, a `scam` console entry point, and test/development dependencies.
- Reconcile and lock direct dependencies, including Jinja2 and Pydantic. Start with Workshop-compatible versions rather than assuming SCAM's current lock is compatible.
- Keep Python 3.15 initially, consistent with both projects; evaluate broader support separately.

**Done when:** A clean environment can install SCAM and run its initial test suite.

### 2. Move the core agent and tests

- Copy the core loop, model adapter, prompts, serialization, exceptions, built-in tools, and environments into `scam/agent/`.
- Rewrite imports and identifiers; keep behavior unchanged where practical.
- Port the corresponding deterministic Workshop tests, including native/shell protocols, limits, tool errors, output bounds, cleanup, and repeated runs.
- Preserve trajectory compatibility initially, including the mini-swe-agent format marker where it remains accurate.

**Done when:** Fake-model tests exercise a complete task through submission and failure paths without network access.

### 3. Extract configuration and assembly

- Create a SCAM-specific loader and builder for `scam.yml`, retaining named agents and configuration-relative prompt paths.
- Bring across validation, defaults, model options, tools, environments, and limit handling.
- Remove direct GitHub/Git review dependencies from the baseline builder; reject unsupported tool names clearly.
- Define CLI-overrides-config precedence and test invalid and missing configuration.

**Done when:** A named SCAM agent can be built independently of `workshop` and `research_context`.

### 4. Add CLI, display, and MCP

- Adapt the Click command as `scam run --task ...`, with agent, model, cwd, limits, and trajectory options.
- Port the plain foreground path first, then the live view/supervisor and its tests.
- Port MCP integration and tests against controlled test servers, including lifecycle cleanup and tool-call IDs.
- Document that this is currently a single-task foreground interface; multi-turn chat is a subsequent feature.

**Done when:** CLI integration tests cover successful submission, nonzero failure exits, interruption, and configuration overrides.

### 5. Make metrics useful for evaluation

- Preserve current trajectories and usage/cost data, then define a documented, versioned SCAM run-record contract.
- Include effective configuration, timestamps/durations, outcome, model calls, tool calls/results, usage, and estimated cost, with explicit representation of unavailable usage or prices.
- Define privacy, storage location, overwrite, and retention behavior before making recording automatic.
- Assess Workshop's `agent_benchmark` and `agent_eval` packages separately for a later extraction; they are adjacent systems, not dependencies to copy blindly.

**Done when:** A deterministic run produces a documented record that an independent consumer can read and compare.

### 6. Verify and document

- Run the ported offline suite and CLI smoke tests in a disposable workspace.
- Add an opt-in real-provider smoke test for `llm` and native tool compatibility; do not require credentials or incur costs in the default suite.
- Document setup, `scam.yml`, both protocols, limitations, sensitive-data handling, and execution risks.
- Check that no runtime imports or configuration paths still refer to Workshop.

## First milestone

Produce a packaged `scam run` that executes one task using a fake model in tests and a configured `llm` model in practice, with local execution, both existing protocols, and an optional trajectory. Then add the live interface and MCP before building the benchmark layer.
