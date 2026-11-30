"""Offline generated interactions for SCAM's Textual chat."""

import asyncio
import tempfile
from pathlib import Path
from types import SimpleNamespace

from hypothesis import given, settings
from hypothesis import strategies as st

from scam.agent.chat_view import AgentChat
from scam.agent.environments import LocalEnvironment
from scam.agent.interactive import InteractiveAgent
from scam.storage import Storage


class FakeAgent:
    def __init__(self):
        self.calls = []
        self.n_calls = 0

    def run(self, task, **kwargs):
        self.calls.append((task, kwargs["continue_session"]))
        self.n_calls += 1
        return {"exit_status": "Submitted", "submission": "done"}


async def submit(app, pilot, value):
    app.query_one("#prompt").value = value
    await pilot.press("enter")
    for _ in range(150):
        await pilot.pause(0.01)
        if not app.busy:
            return
    raise AssertionError("Chat did not finish the generated action")


@settings(max_examples=15, deadline=None)
@given(
    actions=st.lists(
        st.sampled_from(["task", "help", "session", "new", "unknown"]),
        min_size=1,
        max_size=6,
    ),
    task=st.text(alphabet="abcdefghijklmnopqrstuvwxyz", min_size=1, max_size=20),
)
def test_generated_chat_commands_preserve_session_invariants(actions, task):
    # Textual scheduling varies; each generated example owns a fresh event loop.
    async def exercise():
        agent = FakeAgent()
        app = AgentChat(agent)
        expected_calls = []
        active = False
        async with app.run_test(size=(100, 24)) as pilot:
            for action in actions:
                previous_calls = len(agent.calls)
                if action == "task":
                    await submit(app, pilot, task)
                    expected_calls.append((task, active))
                    active = True
                else:
                    await submit(
                        app,
                        pilot,
                        {
                            "help": "/help",
                            "session": "/session",
                            "new": "/new",
                            "unknown": "/unknown-command",
                        }[action],
                    )
                    assert len(agent.calls) == previous_calls
                    if action == "new":
                        active = False
                assert agent.calls == expected_calls
                assert app.has_turn == active
                assert not app.failed

    asyncio.run(exercise())


class FakeModel:
    config = SimpleNamespace(protocol="native", model_name="fake")

    def __init__(self):
        self.calls = 0

    def reset(self):
        pass

    def format_message(self, **kwargs):
        return kwargs

    def get_template_vars(self):
        return {}

    def serialize(self):
        return {}

    def query(self, messages):
        self.calls += 1
        return {"role": "assistant", "content": "done", "extra": {"native_final": True}}

    def export_conversation(self):
        return [{"saved": True}]


@settings(max_examples=8, deadline=None)
@given(
    task=st.text(
        alphabet="abcdefghijklmnopqrstuvwxyz ", min_size=1, max_size=20
    ).filter(str.strip)
)
def test_new_session_preflight_failure_cannot_persist_prior_record(task):
    # SQLite and terminal scheduling vary. Each example owns its own storage.
    with tempfile.TemporaryDirectory(prefix="scam-chat-property-") as directory:
        root = Path(directory)
        prompt = root / "system.txt"
        prompt.write_text("Original prompt")
        model = FakeModel()
        agent = InteractiveAgent(
            model,
            LocalEnvironment(cwd=directory),
            system_template_path=str(prompt),
            instance_template="{{ task }}",
            project_instructions_enabled=False,
        )
        storage = Storage(root / "private" / "records.sqlite")

        async def exercise():
            app = AgentChat(agent, storage=storage)
            async with app.run_test(size=(100, 24)) as pilot:
                await submit(app, pilot, task)
                original_id = app.session_id
                original = storage.get_session(original_id)
                assert original["status"] == "Submitted"
                await submit(app, pilot, "/new")
                prompt.unlink()
                await submit(app, pilot, "follow up")
                failed = storage.get_session(app.session_id)
                assert app.session_id != original_id
                assert failed["status"] == "Error"
                assert failed["record"]["messages"] == []
                assert failed["record"]["prompt_provenance"] is None
                assert model.calls == 1
                assert storage.get_session(original_id) == original

        try:
            asyncio.run(exercise())
        finally:
            storage.engine.dispose()
