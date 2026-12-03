"""Queued follow-up requests in the chat interface."""

import asyncio
import threading

from scam.agent.chat_view import AgentChat, PromptEditor
from scam.storage import Storage


class GatedAgent:
    """Turn runner that blocks until the test releases each turn."""

    def __init__(self):
        self.calls = []
        self.release = threading.Event()

    def run(self, task, **kwargs):
        self.calls.append((task, kwargs.get("continue_session")))
        assert self.release.wait(5), "turn was not released"
        self.release.clear()
        stop_event = getattr(self, "stop_event", None)
        if stop_event is not None and stop_event.is_set():
            return {"exit_status": "UserInterruption"}
        return {"exit_status": "Submitted", "submission": "done"}


async def wait_until(predicate, pilot, limit=200):
    for _ in range(limit):
        await pilot.pause(0.01)
        if predicate():
            return True
    return False


async def press(app, pilot, value):
    app.query_one("#prompt", PromptEditor).value = value
    await pilot.press("enter")
    await pilot.pause()


def test_queued_requests_run_in_order_after_the_current_turn():
    async def exercise():
        agent = GatedAgent()
        app = AgentChat(agent)
        async with app.run_test() as pilot:
            await press(app, pilot, "first")
            assert await wait_until(lambda: app.busy, pilot)
            # The agent is blocked inside the first turn; queue two more.
            await press(app, pilot, "second")
            await press(app, pilot, "third")
            assert app.pending == ["second", "third"]
            agent.release.set()
            assert await wait_until(lambda: len(agent.calls) == 2, pilot)
            assert app.busy
            agent.release.set()
            assert await wait_until(lambda: len(agent.calls) == 3, pilot)
            agent.release.set()
            assert await wait_until(lambda: not app.busy, pilot)
            assert agent.calls == [
                ("first", False),
                ("second", True),
                ("third", True),
            ]
            assert app.pending == []
            assert not app.failed

    asyncio.run(exercise())


def test_commands_are_rejected_while_a_turn_runs():
    async def exercise():
        agent = GatedAgent()
        app = AgentChat(agent)
        async with app.run_test() as pilot:
            await press(app, pilot, "first")
            assert await wait_until(lambda: app.busy, pilot)
            await press(app, pilot, "/new")
            await pilot.pause()
            assert app.busy
            agent.release.set()
            assert await wait_until(lambda: not app.busy, pilot)
            # /new did not run: the turn ended as a normal continuation.
            assert app.has_turn

    asyncio.run(exercise())


def test_queue_is_held_after_a_failed_turn_and_cleared_by_new():
    async def exercise():
        class FailingAgent(GatedAgent):
            def run(self, task, **kwargs):
                super().run(task, **kwargs)
                return {"exit_status": "Error"}

        agent = FailingAgent()
        app = AgentChat(agent)
        async with app.run_test() as pilot:
            await press(app, pilot, "first")
            assert await wait_until(lambda: app.busy, pilot)
            await press(app, pilot, "second")
            agent.release.set()
            assert await wait_until(lambda: not app.busy, pilot)
            assert agent.calls == [("first", False)]
            assert app.failed
            assert app.pending == ["second"]
            await press(app, pilot, "/new")
            await pilot.pause()
            assert app.pending == []
            assert not app.failed

    asyncio.run(exercise())


def test_stop_holds_queued_requests():
    async def exercise():
        agent = GatedAgent()
        app = AgentChat(agent)
        async with app.run_test() as pilot:
            await press(app, pilot, "first")
            assert await wait_until(lambda: app.busy, pilot)
            await press(app, pilot, "second")
            await pilot.press("ctrl+c")
            assert app.stop_event.is_set()
            agent.release.set()
            assert await wait_until(lambda: not app.busy, pilot)
            assert agent.calls == [("first", False)]
            assert app.pending == ["second"]
            assert app.failed

    asyncio.run(exercise())


def test_session_record_counts_inputs_from_queue(tmp_path):
    async def exercise():
        agent = GatedAgent()
        storage = Storage(tmp_path / "private" / "db.sqlite")
        app = AgentChat(agent, storage=storage)
        async with app.run_test() as pilot:
            await press(app, pilot, "first")
            assert await wait_until(lambda: app.busy, pilot)
            await press(app, pilot, "second")
            agent.release.set()
            assert await wait_until(lambda: len(agent.calls) == 2, pilot)
            agent.release.set()
            assert await wait_until(lambda: not app.busy, pilot)
        record = storage.get_session(app.session_id)["record"]
        assert record["inputs_from_queue"] == 1

    asyncio.run(exercise())
