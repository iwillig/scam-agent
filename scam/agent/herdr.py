"""Best-effort Herdr lifecycle reports for the interactive chat."""

import os
import subprocess
import threading


class HerdrReporter:
    """Serialize reports in a daemon worker without blocking the chat UI."""

    def __init__(self, binary, pane):
        self.binary = binary
        self.pane = pane
        self.condition = threading.Condition()
        self.pending = None
        self.closed = False
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    @classmethod
    def from_environment(cls):
        if os.environ.get("HERDR_ENV") != "1":
            return None
        binary = os.environ.get("HERDR_BIN_PATH")
        pane = os.environ.get("HERDR_PANE_ID")
        if not binary or not pane or not os.environ.get("HERDR_SOCKET_PATH"):
            return None
        return cls(binary, pane)

    def report(self, state):
        with self.condition:
            if not self.closed:
                self.pending = state
                self.condition.notify()

    def close(self):
        with self.condition:
            self.closed = True
            self.pending = None
            self.condition.notify()
        # Give release a bounded chance to finish before the process exits.
        self.thread.join(timeout=0.6)

    def _run(self):
        while True:
            with self.condition:
                while self.pending is None and not self.closed:
                    self.condition.wait()
                if self.closed:
                    command = "release-agent"
                    state = None
                else:
                    command = "report-agent"
                    state = self.pending
                    self.pending = None
            args = [
                self.binary,
                "pane",
                command,
                self.pane,
                "--source",
                "scam-agent",
                "--agent",
                "scam-agent",
            ]
            if state is not None:
                args.extend(["--state", state])
            try:
                subprocess.run(
                    args,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=0.2,
                    check=False,
                )
            except OSError, subprocess.SubprocessError:
                pass
            if command == "release-agent":
                return
