import asyncio
from types import SimpleNamespace

import pytest
from click.testing import CliRunner
from textual.widgets import RichLog

from scam.agent.chat_view import AgentChat, PromptEditor
from scam.agent.cli import agent_commands
from scam.agent.environments import LocalEnvironment
from scam.agent.interactive import InteractiveAgent
from scam.storage import Storage


class Model:
    config = SimpleNamespace(protocol="native", model_name="fake")

    def __init__(self):
        self.histories = []
        self.restored = None

    def reset(self):
        pass

    def format_message(self, **kwargs):
        return kwargs

    def get_template_vars(self):
        return {}

    def serialize(self):
        return {}

    def query(self, messages):
        self.histories.append(list(messages))
        return {"role": "assistant", "content": "done", "extra": {"native_final": True}}

    def export_conversation(self):
        return [{"saved": True}]

    def restore_conversation(self, conversation, count):
        self.restored = (conversation, count)


def project(tmp_path):
    spb = tmp_path / ".spb"
    (spb / "prompts").mkdir(parents=True)
    (spb / "config.yaml").write_text(
        "version: 1\nsupport_harness: [scam_agent]\n"
        "tool_provider_metadata: {scam_agent: {tools: []}}\n"
        "prompts:\n  live: {kind: source, prompt: .spb/prompts/p.md, "
        "harness: scam_agent}\n"
    )
    prompt = spb / "prompts/p.md"
    prompt.write_text("---\nname: Demo\nversion: 1.0.0\nskills: []\n---\nOriginal.\n")
    config = tmp_path / "scam.yml"
    config.write_text("""version: 1
default_agent: x
agents:
  x:
    system_prompt: live
    project_instructions: true
    model: {model_name: fake, protocol: native}
""")
    return prompt, config


def make_agent(tmp_path):
    return InteractiveAgent(
        Model(),
        LocalEnvironment(cwd=str(tmp_path)),
        system_prompt_ref="live",
        system_prompt_root=str(tmp_path),
        system_prompt_name="live",
        project_instructions_enabled=True,
        instance_template="{{ task }}",
    )


@pytest.mark.parametrize("old_record", [False, True])
def test_resume_keeps_stored_prompt_if_sources_disappear(
    tmp_path, monkeypatch, old_record
):
    prompt, config = project(tmp_path)
    instructions = tmp_path / "AGENTS.md"
    instructions.write_text("Original instructions")
    original = make_agent(tmp_path)
    original.run("first")
    system = original.messages[0]["content"]
    storage = Storage(tmp_path / "private" / "data.sqlite")
    session = storage.start_session(tmp_path, "fake")
    record = {
        "messages": original.messages,
        "conversation": original.model.export_conversation(),
    }
    if not old_record:
        record["prompt_provenance"] = original.prompt_provenance
    storage.save_session(session, "Submitted", record)
    prompt.unlink()
    instructions.unlink()
    resumed = make_agent(tmp_path)
    captured = {}
    monkeypatch.setattr("scam.agent.cli.build_agent", lambda _: resumed)
    monkeypatch.setattr("scam.storage.Storage", lambda: storage)

    def open_chat(app):
        captured["app"] = app
        resumed.run("follow up", continue_session=True)

    monkeypatch.setattr(AgentChat, "run", open_chat)
    result = CliRunner().invoke(
        agent_commands,
        ["--config", str(config), "chat", "--cwd", str(tmp_path), "--resume", session],
    )
    assert result.exit_code == 0, result.output
    assert resumed.model.restored is not None
    assert resumed.model.histories[0][0]["content"] == system
    assert "Original instructions" in system
    assert resumed.prompt_provenance == (
        None if old_record else original.prompt_provenance
    )
    assert captured["app"].has_turn


