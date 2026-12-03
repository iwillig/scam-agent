"""Queued and steered follow-up requests in the chat interface."""

import asyncio
import threading

from textual.widgets import RichLog

from scam.agent.chat_view import AgentChat, PromptEditor
from scam.storage import Storage


class GatedAgent:
    """Turn runner whose steering boundaries the test controls.

    Each run waits on ``release`` at every boundary. While
    ``continue_boundaries`` is true the boundary delivers pending input and
    waits again; when it is false the turn ends at the next release. Pending
    input still held when the turn ends stays undelivered, like a submission
    made during the final step.
    """

    def __init__(self):
        self.calls = []
        self.delivered = []
        self.pending_inputs = []
        self.boundaries_crossed = 0
        self.continue_boundaries = True
        self.release = threading.Event()

    def submit_input(self, text):
        self.pending_inputs.append(text)

    def clear_pending_input(self):
        self.pending_inputs.clear()

    def _deliver(self):
        while self.pending_inputs:
            text = self.pending_inputs.pop(0)
            self.delivered.append(text)
            sink = getattr(self, "event_sink", None)
            if sink is not None:
                sink({"type": "input_delivered", "text": text})

    def run(self, task, **kwargs):
        self.calls.append((task, kwargs.get("continue_session")))
        self.pending_inputs.clear()
        while True:
            assert self.release.wait(5), "turn was not released"
            self.release.clear()
            if not self.continue_boundaries:
                break
            self._deliver()
            self.boundaries_crossed += 1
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


def transcript(app):
    log = app.query_one("#conversation", RichLog)
    return "\n".join(strip.text for strip in log.lines)


def test_mid_turn_request_is_steered_into_the_running_turn():
    async def exercise():
        agent = GatedAgent()
        app = AgentChat(agent)
        async with app.run_test() as pilot:
            await press(app, pilot, "first")
            assert await wait_until(lambda: app.busy, pilot)
            await press(app, pilot, "second")
            assert app.pending == ["second"]
            assert agent.pending_inputs == ["second"]
            agent.release.set()
            assert await wait_until(lambda: not app.pending, pilot)
            assert agent.delivered == ["second"]
            assert "Delivered to the running turn: second" in transcript(app)
            agent.continue_boundaries = False
            agent.release.set()
            assert await wait_until(lambda: not app.busy, pilot)
            # The steered request ran inside the first turn; no follow-up.
            assert agent.calls == [("first", False)]
            assert not app.failed
            assert app.has_turn

    asyncio.run(exercise())


def test_multiple_steered_requests_arrive_in_order():
    async def exercise():
        agent = GatedAgent()
        app = AgentChat(agent)
        async with app.run_test() as pilot:
            await press(app, pilot, "first")
            assert await wait_until(lambda: app.busy, pilot)
            await press(app, pilot, "second")
            await press(app, pilot, "third")
            agent.release.set()
            assert await wait_until(lambda: not app.pending, pilot)
            assert agent.delivered == ["second", "third"]
            agent.continue_boundaries = False
            agent.release.set()
            assert await wait_until(lambda: not app.busy, pilot)
            assert agent.calls == [("first", False)]

    asyncio.run(exercise())


def test_late_request_runs_as_a_follow_up_turn(monkeypatch):
    states = []

    class Reporter:
        def report(self, state):
            states.append(state)

        def close(self):
            states.append("release")

    monkeypatch.setattr(
        "scam.agent.chat_view.HerdrReporter.from_environment", lambda: Reporter()
    )

    async def exercise():
        agent = GatedAgent()
        app = AgentChat(agent)
        async with app.run_test() as pilot:
            await press(app, pilot, "first")
            assert await wait_until(lambda: app.busy, pilot)
            agent.release.set()
            assert await wait_until(lambda: agent.boundaries_crossed == 1, pilot)
            # Submitted during the final stretch: delivery comes too late.
            agent.continue_boundaries = False
            await press(app, pilot, "second")
            agent.release.set()
            assert await wait_until(lambda: len(agent.calls) == 2, pilot)
            assert agent.calls == [("first", False), ("second", True)]
            assert states == ["idle", "working", "working"]
            agent.release.set()
            assert await wait_until(lambda: not app.busy, pilot)
            assert not app.failed
            assert states == ["idle", "working", "working", "idle"]
        assert states[-1] == "release"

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
            agent.continue_boundaries = False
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
                raise RuntimeError("storage exploded")

        agent = FailingAgent()
        app = AgentChat(agent)
        async with app.run_test() as pilot:
            await press(app, pilot, "first")
            assert await wait_until(lambda: app.busy, pilot)
            await press(app, pilot, "second")
            agent.continue_boundaries = False
            agent.release.set()
            assert await wait_until(lambda: not app.busy, pilot)
            assert agent.calls == [("first", False)]
            assert app.failed
            assert not app.has_turn
            assert app.pending == ["second"]
            await press(app, pilot, "/new")
            await pilot.pause()
            assert app.pending == []
            assert agent.pending_inputs == []
            assert not app.failed

    asyncio.run(exercise())


def test_limit_ended_turn_allows_follow_up_and_holds_queue():
    async def exercise():
        class LimitAgent(GatedAgent):
            def run(self, task, **kwargs):
                super().run(task, **kwargs)
                return {"exit_status": "LimitsExceeded"}

        agent = LimitAgent()
        app = AgentChat(agent)
        async with app.run_test() as pilot:
            await press(app, pilot, "first")
            assert await wait_until(lambda: app.busy, pilot)
            await press(app, pilot, "second")
            agent.continue_boundaries = False
            agent.release.set()
            assert await wait_until(lambda: not app.busy, pilot)
            # A limit stop is a clean boundary: follow-ups continue the
            # conversation, but the queue stays held.
            assert app.has_turn
            assert not app.failed
            assert app.pending == ["second"]
            assert "Turn ended: LimitsExceeded" in transcript(app)
            await press(app, pilot, "third")
            assert await wait_until(lambda: len(agent.calls) == 2, pilot)
            agent.continue_boundaries = False
            agent.release.set()
            assert await wait_until(lambda: not app.busy, pilot)
            assert agent.calls == [("first", False), ("third", True)]
            assert app.pending == ["second"]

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
            agent.continue_boundaries = False
            agent.release.set()
            assert await wait_until(lambda: not app.busy, pilot)
            assert agent.calls == [("first", False)]
            assert app.pending == ["second"]
            assert not app.failed
            assert app.has_turn

    asyncio.run(exercise())


def test_session_record_counts_inputs_from_queue(tmp_path):
    async def exercise():
        agent = GatedAgent()
        storage = Storage(tmp_path / "private" / "db.sqlite")
        app = AgentChat(agent, storage=storage)
        async with app.run_test() as pilot:
            await press(app, pilot, "first")
            assert await wait_until(lambda: app.busy, pilot)
            agent.release.set()
            assert await wait_until(lambda: agent.boundaries_crossed == 1, pilot)
            agent.continue_boundaries = False
            await press(app, pilot, "second")
            agent.release.set()
            assert await wait_until(lambda: len(agent.calls) == 2, pilot)
            agent.release.set()
            assert await wait_until(lambda: not app.busy, pilot)
        record = storage.get_session(app.session_id)["record"]
        assert record["inputs_from_queue"] == 1

    asyncio.run(exercise())
