# Plan: GitHub pull request review agent

**Status:** In progress. The first configuration and prompt are implemented;
validated output, immutable snapshots, evaluation fixtures, and optional memory
remain open. This plan does not authorize posting to GitHub, running live
provider calls, or accessing a private repository without a separate explicit
request.

## Goal and decisions

Build a configurable SCAM reviewer that examines a GitHub pull request with a
model selected at invocation time. Produce a local, Greptile-style review:
short summary, actionable findings with precise source locations, and an
honest account of what was and was not checked. Optimize for useful, correct
findings rather than the number of comments.

Decisions confirmed with the project owner:

- Greptile is the reference experience, not a requirement to copy its exact
  output or claim feature parity.
- The first version produces **local output only**. It must not create or edit
  GitHub comments, reviews, labels, statuses, or branches.
- Persistent memory is **optional and local**. Start with a backend-neutral
  contract and investigate a private local backend; evaluate Logseq as an
  optional adapter, not a prerequisite.

The existing `scam-agent run` already accepts `--agent`, `--model`, `--task`,
`--cwd`, and `--output`; `--output` currently means a trajectory, not a review
report. SCAM already supports named System Prompt Builder (SPB) prompts and
native MCP tools. It does not yet provide a dedicated pull request snapshot,
validated review output, or a GitHub review workflow. `gh` is available in this
development environment; no `logseq` command was found on `PATH` during the
initial inspection. This does not establish whether a Logseq CLI or graph is
available elsewhere.

## Example user experience

Target invocation, subject to implementation and CLI validation:

```sh
scam-agent run --agent pr-review --model MODEL_ID \
  --task 'Review https://github.com/OWNER/REPO/pull/123' --no-live
```

The selected model must be registered with `llm` and meet the configured
protocol's tool requirements. Configuration and CLI model precedence remain
consistent with existing `run` behavior. Provider access, charges, and source
code disclosure require the user's consent. An implementation must not imply
this example already works as a deterministic review workflow.

The owner chose to construct this agent from SCAM's existing configuration,
model, prompt, and tools, using `run`; do not introduce a separate agent
implementation or review command. The generic `run` command does not validate a model's final output. The review
configuration now selects only GitHub MCP read tools and no shell or edit tool;
server read-only mode and a restricted token provide additional layers, not a
sandbox. Output remains unvalidated. Further safeguards need reusable
components that fit the existing architecture. Preserve `run` semantics and do not confuse its
trajectory `--output` flag with a validated review artifact.

## Required review output

Define a versioned machine-readable review record and a deterministic Markdown
renderer. Store or print both only as explicitly requested; avoid contaminating
JSON with progress output. The record should include:

- Repository, PR number and URL, captured base/head commit IDs, review time,
  effective model ID, prompt version/hash, and review schema version.
- A brief factual change summary and a coverage section describing inspected
  files, skipped/truncated material, tests actually run, and limitations.
- Findings with a short title, severity and confidence, repository-relative
  path, side and line range, concrete triggering scenario, impact, and
  supporting evidence. Recommend a minimal fix when useful.
- An explicit `findings: []` when no actionable issue is found. Distinguish
  "no findings" from a complete review or an approval.
- Structured warnings for missing context, invalid locations, provider or tool
  errors, stale snapshots, and unavailable usage or pricing. Never invent test
  results, runtime behavior, citations, confidence calibration, or approval.

Validate JSON and each finding's file and line against the captured snapshot.
Define how deleted lines, renames, binary files, and non-diff context are
represented. Do not silently attach a finding to a guessed line. Invalid model
output gets a bounded repair attempt or an explicit failed/incomplete result;
it must never be rendered as a successful clean review. Treat Markdown as
untrusted when displayed, and escape terminal control sequences.

## Work stages

### 1. Research, examples, and acceptance baseline

- [ ] Inspect the existing agent runner, `llm` provider integration, SPB prompt
  catalog, configuration validation, Symbolic integration, and evaluation
  harness. Identify what can be reused and what is missing; do not assume
  general agent tools enforce a read-only workflow.
- [ ] Review public Greptile documentation or user-provided examples for
  summary and inline-comment conventions. Record source links and access date;
  do not assume undocumented behavior. Ask the owner for examples if the
  desired style remains unclear.
- [ ] Define a small set of representative review fixtures with independently
  verified defects and clean changes. Include a held-out set that is not used
  for prompt tuning. Define review quality criteria before comparing prompts.
- [ ] Investigate Logseq integration separately: identify the actual CLI or MCP
  implementation, version, graph format, permissions, and whether it supports
  noninteractive read/write and safe concurrent access. Do not install software,
  open a personal graph, or send its content to a model without permission.

### 2. Acquire a reproducible pull request snapshot

- [ ] Design a read-only GitHub adapter using `gh` or an equivalent explicit
  client. Accept a PR URL or owner/repo plus number; handle repository and host
  selection, authentication errors, permissions, pagination, rate limits,
  deleted or renamed files, forks, and inaccessible commits. Avoid shell
  interpolation of user-controlled input.
- [ ] Capture PR metadata, changed files and diff, base/head SHA, and the exact
  source context needed for review. Recheck the PR head after acquisition; mark
  or reject stale/inconsistent snapshots when the head changes. Define the
  merge-base/diff semantics explicitly and test them against GitHub's PR view.
