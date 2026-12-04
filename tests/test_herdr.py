import asyncio
import subprocess
import threading

from scam.agent.chat_view import AgentChat, PromptEditor
from scam.agent.herdr import HerdrReporter


def test_requires_complete_herdr_environment(monkeypatch):
    for key in ("HERDR_ENV", "HERDR_BIN_PATH", "HERDR_PANE_ID", "HERDR_SOCKET_PATH"):
        monkeypatch.delenv(key, raising=False)
    assert HerdrReporter.from_environment() is None
    monkeypatch.setenv("HERDR_ENV", "1")
    monkeypatch.setenv("HERDR_BIN_PATH", "herdr")
    monkeypatch.setenv("HERDR_PANE_ID", "w1:p1")
    assert HerdrReporter.from_environment() is None


def test_reports_are_serialized_and_close_releases(monkeypatch):
    started = threading.Event()
    proceed = threading.Event()
    calls = []

    def run(args, **kwargs):
        calls.append(args)
        if len(calls) == 1:
            started.set()
            assert proceed.wait(1)
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr(subprocess, "run", run)
    reporter = HerdrReporter("herdr", "w1:p1")
    reporter.report("idle")
    assert started.wait(1)
    reporter.report("working")
    reporter.report("idle")
    proceed.set()
    # Wait for the coalesced state before closing.
    for _ in range(100):
        if len(calls) == 2:
            break
        threading.Event().wait(0.01)
    reporter.close()
    assert [call[2] for call in calls] == [
        "report-agent",
        "report-agent",
        "release-agent",
    ]
    assert calls[0][-1] == "idle"
    assert calls[1][-1] == "idle"


def test_report_failures_do_not_escape(monkeypatch):
    def run(*args, **kwargs):
        raise OSError("missing")

    monkeypatch.setattr(subprocess, "run", run)
    reporter = HerdrReporter("missing", "w1:p1")
    reporter.report("working")
    reporter.close()
    assert not reporter.thread.is_alive()


def test_chat_reports_lifecycle(monkeypatch):
    events = []

    class Reporter:
        def report(self, state):
            events.append(state)

        def close(self):
            events.append("release")

    class Agent:
        def run(self, task, **kwargs):
            return {"exit_status": "Submitted", "submission": "done"}

    monkeypatch.setattr(HerdrReporter, "from_environment", lambda: Reporter())

    async def exercise():
        app = AgentChat(Agent())
        async with app.run_test() as pilot:
            app.query_one("#prompt", PromptEditor).value = "hello"
            await pilot.press("enter")
            for _ in range(100):
                await pilot.pause(0.01)
                if events[-1] == "idle" and "working" in events:
                    break
            assert events == ["idle", "working", "idle"]
        assert events[-1] == "release"

    asyncio.run(exercise())