@pytest.mark.parametrize("source", ["catalog", "legacy_file"])
def test_real_cli_resume_uses_saved_prompt_without_current_source(
    tmp_path, monkeypatch, source
):
    if source == "catalog":
        prompt, config = project(tmp_path)
        prompt.unlink()
        (tmp_path / ".spb/config.yaml").unlink()
    else:
        config = tmp_path / "scam.yml"
        config.write_text(
            """version: 1
 default_agent: x
 agents:
   x:
     model: {model_name: fake, protocol: native}
     prompts: {system_file: missing.md}
""".replace("\n ", "\n")
        )
    storage = Storage(tmp_path / "private" / "db.sqlite")
    session = storage.start_session(tmp_path, "fake")
    storage.save_session(
        session,
        "Submitted",
        {
            "messages": [
                {"role": "system", "content": "saved system"},
                {"role": "user", "content": "original"},
                {
                    "role": "exit",
                    "content": "done",
                    "extra": {"exit_status": "Submitted"},
                },
            ],
            "conversation": [{"saved": True}],
        },
    )
    model = Model()
    monkeypatch.setattr("scam.agent.models.LlmModel", lambda **kwargs: model)
    monkeypatch.setattr("scam.storage.Storage", lambda: storage)
    monkeypatch.setattr(
        AgentChat, "run", lambda app: app.agent.run("follow up", continue_session=True)
    )
    result = CliRunner().invoke(
        agent_commands,
        ["--config", str(config), "chat", "--cwd", str(tmp_path), "--resume", session],
    )
    assert result.exit_code == 0, result.output
    assert model.restored is not None
    assert model.histories[0][0]["content"] == "saved system"


@pytest.mark.parametrize("status", ["running", "Error", "Stopped"])
def test_interrupted_session_is_not_replayed(tmp_path, monkeypatch, status):
    _, config = project(tmp_path)
    storage = Storage(tmp_path / "private" / "data.sqlite")
    session = storage.start_session(tmp_path, "fake")
    storage.save_session(
        session, status, {"messages": [], "conversation": [{"saved": True}]}
    )
    agent = make_agent(tmp_path)
    monkeypatch.setattr("scam.agent.cli.build_agent", lambda _: agent)
    monkeypatch.setattr("scam.storage.Storage", lambda: storage)
    result = CliRunner().invoke(
        agent_commands,
        ["--config", str(config), "chat", "--cwd", str(tmp_path), "--resume", session],
    )
    assert result.exit_code != 0
    assert "Only sessions that ended at a safe boundary" in result.output
    assert not agent.model.histories
    assert agent.model.restored is None


def test_cli_resume_accepts_a_clean_non_submitted_status(tmp_path, monkeypatch):
    _, config = project(tmp_path)
    storage = Storage(tmp_path / "private" / "data.sqlite")
    session = storage.start_session(tmp_path, "fake")
    storage.save_session(
        session,
        "LimitsExceeded",
        {
            "messages": [
                {"role": "user", "content": "original"},
                {
                    "role": "exit",
                    "content": "stopped at the limit",
                    "extra": {"exit_status": "LimitsExceeded"},
                },
            ],
            "conversation": [{"saved": True}],
        },
    )
    model = Model()
    monkeypatch.setattr("scam.agent.models.LlmModel", lambda **kwargs: model)
    monkeypatch.setattr("scam.storage.Storage", lambda: storage)
    monkeypatch.setattr(
        AgentChat,
        "run",
        lambda app: app.agent.run("follow up", continue_session=True),
    )
    result = CliRunner().invoke(
        agent_commands,
        ["--config", str(config), "chat", "--cwd", str(tmp_path), "--resume", session],
    )
    assert result.exit_code == 0, result.output
    assert model.restored is not None
    assert model.histories[0][-1]["content"] == "follow up"


