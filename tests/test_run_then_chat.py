from types import SimpleNamespace

from click.testing import CliRunner

from scam.agent.cli import agent_commands
from scam.agent.environments import LocalEnvironment
from scam.agent.interactive import InteractiveAgent
from scam.storage import Storage


class Model:
    config = SimpleNamespace(protocol="native", model_name="fake")

    def __init__(self, error=False):
        self.error = error
        self.calls = 0
        self.histories = []

    def reset(self):
        pass

    def get_template_vars(self):
        return {}

    def format_message(self, **kwargs):
        return kwargs

    def serialize(self):
        return {}

    def query(self, messages):
        self.calls += 1
        self.histories.append(list(messages))
        if self.error:
            raise RuntimeError("provider unavailable")
        return {
            "role": "assistant",
            "content": "finished",
            "extra": {"native_final": True},
        }


def setup_cli(tmp_path, monkeypatch, *, error=False):
    config = tmp_path / "scam.yml"
    config.write_text(
        "version: 1\ndefault_agent: x\nagents:\n  x:\n    model: {model_name: fake, protocol: native}\n"
    )
    model = Model(error)
    agent = InteractiveAgent(model, LocalEnvironment(cwd=str(tmp_path)))
    storage = Storage(tmp_path / "private" / "db.sqlite")
    captured = {}
    monkeypatch.setattr("scam.agent.cli.build_agent", lambda config: agent)
    monkeypatch.setattr("scam.storage.Storage", lambda: storage)
    monkeypatch.setattr(
        "scam.agent.chat_view.AgentChat.run", lambda self: captured.update(app=self)
    )
    return config, agent, storage, captured


def test_task_then_chat_preserves_conversation(tmp_path, monkeypatch):
    config, agent, storage, captured = setup_cli(tmp_path, monkeypatch)
    outcome = CliRunner().invoke(
        agent_commands,
        ["--config", str(config), "run", "--task", "initial task", "--interactive"],
    )
    assert outcome.exit_code == 0, outcome.output
    app = captured["app"]
    assert app.has_turn and not app.failed
    assert app.initial_result["submission"] == "finished"
    assert storage.get_session(app.session_id)["status"] == "Submitted"
    assert agent.run("follow up", continue_session=True)["exit_status"] == "Submitted"
    assert agent.model.calls == 2
    assert any("initial task" in m.get("content", "") for m in agent.model.histories[1])


def test_task_error_opens_chat_without_replaying(tmp_path, monkeypatch):
    config, agent, storage, captured = setup_cli(tmp_path, monkeypatch, error=True)
    outcome = CliRunner().invoke(
        agent_commands,
        ["--config", str(config), "run", "--task", "initial task", "--interactive"],
    )
    assert outcome.exit_code == 0, outcome.output
    app = captured["app"]
    assert app.failed
    assert "provider unavailable" in str(app.initial_error)
    assert storage.get_session(app.session_id)["status"] == "Error"
    assert agent.model.calls == 1


def test_initial_task_and_error_are_visible_in_chat(tmp_path):
    import asyncio

    from textual.widgets import RichLog

    from scam.agent.chat_view import AgentChat

    async def exercise():
        agent = InteractiveAgent(Model(), LocalEnvironment(cwd=str(tmp_path)))
        app = AgentChat(
            agent,
            resumed_session="saved",
            initial_task="inspect this",
            initial_error=RuntimeError("broken"),
        )
        async with app.run_test() as pilot:
            await pilot.pause()
            output = "\n".join(line.text for line in app.query_one(RichLog).lines)
            assert "inspect this" in output
            assert "broken" in output
            assert "/new" in output
            assert app.failed

    asyncio.run(exercise())


def test_docker_is_rejected_before_task(tmp_path, monkeypatch):
    config, agent, storage, captured = setup_cli(tmp_path, monkeypatch)
    result = CliRunner().invoke(
        agent_commands,
        [
            "--config",
            str(config),
            "run",
            "--task",
            "task",
            "--interactive",
            "--image",
            "test",
        ],
    )
    assert result.exit_code != 0
    assert agent.model.calls == 0
    assert "local environment" in result.output
