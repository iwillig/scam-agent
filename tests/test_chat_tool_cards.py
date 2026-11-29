import asyncio
import json

from textual.widgets import RichLog

from scam.agent.chat_view import AgentChat, ToolResult, _tool_status
from scam.agent.environments import LocalEnvironment
from scam.agent.interactive import InteractiveAgent


def test_tool_status_distinguishes_mcp_errors():
    assert _tool_status({"tool": "read"}, {"returncode": 0})[0] == "OK"
    assert _tool_status({"tool": "read"}, {"returncode": 1})[0] == "FAILED"
    assert (
        _tool_status(
            {"tool": "mcp__s__t"},
            {"returncode": 0, "output": json.dumps({"isError": True})},
        )[0]
        == "FAILED"
    )
    assert (
        _tool_status({"tool": "mcp__s__t"}, {"returncode": 0, "output": "broken"})[0]
        == "UNKNOWN"
    )


def test_tool_result_hook_for_success_and_error(tmp_path):
    class Model:
        def get_template_vars(self):
            return {}

        def format_observation_messages(self, message, outputs, variables):
            return []

    agent = InteractiveAgent(Model(), LocalEnvironment(cwd=str(tmp_path)))
    results = []
    agent.tool_result_sink = lambda action, result: results.append((action, result))
    agent.execute_actions(
        {
            "extra": {
                "actions": [
                    {"command": "printf hello"},
                    {"command": "exit 3"},
                ]
            }
        }
    )
    assert [r[1]["returncode"] for r in results] == [0, 3]
    assert results[0][1]["output"] == "hello"


def test_cards_render_full_width_with_labels_and_backgrounds():
    async def exercise():
        app = AgentChat(object())
        async with app.run_test(size=(80, 24)) as pilot:
            app.post_message(
                ToolResult(
                    {"tool": "read", "arguments": {"path": "a.py"}},
                    {"returncode": 0, "output": "file contents"},
                )
            )
            app.post_message(
                ToolResult(
                    {"tool": "bash", "arguments": {"command": "bad"}},
                    {"returncode": 2, "output": "failure details"},
                )
            )
            await pilot.pause()
            lines = app.query_one(RichLog).lines
            text = "\n".join(line.text for line in lines)
            assert "OK  read" in text and "FAILED  bash" in text
            assert "file contents" in text and "failure details" in text
            colors = {
                segment.style.bgcolor.get_truecolor().hex
                for line in lines
                for segment in line
                if segment.style
                and segment.style.bgcolor
                and segment.style.bgcolor.type.name != "DEFAULT"
            }
            assert "#153b61" in colors and "#5b300b" in colors
            colored_lines = [
                line
                for line in lines
                if any(
                    seg.style and seg.style.bgcolor and seg.style.bgcolor.triplet
                    for seg in line
                )
            ]
            assert (
                max(line.cell_length for line in colored_lines)
                >= app.query_one(RichLog).content_size.width - 2
            )

    asyncio.run(exercise())
