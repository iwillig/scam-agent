import asyncio
import threading

from scam.agent.chat_view import AgentChat, PromptEditor
from scam.agent.environments import LocalEnvironment
from scam.agent.interactive import InteractiveAgent


class BlockingModel:
    def __init__(self):
        self.started = threading.Event()
        self.release = threading.Event()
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
        self.started.set()
        assert self.release.wait(5)
        if self.calls == 1:
            return {
                "role": "assistant",
                "content": "",
                "extra": {"actions": [{"command": "touch should-not-exist"}]},
            }
        return {
            "role": "assistant",
            "content": "",
            "extra": {
                "actions": [{"command": "echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT"}]
            },
        }


def test_stop_waits_for_model_and_prevents_next_tool(tmp_path):
    model = BlockingModel()
    agent = InteractiveAgent(model, LocalEnvironment(cwd=str(tmp_path)))
    agent.stop_event = threading.Event()
    outcome = []
    thread = threading.Thread(target=lambda: outcome.append(agent.run("test")))
    thread.start()
    assert model.started.wait(3)
    agent.stop_event.set()
    assert thread.is_alive()
    model.release.set()
    thread.join(5)
    assert not thread.is_alive()
    assert outcome[0]["exit_status"] == "UserInterruption"
    assert model.calls == 1
    assert not (tmp_path / "should-not-exist").exists()


def test_stop_between_serial_tools(tmp_path):
    model = BlockingModel()
    agent = InteractiveAgent(model, LocalEnvironment(cwd=str(tmp_path)))
    agent.stop_event = threading.Event()
    executed = []

    def execute(action):
        executed.append(action["command"])
        assert agent.stop_event is not None
        agent.stop_event.set()
        return {"output": "", "returncode": 0, "exception_info": ""}

    agent.env.execute = execute
    import pytest

    from scam.agent.exceptions import UserInterruption

    with pytest.raises(UserInterruption):
        agent.execute_actions(
            {"extra": {"actions": [{"command": "first"}, {"command": "second"}]}}
        )
    assert executed == ["first"]


def test_stop_allows_a_clean_follow_up(tmp_path):
    async def exercise():
        model = BlockingModel()
        agent = InteractiveAgent(model, LocalEnvironment(cwd=str(tmp_path)))
        app = AgentChat(agent)
        async with app.run_test() as pilot:
            app.query_one("#prompt", PromptEditor).value = "task"
            await pilot.press("enter")
            for _ in range(100):
                await pilot.pause(0.01)
                if model.started.is_set():
                    break
            assert model.started.is_set()
            await pilot.press("ctrl+c")
            assert app.stop_event.is_set()
            assert app.busy
            model.release.set()
            for _ in range(100):
                await pilot.pause(0.01)
                if not app.busy:
                    break
            assert not app.busy
            # The stop ended the turn at a safe boundary, so the session is
            # continuable instead of forcing /new.
            assert not app.failed
            assert app.has_turn
            assert not (tmp_path / "should-not-exist").exists()
            app.query_one("#prompt", PromptEditor).value = "continue please"
            await pilot.press("enter")
            for _ in range(100):
                await pilot.pause(0.01)
                if not app.busy:
                    break
            assert not app.busy
            assert model.calls == 2
            assert app.has_turn
            app.query_one("#prompt", PromptEditor).value = "/new"
            await pilot.press("enter")
            await pilot.pause()
            assert not app.has_turn
            assert not app.failed

    asyncio.run(exercise())
