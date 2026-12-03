"""An agent that displays model responses and command observations."""

import threading
from dataclasses import dataclass

import click

from scam.agent.default_agent import AgentConfig, DefaultAgent
from scam.agent.exceptions import FormatError, UserInterruption


def total_text(value, partial=False):
    """Render a usage total; unknown values stay visible as 'unknown'."""
    if value is None:
        return "unknown"
    return f"{value:,}{' partial' if partial else ''}"


def totals_text(totals):
    return (
        f"input {total_text(totals['input'], totals['input_partial'])}, "
        f"output {total_text(totals['output'], totals['output_partial'])}"
    )


def usage_call_text(call, totals):
    return (
        f"[tokens] call: input {total_text(call['input'])}, "
        f"output {total_text(call['output'])} | "
        f"total: {totals_text(totals)}"
    )


def budget_text(fields):
    """Render remaining step, time, and cost allowances for a status line."""
    parts = []
    if fields.get("steps_left") is not None:
        parts.append(f"{fields['steps_left']} steps left")
    if fields.get("seconds_left") is not None:
        parts.append(f"{fields['seconds_left']}s left")
    if fields.get("cost_left") is not None:
        parts.append(f"${fields['cost_left']:.2f} left")
    return " · ".join(parts)


@dataclass
class InteractiveAgentConfig(AgentConfig):
    mode: str = "yolo"
    """Legacy setting: only unattended execution is supported."""


class InteractiveAgent(DefaultAgent):
    def __init__(
        self,
        model,
        env,
        *,
        config_class: type = InteractiveAgentConfig,
        **kwargs,
    ):
        super().__init__(model, env, config_class=config_class, **kwargs)
        self._displayed_actions = 0
        self._progress_omitted = False
        self._reset_usage()
        self.progress_sink = None
        self.tool_result_sink = None
        self.stop_event = None
        self.tool_call_count = 0
        self._tool_count_lock = threading.Lock()
        if self.config.mode != "yolo":
            raise ValueError(
                "Tool approval is no longer supported; remove agent.mode "
                "or set it to 'yolo'. "
                "Commands will run without confirmation."
            )

    def _emit(self, text, *, color=None):
        if self.progress_sink is not None:
            self.progress_sink(text)
        elif color:
            click.secho(text, fg=color)
        else:
            click.echo(text)

    def _check_stopped(self):
        if self.stop_event is not None and self.stop_event.is_set():
            self.emit_event("user_interrupt")
            raise UserInterruption(
                {
                    "role": "exit",
                    "content": "Stopped by user",
                    "extra": {
                        "exit_status": "UserInterruption",
                        "submission": "",
                    },
                }
            )

    def _reset_usage(self):
        self._usage_totals = {"input": 0, "output": 0}
        self._usage_seen = {"input": False, "output": False}
        self._usage_missing = {"input": False, "output": False}
        self._usage_lines = 0
        self._usage_omitted = False
        self._has_usage = False

    def _usage_fields(self):
        """Cumulative usage totals for events; None means unknown."""
        return {
            "input": self._usage_totals["input"] if self._usage_seen["input"] else None,
            "output": self._usage_totals["output"]
            if self._usage_seen["output"]
            else None,
            "input_partial": self._usage_missing["input"],
            "output_partial": self._usage_missing["output"],
        }

    def _show_usage(self, extra):
        if "usage" not in extra:
            return
        self._has_usage = True
        usage = extra.get("usage") or {}
        call = {"input": None, "output": None}
        for key in ("input", "output"):
            value = usage.get(key)
            if type(value) is int and value >= 0:
                self._usage_totals[key] += value
                self._usage_seen[key] = True
                call[key] = value
            else:
                self._usage_missing[key] = True
        totals = self._usage_fields()
        self.emit_event(
            "usage",
            call_input=call["input"],
            call_output=call["output"],
            text=usage_call_text(call, totals),
            **totals,
        )
        if self.progress_sink is None:
            if self._usage_lines < 30:
                self._emit(usage_call_text(call, totals))
                self._usage_lines += 1
            elif not self._usage_omitted:
                self._emit("[Further token progress omitted]")
                self._usage_omitted = True

    def on_action_start(self, action: dict) -> None:
        self._check_stopped()
        with self._tool_count_lock:
            self.tool_call_count += 1

    def on_action_result(self, action: dict, result: dict) -> None:
        if self.tool_result_sink is not None:
            self.tool_result_sink(action, result)

    def run(self, task: str = "", **kwargs) -> dict:
        self.tool_call_count = 0
        self._displayed_actions = 0
        self._progress_omitted = False
        self._reset_usage()
        try:
            return super().run(task, **kwargs)
        finally:
            summary = {
                "tool_calls": self.tool_call_count,
                "text": f"[tools] calls: {self.tool_call_count}",
                **self._usage_fields(),
            }
            if self._has_usage:
                summary["usage_text"] = (
                    f"[tokens] run total: {totals_text(self._usage_fields())}"
                )
            self.emit_event("run_summary", **summary)
            if self.progress_sink is None:
                self._emit(summary["text"])
                if self._has_usage:
                    self._emit(summary["usage_text"])

    def query(self) -> dict:
        self._check_stopped()
        if self.progress_sink is not None:
            self._emit("Waiting for model response")
        has_stream_callback = self.progress_sink is not None and hasattr(
            self.model, "stream_callback"
        )
        previous_callback = getattr(self.model, "stream_callback", None)
        if has_stream_callback:

            def stream_callback(source, text):
                # Streaming deltas are display-only: they are forwarded to the
                # event sink but never recorded in the bounded event log.
                if source == "reset":
                    return
                sink = self.event_sink
                if sink is not None:
                    sink({"type": "model_stream", "source": source, "text": text})

            self.model.stream_callback = stream_callback
        try:
            message = super().query()
        except FormatError as exc:
            if exc.messages:
                self._show_usage(exc.messages[0].get("extra", {}))
            raise
        finally:
            if has_stream_callback:
                self.model.stream_callback = previous_callback
        self._show_usage(message.get("extra", {}))
        self._check_stopped()
        if self.progress_sink is not None:
            # Views render tool starts from tool_start events.
            return message
        for action in message.get("extra", {}).get("actions", []):
            if self._displayed_actions >= 30:
                if not self._progress_omitted:
                    self._emit("[Further tool progress omitted]")
                    self._progress_omitted = True
                continue
            tool = str(action.get("tool", "bash")).replace("\n", " ")[:60]
            args = action.get("arguments", {})
            path = args.get("path") if isinstance(args, dict) else None
            detail = f" {str(path).replace(chr(10), ' ')[:120]}" if path else ""
            self._emit(f"[tool] {tool}{detail}", color="cyan")
            self._displayed_actions += 1
        return message

    def execute_actions(self, message: dict) -> list[dict]:
        self._check_stopped()
        return super().execute_actions(message)
