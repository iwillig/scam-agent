import asyncio
from collections.abc import Callable

from click.testing import CliRunner

from scam.agent.chat_view import AgentChat, PromptEditor
from scam.agent.cli import agent_commands
from scam.agent.default_agent import DefaultAgent
from scam.agent.environments import LocalEnvironment


class FakeModel:
    def __init__(self):
        self.reset_count = 0
        self.histories = []

    def reset(self):
        self.reset_count += 1

    def format_message(self, **kwargs):
        return kwargs

    def get_template_vars(self):
        return {}

    def serialize(self):
        return {}

    def query(self, messages):
        self.histories.append(list(messages))
        return {
            "role": "assistant",
            "content": "answer",
            "extra": {"native_final": True},
        }


def test_session_preserves_context_and_new_run_resets(tmp_path):
    model = FakeModel()
    agent = DefaultAgent(model, LocalEnvironment(cwd=str(tmp_path)))
    assert agent.run("UNIQUE_INITIAL_TASK_123")["exit_status"] == "Submitted"
    assert agent.run("second", continue_session=True)["exit_status"] == "Submitted"
    assert model.reset_count == 1
    assert any(
        "UNIQUE_INITIAL_TASK_123" in m.get("content", "") for m in model.histories[1]
    )
    assert model.histories[1][-1]["content"] == "second"
    agent.run("fresh")
    assert model.reset_count == 2
    assert not any(
        m.get("role") == "user" and "UNIQUE_INITIAL_TASK_123" in m.get("content", "")
        for m in model.histories[-1]
    )


def test_cli_chat_launches_selected_agent(monkeypatch, tmp_path):
    config = tmp_path / "scam.yml"
    config.write_text(
        "version: 1\ndefault_agent: x\nagents:\n  x:\n    model: {model_name: test}\n"
    )
    captured = {}
    from scam.agent.interactive import InteractiveAgent

    agent = InteractiveAgent(FakeModel(), LocalEnvironment())
    monkeypatch.setattr(
        "scam.agent.cli.build_agent",
        lambda config: captured.update(config=config) or agent,
    )
    monkeypatch.setattr(AgentChat, "run", lambda self: captured.update(started=True))
    result = CliRunner().invoke(
        agent_commands, ["--config", str(config), "chat", "--cwd", str(tmp_path)]
    )
    assert result.exit_code == 0, result.output
    assert captured["started"]
    assert captured["config"]["agent"]["output_path"] is None
    assert captured["config"]["environment"]["cwd"] == str(tmp_path)


def test_chat_ui_multiple_turns_and_reset():
    class Agent:
        progress_sink: Callable[[str], None]

        def __init__(self):
            self.calls = []

        def run(self, task, **kwargs):
            self.calls.append((task, kwargs["continue_session"]))
            self.progress_sink("[tool] read")
            return {"exit_status": "Submitted", "submission": "done"}

    async def exercise():
        agent = Agent()
        app = AgentChat(agent)
        async with app.run_test() as pilot:
            for value in ("first", "second", "/new", "third"):
                app.query_one("#prompt", PromptEditor).value = value
                await pilot.press("enter")
                for _ in range(100):
                    await pilot.pause(0.01)
                    if not app.busy:
                        break
                assert not app.busy
            assert agent.calls == [("first", False), ("second", True), ("third", False)]

    asyncio.run(exercise())
