"""Render a reproducible chat screenshot without providers or session data."""

import asyncio
import os
import subprocess
import tempfile
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace

from scam.agent.chat_view import AgentChat, PromptEditor


class DemoAgent:
    tool_result_sink: Callable

    def __init__(self):
        self.env = SimpleNamespace(config=SimpleNamespace(cwd="/workspace/example"))
        self.model = SimpleNamespace(config=SimpleNamespace(model_name="demo-model"))
        self.config = SimpleNamespace(system_prompt_name="project-assistant")

    def run(self, task, **kwargs):
        self.tool_result_sink(
            {"tool": "bash", "arguments": {"command": "pytest -q"}},
            {"returncode": 0, "output": "12 passed in 0.42s"},
        )
        return {
            "exit_status": "Submitted",
            "submission": (
                "## Test results\n\n"
                "The offline test suite passed.\n\n"
                "- 12 tests passed.\n"
                "- No changes were made to the project.\n\n"
                "Would you like me to inspect the test coverage next?"
            ),
        }


async def main():
    os.environ.pop("HERDR_ENV", None)
    app = AgentChat(DemoAgent())
    async with app.run_test(size=(100, 28)) as pilot:
        app.query_one(
            "#prompt", PromptEditor
        ).value = "Run the tests and summarize the result."
        await pilot.press("enter")
        for _ in range(200):
            await pilot.pause(0.01)
            if app.has_turn and not app.busy:
                break
        else:
            raise RuntimeError("Demo turn did not finish")
        await pilot.pause()
        with tempfile.TemporaryDirectory() as directory:
            svg = Path(app.save_screenshot("chat.svg", path=directory))
            output = Path("docs/_static/chat.png")
            output.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run(["rsvg-convert", "-o", str(output), str(svg)], check=True)


if __name__ == "__main__":
    asyncio.run(main())
