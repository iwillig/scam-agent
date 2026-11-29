# SCAM interactive and evaluation implementation plan

## Scope and decisions

Implement the six priorities from the Pi/SCAM comparison: a better prompt editor, live feedback, safer interruption and continuation, saved sessions, local evaluation suites, and project instructions. Preserve the existing batch command and user README content.

- Save sessions and evaluation records in SQLite using SQLAlchemy, under the user's data directory. Treat stored content as sensitive; use private filesystem permissions and never deliberately store API keys.
- Evaluation suites operate on disposable copies of local fixtures. This is not a security sandbox: only trusted tasks, commands, and checks may run.
- Implement in small stages with deterministic tests and document limitations rather than silently claiming Pi feature parity.

## Stages

1. **Storage foundation:** define a versioned SQLite schema, private database creation, session and evaluation records, atomic writes, and tests. Handle sensitive data and incompatible schema versions explicitly.
2. **Session persistence:** save conversation messages and run state during chat; list and resume sessions. Never replay a potentially side-effecting action after a crash. Recover only conversations at a known safe boundary; incomplete runs must be clearly marked.
3. **Interruption:** improve stopping without claiming that remote requests or already-started side effects can be undone. Preserve valid conversation/tool-call ordering before allowing continuation.
4. **Input and feedback:** add multiline prompt entry and display streamed model output and concise tool results without losing Markdown rendering or the minimal full-screen layout.
5. **Project instructions:** discover a documented project instruction file for the workspace, include it in the system context, and make its trust implications visible.
6. **Local task evaluation:** define versioned YAML task suites, copy fixtures to disposable directories, execute cases with limits, collect structured outcomes and metrics, and compare saved runs. Do not treat model submission alone as correctness; run explicit case checks.
7. **Verification and documentation:** test migrations, privacy, interrupted tool calls, real conversation restoration, editor behavior, fake-model evaluation and comparisons, and batch regressions. Keep real-provider tests opt-in. Append setup and security documentation to the README without deleting existing text.