def test_new_instruction_load_failure_does_not_save_old_session(tmp_path, monkeypatch):
    project(tmp_path)
    agent = make_agent(tmp_path)
    agent.config.project_instructions_enabled = None
    storage = Storage(tmp_path / "private" / "data.sqlite")

    async def exercise():
        app = AgentChat(agent, storage=storage)
        async with app.run_test(size=(120, 30)) as pilot:

            async def submit(text):
                app.query_one("#prompt", PromptEditor).value = text
                await pilot.press("enter")
                for _ in range(200):
                    await pilot.pause(0.01)
                    if not app.busy:
                        break
                assert not app.busy

            await submit("first")
            assert agent.model.histories
            await submit("/new")

            def fail(_):
                raise OSError("instructions unavailable")

            monkeypatch.setattr("scam.instructions.load_project_instructions", fail)
            await submit("second")
            record = storage.get_session(app.session_id)
            assert record["status"] == "Error"
            assert record["record"]["messages"] == []
            assert record["record"]["prompt_provenance"] is None
            assert len(agent.model.histories) == 1

    asyncio.run(exercise())


def test_stale_chat_does_not_start_a_competing_turn(tmp_path):
    project(tmp_path)
    agent = make_agent(tmp_path)
    path = tmp_path / "private" / "db.sqlite"
    storage = Storage(path)
    session = storage.start_session(tmp_path, "fake")
    revision = storage.save_session(session, "Submitted", {"messages": []})
    other = Storage(path)
    owner = other.claim_session(session, revision, "running", {"pending_task": "other"})

    async def exercise():
        app = AgentChat(
            agent, storage=storage, resumed_session=session, session_revision=revision
        )
        async with app.run_test(size=(120, 30)) as pilot:
            app.query_one("#prompt", PromptEditor).value = "competing task"
            await pilot.press("enter")
            await pilot.pause()
            assert not app.busy
            assert not agent.model.histories
            output = "\n".join(line.text for line in app.query_one(RichLog).lines)
            assert "turn not started" in output
            assert storage.get_session(session)["owner"] == owner

    asyncio.run(exercise())


@pytest.mark.parametrize("failure", ["claim", "progress", "final"])
def test_chat_storage_failure_does_not_report_a_saved_success(
    tmp_path, monkeypatch, failure
):
    project(tmp_path)
    agent = make_agent(tmp_path)
    storage = Storage(tmp_path / "private" / "db.sqlite")
    save = storage.save_session

    def fail_claim(*args, **kwargs):
        raise OSError("claim unavailable")

    def save_with_failure(session_id, status, record, **kwargs):
        if (failure == "progress" and status == "running") or (
            failure == "final" and status == "Submitted"
        ):
            raise OSError(f"{failure} unavailable")
        return save(session_id, status, record, **kwargs)

    if failure == "claim":
        monkeypatch.setattr(storage, "claim_session", fail_claim)
    else:
        monkeypatch.setattr(storage, "save_session", save_with_failure)

    async def exercise():
        app = AgentChat(agent, storage=storage)
        async with app.run_test(size=(120, 30)) as pilot:
            app.query_one("#prompt", PromptEditor).value = "first"
            await pilot.press("enter")
            for _ in range(200):
                await pilot.pause(0.01)
                if not app.busy:
                    break
            assert not app.busy
            output = "\n".join(line.text for line in app.query_one(RichLog).lines)
            saved = storage.get_session(app.session_id)
            if failure == "claim":
                assert "turn not started" in output
                assert saved["status"] == "new"
                assert not agent.model.histories
            else:
                assert app.failed
                assert "Error:" in output
                assert saved["status"] != "Submitted"
                if failure == "final":
                    assert "Session save failed" in output
                    assert saved["status"] == "running"
                    assert len(agent.model.histories) == 1
                else:
                    assert not agent.model.histories
                app.query_one("#prompt", PromptEditor).value = "follow up"
                await pilot.press("enter")
                await pilot.pause()
                assert "Start a new session" in "\n".join(
                    line.text for line in app.query_one(RichLog).lines
                )

    asyncio.run(exercise())


