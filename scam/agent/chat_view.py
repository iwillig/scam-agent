"""Full-screen conversation with optional SQLite persistence."""

import json
import os
import threading

from rich import box
from rich.markdown import Markdown
from rich.panel import Panel
from rich.text import Text
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.message import Message
from textual.widgets import RichLog, Static, TextArea

from scam.agent.herdr import HerdrReporter
from scam.agent.interactive import budget_text


class PromptSubmitted(Message):
    def __init__(self, editor):
        super().__init__()
        self.input = editor
        self.value = editor.text


class PromptEditor(TextArea):
    """Enter sends; Ctrl+J inserts a newline in terminals without Shift+Enter."""

    BINDINGS = [
        Binding("enter", "submit", "Send", priority=True),
        Binding("ctrl+j", "newline", "New line", priority=True),
        Binding("shift+enter", "newline", "New line", priority=True),
    ]

    @property
    def value(self):
        return self.text

    @value.setter
    def value(self, value):
        self.load_text(value)

    def action_submit(self):
        self.post_message(PromptSubmitted(self))

    def action_newline(self):
        self.insert("\n")


class TurnProgress(Message):
    def __init__(self, text):
        super().__init__()
        self.text = text


class AgentEvent(Message):
    """A structured event emitted by the agent core during a turn."""

    def __init__(self, event):
        super().__init__()
        self.event = event


class ToolResult(Message):
    def __init__(self, action, result):
        super().__init__()
        self.action = action
        self.result = result


def _display_text(value, limit=6000):
    text = str(value)
    text = "".join(c for c in text if c in "\n\t" or (ord(c) >= 32 and ord(c) != 127))
    if len(text) > limit:
        text = text[:limit] + "\n[display truncated]"
    return text


def _tool_status(action, result):
    if result.get("returncode") != 0 or result.get("exception_info"):
        return "FAILED", "#5b300b"
    if str(action.get("tool", "")).startswith("mcp__"):
        try:
            payload = json.loads(result.get("output", ""))
            if isinstance(payload, dict) and payload.get("isError") is True:
                return "FAILED", "#5b300b"
        except TypeError, ValueError:
            return "UNKNOWN", "#343434"
    return "OK", "#153b61"


class TurnFinished(Message):
    def __init__(self, result=None, error=None):
        super().__init__()
        self.result = result
        self.error = error


