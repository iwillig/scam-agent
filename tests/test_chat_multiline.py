import asyncio

from scam.agent.chat_view import AgentChat, PromptEditor


class Agent:
    def __init__(self):
        self.calls = []

    def run(self, task, **kwargs):
        self.calls.append(task)
        return {"exit_status": "Submitted", "submission": "ok"}


def test_multiline_editor_sends_complete_text():
    async def exercise():
        agent = Agent()
        app = AgentChat(agent)
        async with app.run_test() as pilot:
            await pilot.press("a", "ctrl+j", "b")
            assert app.query_one("#prompt", PromptEditor).value == "a\nb"
            await pilot.press("enter")
            for _ in range(100):
                await pilot.pause(0.01)
                if not app.busy:
                    break
            assert agent.calls == ["a\nb"]

    asyncio.run(exercise())