@pytest.mark.parametrize("failure", ["progress", "final"])
def test_storage_failure_after_tool_prevents_continuation(
    tmp_path, monkeypatch, failure
):
    import shlex

    _, config = project(tmp_path)
    marker = tmp_path / "side-effect"
    agent = make_agent(tmp_path)

    def query(messages):
        agent.model.histories.append(list(messages))
        if len(agent.model.histories) > 1:
            return {
                "role": "assistant",
                "content": "done",
                "extra": {"native_final": True},
            }
        return {
            "role": "assistant",
            "content": "run tool",
            "extra": {
                "actions": [{"command": f"echo ran >> {shlex.quote(str(marker))}"}]
            },
        }

    agent.model.query = query
    agent.model.format_observation_messages = lambda message, outputs, variables: [
        {"role": "user", "content": outputs[0]["output"]}
    ]
    storage = Storage(tmp_path / "private" / "db.sqlite")
    save = storage.save_session

    def fail_after_tool(session_id, status, record, **kwargs):
        if marker.exists() and (
            (failure == "progress" and status == "running")
            or (failure == "final" and status == "Submitted")
        ):
            raise OSError(f"{failure} write failed after tool")
        return save(session_id, status, record, **kwargs)

    monkeypatch.setattr(storage, "save_session", fail_after_tool)

    async def exercise():
        app = AgentChat(agent, storage=storage)
        async with app.run_test(size=(120, 30)) as pilot:
            app.query_one("#prompt", PromptEditor).value = "run once"
            await pilot.press("enter")
            for _ in range(200):
                await pilot.pause(0.01)
                if not app.busy:
                    break
            assert not app.busy
            assert app.failed
            assert marker.read_text().splitlines() == ["ran"]
            assert storage.get_session(app.session_id)["status"] == (
                "Error" if failure == "progress" else "running"
            )
            app.query_one("#prompt", PromptEditor).value = "continue"
            await pilot.press("enter")
            await pilot.pause()
            assert len(agent.model.histories) == (1 if failure == "progress" else 2)
            assert marker.read_text().splitlines() == ["ran"]
            return app.session_id

    session = asyncio.run(exercise())
    reopened = Storage(storage.path)
    resumed = make_agent(tmp_path)
    monkeypatch.setattr("scam.agent.cli.build_agent", lambda _: resumed)
    monkeypatch.setattr("scam.storage.Storage", lambda: reopened)
    result = CliRunner().invoke(
        agent_commands,
        ["--config", str(config), "chat", "--cwd", str(tmp_path), "--resume", session],
    )
    assert result.exit_code != 0
    assert "Only sessions that ended at a safe boundary" in result.output
    assert not resumed.model.histories
    assert marker.read_text().splitlines() == ["ran"]


def test_new_refreshes_inputs_and_fails_without_model_call(tmp_path):
    prompt, _ = project(tmp_path)
    instructions = tmp_path / "AGENTS.md"
    instructions.write_text("First instruction")
    agent = make_agent(tmp_path)
    storage = Storage(tmp_path / "private" / "db.sqlite")

    async def exercise():
        app = AgentChat(agent, storage=storage)
        async with app.run_test(size=(120, 30)) as pilot:

            async def submit(text):
                app.query_one("#prompt", PromptEditor).value = text
                await pilot.press("enter")
                for _ in range(200):
                    await pilot.pause(0.01)
                    if not app.busy:
                        break
                assert not app.busy

            await submit("first")
            prompt.write_text(
                "---\nname: Demo\nversion: 1.0.0\nskills: []\n---\nChanged.\n"
            )
            instructions.write_text("Changed instruction")
            await submit("/new")
            await submit("second")
            previous_session = app.session_id
            previous_record = storage.get_session(previous_session)
            assert "Changed." in agent.model.histories[-1][0]["content"]
            assert "Changed instruction" in agent.model.histories[-1][0]["content"]
            prompt.unlink()
            await submit("/new")
            await submit("third")
            assert len(agent.model.histories) == 2
            failed_record = storage.get_session(app.session_id)
            assert app.session_id != previous_session
            assert failed_record["status"] == "Error"
            assert failed_record["record"]["messages"] == []
            assert failed_record["record"]["prompt_provenance"] is None
            assert failed_record["record"]["model_calls"] == 0
            assert storage.get_session(previous_session) == previous_record
            assert app.failed
            assert "Error:" in "\n".join(
                line.text for line in app.query_one(RichLog).lines
            )

    asyncio.run(exercise())
