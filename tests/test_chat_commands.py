import asyncio
from types import SimpleNamespace

from textual.widgets import RichLog

from scam.agent.chat_view import AgentChat, PromptEditor


class Agent:
    config: SimpleNamespace
    n_calls = 0

    def __init__(self):
        self.calls = []

    def run(self, task, **kwargs):
        self.calls.append((task, kwargs["continue_session"]))
        self.n_calls += 1
        return {"exit_status": "Submitted", "submission": "done"}


def test_commands_are_local_and_reset_context():
    async def exercise():
        agent = Agent()
        app = AgentChat(agent)
        async with app.run_test(size=(80, 24)) as pilot:

            async def submit(value):
                app.query_one("#prompt", PromptEditor).value = value
                await pilot.press("enter")
                for _ in range(100):
                    await pilot.pause(0.01)
                    if not app.busy:
                        break
                assert not app.busy

            await submit("/session")
            await submit("/help")
            await submit("/does-not-exist")
            await submit("first task")
            await submit("/session")
            await submit("/new")
            await submit("/session")
            await submit("second task")
            log = "\n".join(line.text for line in app.query_one(RichLog).lines)
            assert "Commands: /help" in log
            assert "Unknown command: /does-not-exist" in log
            assert "model calls: 1" in log
            assert "no model calls" in log
            assert agent.calls == [("first task", False), ("second task", False)]
            assert not app.query("Header")
            assert not app.query("Footer")
            assert "in-memory" in str(app.query_one("#status").render())
            assert (
                app.query_one("#status").region.bottom
                <= app.query_one("#prompt").region.y
            )
            assert not app.query("#footer")

    asyncio.run(exercise())


def test_prompt_label_and_resumed_session_reset():
    async def exercise():
        agent = Agent()
        agent.config = SimpleNamespace(system_prompt_name="file: project-assistant.md")
        app = AgentChat(agent, resumed_session="saved")
        async with app.run_test(size=(120, 24)) as pilot:
            assert "prompt: saved session (unknown)" in str(
                app.query_one("#status").render()
            )
            app.query_one("#prompt", PromptEditor).value = "/new"
            await pilot.press("enter")
            await pilot.pause()
            assert "prompt: file: project-assistant.md" in str(
                app.query_one("#status").render()
            )
        assert "prompt: file: project-assistant.md" in AgentChat(agent)._footer_text()
        assert "prompt: default" in AgentChat(Agent())._footer_text()

    asyncio.run(exercise())


def test_status_wraps_above_input_at_narrow_width():
    async def exercise():
        agent = Agent()
        agent.config = SimpleNamespace(system_prompt_name="project-assistant")
        app = AgentChat(agent)
        async with app.run_test(size=(40, 24)) as pilot:
            await pilot.pause()
            status = app.query_one("#status")
            prompt = app.query_one("#prompt")
            conversation = app.query_one("#conversation")
            assert conversation.region.bottom <= status.region.y
            assert status.region.bottom <= prompt.region.y
            assert status.region.height > 1
            assert prompt.region.height == 5
            assert "project-assistant" in str(status.render())
            assert "in-memory" in str(status.render())

    asyncio.run(exercise())


def test_exit_and_quit_commands():
    async def exercise(command):
        app = AgentChat(Agent())
        async with app.run_test() as pilot:
            app.query_one("#prompt", PromptEditor).value = command
            await pilot.press("enter")
            await pilot.pause()
            assert not app.is_running

    for command in ("/exit", "/quit"):
        asyncio.run(exercise(command))
