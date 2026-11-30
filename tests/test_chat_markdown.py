import asyncio
from collections.abc import Callable

from textual.widgets import RichLog

from scam.agent.chat_view import AgentChat, PromptEditor


class Agent:
    progress_sink: Callable[[str], None]

    def run(self, task, **kwargs):
        self.progress_sink("[tool] literal **tool output**")
        return {
            "exit_status": "Submitted",
            "submission": "# Heading\n\n**bold text**\n\n```python\nprint('hello')\n```\n\n- list item",
        }


def test_chat_renders_markdown_without_changing_tool_or_user_text():
    async def exercise():
        app = AgentChat(Agent())
        async with app.run_test(size=(80, 24)) as pilot:
            app.query_one("#prompt", PromptEditor).value = "literal **user text**"
            await pilot.press("enter")
            for _ in range(100):
                await pilot.pause(0.01)
                if not app.busy:
                    break
            assert not app.busy
            lines = app.query_one(RichLog).lines
            rendered = "\n".join(line.text for line in lines)
            assert "Heading" in rendered and "# Heading" not in rendered
            assert "bold text" in rendered and "**bold text**" not in rendered
            assert "print('hello')" in rendered and "```" not in rendered
            assert "list item" in rendered
            assert "literal **user text**" in rendered
            assert "literal **tool output**" in rendered

    asyncio.run(exercise())