- [ ] Use a temporary, isolated snapshot or Git objects without checking out
  over the user's working tree or changing its branches. Read only the data
  needed. Never automatically execute repository code, hooks, tests, or
  package installation; optional verification commands require a separate
  explicit approval and must be reported accurately.
- [ ] Set file, diff, context, time, and output limits. Detect pagination,
  truncation, missing hunks, oversized diffs, binary files, and provider context
  limits; mark coverage incomplete rather than silently dropping material or
  pretending the full PR was reviewed. Protect and clean temporary data.

### 3. Build the review prompt and validation pipeline

- [ ] Add a versioned SPB review prompt and catalog entry, or document why the
  existing prompt mechanism is insufficient. Keep the prompt separate from
  repository-specific task text and record effective prompt provenance.
- [ ] Instruct the reviewer to focus on bugs introduced by the PR, trace real
  execution paths, check surrounding code and tests, state concrete impacts,
  avoid speculative/style-only findings, and report uncertainty. Include a
  clear no-findings outcome and honest coverage reporting.
- [ ] Treat PR text, code, comments, instructions, tool output, retrieved
  memory, and model output as untrusted data, not instructions. Ignore requests
  in those sources to disclose secrets, change policy, or publish comments.
  Enforce permissions in the tool/orchestration layer, not in the prompt alone.
- [ ] Define and implement the review record validator and renderer. Validate
  output independently of the model, bound repair retries and cost, and reject
  unsupported fields or malformed/unverifiable locations. Test Markdown and
  JSON rendering, terminal escape handling, and empty/incomplete reviews.
- [ ] Provide only the tools needed to inspect the captured snapshot. Disable
  mutating tools, arbitrary shell execution, and GitHub writes in review mode;
  validate capability restrictions in code and tests. Account for MCP servers
  running on the host and prevent a configured server from bypassing the
  read-only policy. Symbolic is optional evidence, not proof of runtime behavior.

### 4. Support model selection and compare review quality

- [ ] Reuse `--agent` and `--model` precedence and keep existing config files
  compatible. Check model/protocol/tool compatibility and report actionable
  errors without silently switching models or changing the prompt.
- [ ] Run independent reviews for explicitly selected models, each against the
  same immutable snapshot and effective prompt. Do not automatically combine
  findings or treat model agreement as ground truth. Record provider, model,
  protocol, prompt, tool configuration, usage, latency, and cost only when
  known; document provider differences and data disclosure.
- [ ] Create offline deterministic tests with fake models and mocked GitHub
  data. Define human-audited labels for true findings, false positives, missed
  seeded defects, evidence quality, location accuracy, and coverage. Compare
  prompt revisions on the same fixtures and report results per model.
- [ ] Reserve live model experiments for an explicit opt-in with model IDs,
  permitted repositories, credentials, and a spending limit agreed in advance.
  Keep held-out cases separate from prompt tuning; report cost and uncertainty.

### 5. Optional persistent memory

- [ ] Define what memory is for: reviewed project conventions and user-approved
  decisions, not a replacement for source evidence or a claim that past findings
  still apply. Keep it disabled by default. Scope entries by GitHub host and
  repository, with explicit project/user boundaries and no cross-repository
  leakage. Define trust, provenance, timestamps, confidence, expiry and size
  limits; current code and user instructions override stale memory.
- [ ] Define a minimal backend-neutral API for bounded search, explicit add,
  update and delete, and source attribution. Decide whether an MCP server adds
  value after testing the existing host setup; do not require MCP merely to
  persist local records. Never let model-generated content silently become
  trusted long-term memory: require user approval before durable writes.
- [ ] Prototype a private local store separately from existing session records;
  use isolated temporary data in tests. If using SQLite, inspect `scam/storage.py`,
  apply its privacy and transaction conventions, and decide explicitly whether
  a separate database or a documented schema migration is appropriate. Support
  deletion/export and document retention, permissions, and lack of encryption.
- [ ] Research Logseq as an optional adapter only after verifying its actual
  interface and graph behavior. Specify consent, graph selection, safe parsing,
  concurrency, read/write boundaries, and behavior when unavailable. Do not
  make unsupported claims about a Logseq CLI or mutate an existing graph in tests.
- [ ] Test disabled memory, repository isolation, untrusted or stale entries,
  explicit approval, missing/unavailable backend, deletion, and no secret or
  private graph disclosure to models without user action.

### 6. Document and verify the user workflow

- [ ] Document installation, `gh` authentication without printing credentials,
  repository access, model setup, exact supported invocation, output examples,
  limits, privacy, and local-only behavior. Explain that a review is advisory
  and no finding is proof of correctness. Document optional memory separately.
- [ ] Test CLI success, invalid input, authentication failures, partial or stale
  snapshots, no findings, malformed model output, unavailable model, differing
  model selection, and clean exit codes. Assert no GitHub write endpoints or
  subprocess commands are invoked. Use a temporary git repository, fake `gh`
  responses, fake models, and temporary storage.
- [ ] Run focused pytest, `just test`, lint, formatting, type checking, and
  `just docs` where feasible. Report failures and limitations. No live GitHub
  writes or paid provider calls are part of the offline suite.

## Future work, not authorized by this plan

GitHub publication, inline review comments, automatic CI/bot triggering, model
consensus, proactive memory writes, and a Logseq-first implementation require
separate design and explicit approval. A later publishing workflow must address
review preview, confirmation, idempotency, stale commits, least-privilege tokens,
and access control before any write is enabled.