class AgentChat(App):
    """Maintain a multi-turn conversation, optionally stored in SQLite."""

    TITLE = "SCAM"
    CSS = """
    Screen { background: $surface; }
    #conversation { height: 1fr; padding: 0; background: $surface; }
    #status { height: auto; max-height: 4; padding: 0 1; color: $text-muted; }
    #prompt {
        height: 5;
        border: none;
        border-top: solid $accent;
        border-bottom: solid $accent;
        background: $surface;
        padding: 0 1;
    }
    #prompt:focus { border: none; border-top: solid $accent; border-bottom: solid $accent; }
    """
    BINDINGS = [
        Binding("ctrl+q", "quit_chat", "Quit", priority=True),
        Binding("ctrl+c", "stop_or_quit", "Stop / quit", priority=True),
    ]

    def __init__(
        self,
        agent,
        storage=None,
        resumed_session=None,
        session_revision=None,
        initial_task=None,
        initial_result=None,
        initial_error=None,
    ):
        super().__init__()
        self.agent = agent
        self.storage = storage
        self.session_id = resumed_session
        self.session_revision = session_revision
        self.session_owner = None
        self.saved_prompt_unknown = resumed_session is not None and initial_task is None
        self.busy = False
        self.pending: list[str] = []
        self.inputs_from_queue = 0
        self.has_turn = resumed_session is not None
        # A run that returned (any exit status) ended at a safe boundary and
        # its conversation can continue; only errors block further input.
        self.failed = initial_error is not None
        self.initial_task = initial_task
        self.initial_result = initial_result
        self.initial_error = initial_error
        self.stop_event = threading.Event()
        self.herdr = HerdrReporter.from_environment()

    def compose(self) -> ComposeResult:
        with Vertical():
            yield RichLog(id="conversation", wrap=True, markup=False, highlight=False)
            yield Static(
                self._status_text("/help · Ctrl+C to stop"), id="status", markup=False
            )
            yield PromptEditor(
                placeholder="Ask SCAM… (Ctrl+J for a new line)",
                id="prompt",
                show_line_numbers=False,
                highlight_cursor_line=False,
            )

    def _status_text(self, status):
        return f"{status} · {self._footer_text()}"

    def _set_status(self, status):
        self.query_one("#status", Static).update(self._status_text(status))

    def _footer_text(self):
        environment = getattr(getattr(self.agent, "env", None), "config", None)
        cwd = getattr(environment, "cwd", "") or os.getcwd()
        config = getattr(getattr(self.agent, "model", None), "config", None)
        model = getattr(config, "model_name", None) or "default model"
        mode = "saved" if self.storage is not None else "in-memory"
        agent_config = getattr(self.agent, "config", None)
        saved = getattr(self.agent, "prompt_provenance", None) or {}
        prompt = (
            saved.get("reference") or "saved session (unknown)"
            if self.saved_prompt_unknown
            else getattr(agent_config, "system_prompt_name", "default")
        )
        return f"{cwd} · {model} · prompt: {_display_text(prompt, 120)} · {mode}"

    def on_mount(self):
        if self.herdr:
            self.herdr.report("idle")
        mode = "saved locally" if self.storage is not None else "in-memory"
        self.query_one("#conversation", RichLog).write(
            f"SCAM · {mode} session\nTools run without approval and can access local files and environment variables."
        )
        if self.initial_task is not None:
            log = self.query_one("#conversation", RichLog)
            log.write(Text(f"> {self.initial_task}", style="bold"))
            if self.initial_error is not None:
                log.write(f"Error: {self.initial_error}. Use /new to start again.")
            elif self.initial_result is not None:
                status = self.initial_result.get("exit_status", "Unknown")
                if self.initial_result.get("submission"):
                    log.write("SCAM:")
                    log.write(Markdown(self.initial_result["submission"]))
                if status != "Submitted":
                    log.write(
                        f"Turn ended: {status}. You can send a follow-up, "
                        "or use /new to reset context."
                    )
                for warning in self.initial_result.get("mcp_warnings", []):
                    log.write(f"Warning: {warning}")
                if self.initial_result.get("cleanup_warning"):
                    log.write(f"Warning: {self.initial_result['cleanup_warning']}")
        elif self.session_id:
            log = self.query_one("#conversation", RichLog)
            log.write(f"Resumed session {self.session_id}")
            for message in getattr(self.agent, "messages", []):
                role = message.get("role")
                content = message.get("content", "")
                extra = message.get("extra", {})
                if role == "user" and not extra.get("native_tool_result"):
                    log.write(Text(f"> {content}", style="bold"))
                elif (
                    role == "exit"
                    and extra.get("exit_status") == "Submitted"
                    and content
                ):
                    log.write("SCAM:")
                    log.write(Markdown(content))
        for path, _ in getattr(self.agent, "project_instructions", []):
            self.query_one("#conversation", RichLog).write(
                f"Project instructions: {path}"
            )
        self.query_one("#prompt", PromptEditor).focus()

    def on_unmount(self):
        if self.herdr:
            self.herdr.close()

    def on_prompt_submitted(self, event: PromptSubmitted):
        task = event.value.strip()
        if not task:
            return
        event.input.value = ""
        log = self.query_one("#conversation", RichLog)
        if task.startswith("/"):
            if self.busy:
                log.write("Commands are disabled while a turn is running.")
                return
            self._handle_command(task)
            return
        if self.busy:
            self.pending.append(task)
            if submit := getattr(self.agent, "submit_input", None):
                submit(task)
            log.write(f"Queued: {task}")
            self._update_busy_status()
            return
        if self.failed:
            log.write("Start a new session with /new before sending another request.")
            return
        self._begin_turn(task)

    def _begin_turn(self, task, *, from_queue=False):
        """Claim the session, show the task, and start the turn worker."""
        log = self.query_one("#conversation", RichLog)
        if self.storage is not None:
            try:
                if self.session_id is None:
                    environment = getattr(
                        getattr(self.agent, "env", None), "config", None
                    )
                    model = getattr(getattr(self.agent, "model", None), "config", None)
                    self.session_id = self.storage.start_session(
                        getattr(environment, "cwd", "") or os.getcwd(),
                        getattr(model, "model_name", None) or "default",
                    )
                if self.session_revision is None:
                    self.session_revision = self.storage.get_session(self.session_id)[
                        "revision"
                    ]
                self.session_owner = self.storage.claim_session(
                    self.session_id,
                    self.session_revision,
                    "running",
                    {
                        "messages": getattr(self.agent, "messages", [])
                        if self.has_turn
                        else [],
                        "pending_task": task,
                    },
                )
            except Exception as exc:
                log.write(f"Cannot save session; turn not started: {exc}")
                return False
        log.write(Text(f"\n> {task}", style="bold"))
        if from_queue:
            self.inputs_from_queue += 1
        self.busy = True
        if self.herdr:
            self.herdr.report("working")
        self.stop_event.clear()
        self.agent.stop_event = self.stop_event
        self._update_busy_status()
        self.run_worker(lambda: self._run_turn(task), thread=True, exit_on_error=False)
        return True

    def _update_busy_status(self):
        queued = f" · {len(self.pending)} queued" if self.pending else ""
        self._set_status(f"Working{queued}… Ctrl+C stops after the current operation.")

    def _handle_command(self, command):
        log = self.query_one("#conversation", RichLog)
        if command in {"/exit", "/quit"}:
            self.action_quit_chat()
        elif command == "/help":
            log.write("Commands: /help  /new  /session  /sessions  /exit  /quit")
            log.write(
                "Type while SCAM works and requests queue in order. "
                "Ctrl+C stops after the current operation, or quits between turns. "
                "Tools run without approval."
            )
        elif command == "/new":
            if reset := getattr(self.agent, "reset_session_state", None):
                reset()
            if clear := getattr(self.agent, "clear_pending_input", None):
                clear()
            self.has_turn = False
            self.failed = False
            self.session_id = None
            self.session_revision = None
            self.session_owner = None
            self.saved_prompt_unknown = False
            if self.pending:
                self.pending.clear()
                log.write("Queued requests cleared.")
            self.inputs_from_queue = 0
            log.write("[New session; context resets on the next request]")
            self._set_status("New session · Tools run without approval")
        elif command == "/sessions":
            if self.storage is None:
                log.write("Session storage is not available.")
            else:
                for row in self.storage.list_sessions()[:20]:
                    log.write(f"{row['id']}  {row['status']}  {row['cwd']}")
                log.write(
                    "Resume a completed session with scam-agent chat --resume ID."
                )
        elif command == "/session":
            mode = (
                f"saved as {self.session_id}" if self.session_id else "in memory only"
            )
            if not self.has_turn and not self.failed:
                log.write(f"Session: new · {mode} · no model calls")
            else:
                calls = getattr(self.agent, "n_calls", None)
                count = str(calls) if calls is not None else "unknown"
                state = "stopped" if self.failed else "active"
                log.write(f"Session: {state} · {mode} · model calls: {count}")
        else:
            log.write(f"Unknown command: {command}. Use /help for available commands.")

    def _run_turn(self, task):
        self.agent.progress_sink = lambda text: self.post_message(TurnProgress(text))
        self.agent.event_sink = lambda event: self.post_message(AgentEvent(event))
        self.agent.tool_result_sink = lambda action, result: self.post_message(
            ToolResult(action, result)
        )
        if self.storage is not None:
            storage = self.storage
            self.agent.message_sink = lambda messages: storage.save_session(
                self.session_id,
                "running",
                {"messages": messages},
                owner=self.session_owner,
            )
        try:
            if (
                not self.has_turn
                and hasattr(self.agent, "project_instructions")
                and getattr(
                    getattr(self.agent, "config", None),
                    "project_instructions_enabled",
                    None,
                )
                is None
            ):
                from scam.instructions import load_project_instructions

                environment = getattr(getattr(self.agent, "env", None), "config", None)
                cwd = getattr(environment, "cwd", None) or os.getcwd()
                self.agent.project_instructions = load_project_instructions(cwd)
            result = self.agent.run(task, continue_session=self.has_turn)
            event = TurnFinished(result=result)
        except Exception as exc:
            event = TurnFinished(error=exc)
        finally:
            self.agent.progress_sink = None
            self.agent.event_sink = None
            self.agent.tool_result_sink = None
            self.agent.stop_event = None
            if self.storage is not None:
                self.agent.message_sink = None
        self.post_message(event)

    def on_turn_progress(self, event: TurnProgress):
        self.query_one("#conversation", RichLog).write(event.text)

    def on_agent_event(self, event: AgentEvent):
        data = event.event
        kind = data.get("type")
        if kind == "model_stream":
            if not self.stop_event.is_set():
                snippet = str(data.get("text", "")).strip().replace("\n", " ")
                self._set_status(f"{snippet[-160:]}  ·  Ctrl+C to stop")
        elif kind == "budget":
            if not self.stop_event.is_set():
                text = budget_text(data)
                if text:
                    self._set_status(f"Working · {text} · Ctrl+C to stop")
        elif kind == "usage":
            text = data.get("text")
            if text:
                self.query_one("#conversation", RichLog).write(text)
        elif kind == "input_delivered":
            if self.pending:
                self.pending.pop(0)
            text = data.get("text")
            if text:
                self.query_one("#conversation", RichLog).write(
                    f"Delivered to the running turn: {text}"
                )
            self._update_busy_status()
        elif kind == "run_summary":
            text = data.get("text")
            if text:
                self.query_one("#conversation", RichLog).write(text)
            usage_text = data.get("usage_text")
            if usage_text:
                self.query_one("#conversation", RichLog).write(usage_text)

    def on_tool_result(self, event: ToolResult):
        action, result = event.action, event.result
        status, background = _tool_status(action, result)
        name = _display_text(action.get("tool", "bash"), 100)
        args = (
            action.get("arguments", {})
            if "tool" in action
            else {"command": action.get("command", "")}
        )
        arguments = _display_text(
            json.dumps(args, ensure_ascii=False, indent=2, default=str), 2000
        )
        output = _display_text(result.get("output", ""))
        error = _display_text(result.get("exception_info", ""), 2000)
        body = Text(f"{status}  {name}\n", style="bold white")
        body.append(arguments, style="white")
        if output:
            body.append("\n\n" + output, style="white")
        if error:
            body.append("\n\n" + error, style="white")
        self.query_one("#conversation", RichLog).write(
            Panel(
                body,
                box=box.SIMPLE,
                padding=(0, 1),
                style=f"on {background}",
                expand=True,
            ),
            expand=True,
        )

    def on_turn_finished(self, event: TurnFinished):
        log = self.query_one("#conversation", RichLog)
        self.busy = False
        if self.storage is not None and self.session_id is not None:
            status = (
                (event.result or {}).get("exit_status", "Error")
                if event.error is None
                else "Error"
            )
            try:
                model = getattr(self.agent, "model", None)
                export = getattr(model, "export_conversation", None)
                self.session_revision = self.storage.save_session(
                    self.session_id,
                    status,
                    {
                        "messages": getattr(self.agent, "messages", []),
                        "model_calls": getattr(self.agent, "n_calls", 0),
                        "cost": getattr(self.agent, "cost", 0),
                        "conversation": export()
                        if export and status == "Submitted"
                        else None,
                        "prompt_provenance": getattr(
                            self.agent, "prompt_provenance", None
                        ),
                        "inputs_from_queue": self.inputs_from_queue,
                    },
                    owner=self.session_owner,
                )
                self.session_owner = None
            except Exception as exc:
                log.write(
                    f"Session save failed; the last turn may not be recoverable: {exc}"
                )
                event.error = exc
        if event.error is not None:
            self.failed = True
            self.has_turn = False
            log.write(f"Error: {event.error}")
        else:
            result = event.result or {}
            status = result.get("exit_status", "Unknown")
            if result.get("submission"):
                log.write("\nSCAM:")
                log.write(Markdown(result["submission"]))
            for warning in result.get("mcp_warnings", []):
                log.write(f"Warning: {warning}")
            if result.get("cleanup_warning"):
                log.write(f"Warning: {result['cleanup_warning']}")
            # Any returned run ended at a safe boundary; its conversation can
            # continue with new input. Only a Submitted turn releases the
            # queue: after a stop or limit, queued requests stay held.
            self.has_turn = True
            self.failed = False
            if status != "Submitted":
                log.write(
                    f"Turn ended: {status}. You can send a follow-up, "
                    "or use /new to reset context."
                )
        self._set_status("/help · Ctrl+C to stop")
        self.query_one("#prompt", PromptEditor).focus()
        self._maybe_run_queued(
            drain=event.error is None
            and (event.result or {}).get("exit_status") == "Submitted"
        )
        if not self.busy and self.herdr:
            self.herdr.report("idle")

    def _maybe_run_queued(self, *, drain):
        """Start the next queued request after a safely submitted turn."""
        if not self.pending:
            return
        if not drain or self.failed or self.stop_event.is_set():
            self.query_one("#conversation", RichLog).write(
                f"{len(self.pending)} queued request(s) held; they run after "
                "your next submitted turn, or /new clears them."
            )
            return
        task = self.pending.pop(0)
        if not self._begin_turn(task, from_queue=True):
            dropped = len(self.pending)
            self.pending.clear()
            if dropped:
                self.query_one("#conversation", RichLog).write(
                    f"Dropped {dropped} remaining queued request(s)."
                )

    def action_stop_or_quit(self):
        if not self.busy:
            self.exit()
            return
        self.stop_event.set()
        self._set_status("Stopping… Waiting for the current operation to finish.")

    def action_quit_chat(self):
        if self.busy:
            self._set_status(
                "A turn is running; wait for it to finish before quitting."
            )
        else:
            self.exit()
