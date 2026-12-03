"""Chat rendering driven by structured agent events."""

import asyncio
import threading

from textual.widgets import RichLog, Static

from scam.agent.chat_view import AgentChat, PromptEditor


class EventAgent:
    """Turn runner that emits events and blocks until the test releases it."""

    def __init__(self):
        self.calls = []
        self.release = threading.Event()

    def run(self, task, **kwargs):
        self.calls.append(task)
        sink = getattr(self, "event_sink", None)
        if sink is not None:
            sink(
                {
                    "type": "model_stream",
                    "source": "reasoning",
                    "text": "Reading the tests",
                }
            )
            sink(
                {
                    "type": "usage",
                    "text": "[tokens] call: input 1, output 2 | total: input 1, output 2",
                }
            )
        assert self.release.wait(5), "turn was not released"
        self.release.clear()
        if sink is not None:
            sink(
                {
                    "type": "run_summary",
                    "tool_calls": 2,
                    "text": "[tools] calls: 2",
                    "usage_text": "[tokens] run total: input 3, output 4",
                }
            )
        return {"exit_status": "Submitted", "submission": "done"}


async def wait_until(predicate, pilot, limit=200):
    for _ in range(limit):
        await pilot.pause(0.01)
        if predicate():
            return True
    return False


def test_stream_event_updates_the_status_line():
    async def exercise():
        agent = EventAgent()
        app = AgentChat(agent)
        async with app.run_test() as pilot:
            app.query_one("#prompt", PromptEditor).value = "task"
            await pilot.press("enter")
            assert await wait_until(lambda: app.busy, pilot)
            assert await wait_until(
                lambda: (
                    "Reading the tests" in str(app.query_one("#status", Static).content)
                ),
                pilot,
            )
            assert "Ctrl+C to stop" in str(app.query_one("#status", Static).content)
            agent.release.set()
            assert await wait_until(lambda: not app.busy, pilot)

    asyncio.run(exercise())


def test_budget_event_updates_the_status_line():
    class BudgetAgent:
        def __init__(self):
            self.release = threading.Event()

        def run(self, task, **kwargs):
            sink = getattr(self, "event_sink", None)
            if sink is not None:
                sink(
                    {
                        "type": "budget",
                        "steps_left": 2,
                        "seconds_left": 45,
                        "cost_left": 2.5,
                    }
                )
            assert self.release.wait(5), "turn was not released"
            self.release.clear()
            return {"exit_status": "Submitted", "submission": "done"}

    async def exercise():
        app = AgentChat(BudgetAgent())
        async with app.run_test() as pilot:
            app.query_one("#prompt", PromptEditor).value = "task"
            await pilot.press("enter")
            assert await wait_until(lambda: app.busy, pilot)
            status = str(app.query_one("#status", Static).content)
            assert "2 steps left" in status
            assert "45s left" in status
            assert "$2.50 left" in status
            app.agent.release.set()
            assert await wait_until(lambda: not app.busy, pilot)

    asyncio.run(exercise())


def test_usage_and_run_summary_reach_the_transcript():
    async def exercise():
        agent = EventAgent()
        app = AgentChat(agent)
        async with app.run_test() as pilot:
            app.query_one("#prompt", PromptEditor).value = "task"
            await pilot.press("enter")
            assert await wait_until(lambda: app.busy, pilot)
            agent.release.set()
            assert await wait_until(lambda: not app.busy, pilot)
            log = app.query_one("#conversation", RichLog)
            transcript = "\n".join(strip.text for strip in log.lines)
            assert "[tokens] call: input 1, output 2" in transcript
            assert "[tools] calls: 2" in transcript
            assert "[tokens] run total: input 3, output 4" in transcript

    asyncio.run(exercise())
