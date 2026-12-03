"""The agent control loop, ported from mini-swe-agent's DefaultAgent.

See https://mini-swe-agent.com/latest/advanced/control_flow/ for a visual
explanation of the loop this file implements.
"""

import hashlib
import json
import logging
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from jinja2 import StrictUndefined, Template

from scam.agent.builtin_tools import BuiltinTools
from scam.agent.exceptions import (
    FormatError,
    InterruptAgentFlow,
    LimitsExceeded,
    Submitted,
    TimeExceeded,
)
from scam.agent.prompts import (
    DEFAULT_INSTANCE_TEMPLATE,
    DEFAULT_SYSTEM_TEMPLATE,
)
from scam.agent.serialize import config_as_dict, recursive_merge

TRAJECTORY_FORMAT = "mini-swe-agent-1.1"  # compatible with mini-swe-agent's inspector

SAFE_EXIT_STATUSES = frozenset(
    {
        "Submitted",
        "UserInterruption",
        "LimitsExceeded",
        "TimeExceeded",
        "RepeatedFormatError",
    }
)
"""Exit statuses a run can reach while returning at a safe boundary.

Every executed tool call has its observation recorded before the run loop
ends with one of these statuses, so a session that ended this way can be
continued without replaying uncertain tool calls. A run that raised an
uncaught exception is reported as an error instead and never appears here.
"""


@dataclass
class AgentConfig:
    system_template: str = DEFAULT_SYSTEM_TEMPLATE
    """Template for the system message (the first message)."""
    system_prompt_name: str = "default"
    """Display label for the configured system prompt."""
    system_template_path: str | None = None
    system_prompt_ref: str | None = None
    system_prompt_root: str | None = None
    project_instructions_enabled: bool | None = None
    instance_template: str = DEFAULT_INSTANCE_TEMPLATE
    """Template for the first user message specifying the task."""
    step_limit: int = 0
    """Maximum number of model calls. 0 means no limit."""
    cost_limit: float = 3.0
    """Stop after this cost; requires configured model token prices."""
    wall_time_limit_seconds: int = 0
    """Stop after this many seconds of wall-clock time. 0 means no limit."""
    max_consecutive_format_errors: int = 3
    """Exit after this many format errors in a row (0 = no limit)."""
    output_path: Path | None = None
    """Save the trajectory to this path."""
    parallel_tools: list[str] = field(default_factory=list)
    """Tools allowed to run concurrently; others are serial barriers."""
    max_parallel_tools: int = 4
    """Maximum number of concurrent tool calls."""
    event_log_limit: int = 1000
    """Maximum structured events kept for the trajectory; oldest are dropped."""


class DefaultAgent:
    def __init__(self, model, env, *, config_class: type = AgentConfig, **kwargs):
        """See AgentConfig for permitted keyword arguments."""
        self.config = config_class(**kwargs)
        if self.config.max_parallel_tools < 1:
            raise ValueError("max_parallel_tools must be at least 1")
        self.messages: list[dict] = []
        self.model = model
        self.env = env
        self.extra_template_vars: dict = {}
        self.project_instructions: list[tuple[str, str]] = []
        self.frozen_system_prompt = None
        self.resolved_system_prompt = None
        self.active_mcp_tools = []
        self.mcp_warnings = []
        self.prompt_provenance: dict[str, Any] | None = None
        self.message_sink = None
        self.logger = logging.getLogger("scam.agent")
        self.cost = 0.0
        self.n_calls = 0
        self.n_consecutive_format_errors = 0
        self._start_time = time.time()
        if self.config.event_log_limit < 1:
            raise ValueError("event_log_limit must be at least 1")
        self.mcp_runtime = None
        self.builtin_tools = BuiltinTools(env)
        self.tool_providers = []
        self.event_sink = None
        """Optional callable that receives each structured event dictionary."""
        self._event_lock = threading.Lock()
        self.events: list[dict] = []
        self.events_omitted = 0
        self._input_lock = threading.Lock()
        self.pending_inputs: list[str] = []

    def submit_input(self, text: str) -> None:
        """Queue a user message for delivery at the next safe boundary."""
        with self._input_lock:
            self.pending_inputs.append(text)
        self.emit_event("input_queued")

    def clear_pending_input(self) -> None:
        """Discard queued user messages that were never delivered."""
        with self._input_lock:
            self.pending_inputs.clear()

    def _deliver_pending_input(self) -> None:
        """Add queued user messages to the conversation between steps."""
        with self._input_lock:
            pending = self.pending_inputs
            self.pending_inputs = []
        for text in pending:
            self.add_messages(self.model.format_message(role="user", content=text))
            self.emit_event("input_delivered", text=text)

    def emit_event(self, kind: str, **fields) -> None:
        """Record a structured run event and forward it to the sink, if any."""
        event = {"type": kind, "model_calls": self.n_calls, **fields}
        with self._event_lock:
            if len(self.events) >= self.config.event_log_limit:
                self.events.pop(0)
                self.events_omitted += 1
            self.events.append(event)
        sink = self.event_sink
        if sink is not None:
            sink(event)

    def get_template_vars(self, **kwargs) -> dict:
        return recursive_merge(
            config_as_dict(self.config),
            self.env.get_template_vars(),
            self.model.get_template_vars(),
            {
                "n_model_calls": self.n_calls,
                "model_cost": self.cost,
                "elapsed_seconds": int(time.time() - self._start_time),
            },
            self.extra_template_vars,
            kwargs,
        )

    def _render_template(self, template: str) -> str:
        return Template(template, undefined=StrictUndefined).render(
            **self.get_template_vars()
        )

    def add_messages(self, *messages: dict) -> list[dict]:
        self.logger.debug(messages)
        self.messages.extend(messages)
        if self.message_sink is not None:
            self.message_sink(self.messages)
        return list(messages)

    def handle_uncaught_exception(self, e: Exception) -> list[dict]:
        return self.add_messages(
            self.model.format_message(
                role="exit",
                content=str(e),
                extra={
                    "exit_status": type(e).__name__,
                    "submission": "",
                    "exception_str": str(e),
                    "traceback": traceback.format_exc(),
                },
            )
        )

    def run(self, task: str = "", **kwargs) -> dict:
        """Run until the agent finishes, closing MCP sessions afterward."""
        result = None
        primary_error = None
        with self._event_lock:
            self.events.clear()
            self.events_omitted = 0
        self.clear_pending_input()
        try:
            if not kwargs.get("continue_session", False):
                self.reset_session_state()
                self._prepare_system_prompt()
            for provider in self.tool_providers:
                if start_run := getattr(provider, "start_run", None):
                    start_run()
            if start := getattr(self.env, "ensure_started", None):
                start()
            with self.mcp_runtime or nullcontext() as runtime:
                if (
                    getattr(getattr(self.model, "config", None), "protocol", None)
                    == "native"
                ):
                    self.active_mcp_tools = list(runtime.tools) if runtime else []
                    self.mcp_warnings = (
                        list(getattr(runtime, "warnings", [])) if runtime else []
                    )
                    self.model.native_tools = (
                        self.builtin_tools.tools
                        + [
                            tool
                            for provider in self.tool_providers
                            for tool in provider.tools
                        ]
                        + (runtime.tools if runtime else [])
                    )
                result = self._run(task, **kwargs)
                if self.mcp_warnings:
                    result["mcp_warnings"] = list(self.mcp_warnings)
                for provider in self.tool_providers:
                    if finish_run := getattr(provider, "finish_run", None):
                        result["git_review"] = {
                            "refs": finish_run(),
                            "context": provider.review.context(),
                            "coverage": provider.coverage_summary(),
                        }
        except BaseException as exc:
            primary_error = exc
            raise
        finally:
            if cleanup := getattr(self.env, "cleanup", None):
                try:
                    cleanup()
                except Exception as exc:
                    warning = f"Environment cleanup failed: {exc}"
                    self.logger.warning(warning)
                    if primary_error is not None:
                        primary_error.add_note(warning)
                    elif result is not None:
                        result["cleanup_warning"] = warning
        return result

    def reset_session_state(self):
        """Discard prior run state before preparing a new session."""
        self.messages = []
        self.cost = 0.0
        self.n_calls = 0
        self.n_consecutive_format_errors = 0
        self.prompt_provenance = None
        self.mcp_warnings = []
        self.resolved_system_prompt = None
        self._start_time = time.time()

    def _prepare_system_prompt(self):
        if self.config.system_prompt_ref:
            from scam.system_prompts import resolve_system_prompt

            self.resolved_system_prompt = (
                self.frozen_system_prompt
                or resolve_system_prompt(
                    self.config.system_prompt_root,
                    self.config.system_prompt_ref,
                    getattr(self.model.config, "protocol", "shell"),
                )
            )
        else:
            self.resolved_system_prompt = None
        if self.config.project_instructions_enabled is not None:
            import os

            from scam.instructions import load_project_instructions

            cwd = getattr(self.env.config, "cwd", None) or os.getcwd()
            self.project_instructions = (
                load_project_instructions(cwd)
                if self.config.project_instructions_enabled
                else []
            )

    def _run(self, task: str = "", *, continue_session: bool = False, **kwargs) -> dict:
        if continue_session:
            # A previous run that returned ended with an exit message at a safe
            # boundary: every executed tool has its observation recorded, so
            # continuing adds input without replaying anything. A run that
            # raised, crashed, or lost storage writes must not continue.
            if not self.messages or self.messages[-1].get("role") != "exit":
                raise ValueError(
                    "Only a session that ended at a safe boundary can be continued"
                )
            self.add_messages(self.model.format_message(role="user", content=task))
            self.n_consecutive_format_errors = 0
            return self._run_loop()
        self.extra_template_vars = {"task": task, **kwargs}
        if reset := getattr(self.model, "reset", None):
            reset()
        prompt_text = (
            self.resolved_system_prompt.content
            if self.resolved_system_prompt is not None
            else self._render_template(
                Path(self.config.system_template_path).read_text(encoding="utf-8")
                if self.config.system_template_path
                else self.config.system_template
            )
        )
        system_text = prompt_text + "".join(
            f"\n\nProject instructions ({path}):\n{text}"
            for path, text in self.project_instructions
        )
        if self.mcp_warnings:
            system_text += "\n\nUnavailable MCP tools:\n" + "\n".join(self.mcp_warnings)
        self.add_messages(
            self.model.format_message(role="system", content=system_text),
            self.model.format_message(
                role="user",
                content=self._render_template(self.config.instance_template),
            ),
        )
        from scam.prompt_provenance import (
            build_prompt_provenance,
            comparison_system_text,
        )

        actual_text = self.messages[0]["content"]
        comparison_text = (
            comparison_system_text(self, prompt_text)
            if actual_text == system_text
            else None
        )
        self.prompt_provenance = build_prompt_provenance(
            self, actual_text, comparison_text
        )
        return self._run_loop()

    def _budget_fields(self) -> dict:
        """Remaining allowances; None means that limit is disabled."""
        elapsed = int(time.time() - self._start_time)
        return {
            "steps_left": (
                self.config.step_limit - self.n_calls
                if self.config.step_limit > 0
                else None
            ),
            "seconds_left": (
                self.config.wall_time_limit_seconds - elapsed
                if self.config.wall_time_limit_seconds > 0
                else None
            ),
            "cost_left": (
                round(self.config.cost_limit - self.cost, 6)
                if self.config.cost_limit > 0
                else None
            ),
        }

    def _tool_schema_hash(self):
        if getattr(getattr(self.model, "config", None), "protocol", None) != "native":
            return None
        tools = getattr(self.model, "native_tools", None)
        if tools is None:
            return None
        schemas = sorted(
            ({"name": tool.name, "parameters": tool.input_schema} for tool in tools),
            key=lambda item: item["name"],
        )
        encoded = json.dumps(schemas, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(encoded.encode("utf-8")).hexdigest()

    def _run_loop(self) -> dict:
        while True:
            self._deliver_pending_input()
            try:
                self.step()
                self.n_consecutive_format_errors = 0
            except FormatError as e:
                # Parsing failed after billing, before recording the cost.
                self.emit_event("format_error")
                error_extra = e.messages[0].get("extra", {})
                self.cost += error_extra.get("cost", 0.0)
                if "response" in error_extra:
                    self.add_messages(
                        {
                            "role": "assistant",
                            "content": error_extra["response"],
                        }
                    )
                self.n_consecutive_format_errors += 1
                if (
                    0
                    < self.config.max_consecutive_format_errors
                    <= self.n_consecutive_format_errors
                ):
                    self.add_messages(
                        *e.messages,
                        {
                            "role": "exit",
                            "content": "RepeatedFormatError",
                            "extra": {
                                "exit_status": "RepeatedFormatError",
                                "submission": "",
                            },
                        },
                    )
                else:
                    self.add_messages(*e.messages)
            except InterruptAgentFlow as e:
                self.add_messages(*e.messages)
            except Exception as e:
                self.handle_uncaught_exception(e)
                raise
            finally:
                self.save(self.config.output_path)
            if self.messages[-1].get("role") == "exit":
                break
        self.emit_event(
            "run_end",
            exit_status=self.messages[-1]
            .get("extra", {})
            .get("exit_status", "Unknown"),
            mcp_warnings=len(self.mcp_warnings),
        )
        self.save(self.config.output_path)
        return self.messages[-1].get("extra", {})

    def step(self) -> list[dict]:
        """Query the LM, execute actions."""
        return self.execute_actions(self.query())

    def query(self) -> dict:
        """Query the model and return its message. Override to add hooks."""
        if (
            0 < self.config.step_limit <= self.n_calls
            or 0 < self.config.cost_limit <= self.cost
        ):
            self.emit_event("limit_exceeded", limit="step_limit")
            raise LimitsExceeded(
                {
                    "role": "exit",
                    "content": "LimitsExceeded",
                    "extra": {
                        "exit_status": "LimitsExceeded",
                        "submission": "",
                    },
                }
            )
        if (
            0
            < self.config.wall_time_limit_seconds
            <= int(time.time() - self._start_time)
        ):
            self.emit_event("limit_exceeded", limit="wall_time_limit_seconds")
            raise TimeExceeded(
                {
                    "role": "exit",
                    "content": "TimeExceeded",
                    "extra": {"exit_status": "TimeExceeded", "submission": ""},
                }
            )
        self.n_calls += 1
        self.emit_event("budget", **self._budget_fields())
        self.emit_event("model_call_start", model_call=self.n_calls)
        message = self.model.query(self.messages)
        self.cost += message.get("extra", {}).get("cost", 0.0)
        self.add_messages(message)
        self.emit_event(
            "model_call_end",
            model_call=self.n_calls,
            usage=message.get("extra", {}).get("usage"),
        )
        return message

    def on_action_start(self, action: dict) -> None:
        """Hook called when an action begins execution."""

    def on_action_result(self, action: dict, result: dict) -> None:
        """Hook called after an action returns, including unsuccessful results."""

    def execute_actions(self, message: dict) -> list[dict]:
        """Execute actions and return the added observation messages."""
        if message.get("extra", {}).get("native_final"):
            submission = message.get("content", "")
            raise Submitted(
                {
                    "role": "exit",
                    "content": submission,
                    "extra": {
                        "exit_status": "Submitted",
                        "submission": submission,
                    },
                }
            )
        actions = message.get("extra", {}).get("actions", [])
        outputs = []
        parallel_batch = []

        def execute(action):
            tool = str(action.get("tool", "bash"))
            arguments = action.get("arguments")
            path = arguments.get("path") if isinstance(arguments, dict) else None
            self.emit_event(
                "tool_start",
                tool=tool,
                target=str(path).replace("\n", " ")[:120] if path else None,
            )
            self.on_action_start(action)
            try:
                result = execute_action(action)
            except InterruptAgentFlow:
                # The tool itself completed; flow control (such as a submit
                # sentinel or user interruption) ended the run.
                self.emit_event("tool_end", tool=tool, interrupted=True)
                raise
            except Exception as exc:
                self.on_action_result(
                    action,
                    {
                        "returncode": 1,
                        "output": "",
                        "exception_info": f"{type(exc).__name__}: {exc}",
                    },
                )
                self.emit_event("tool_end", tool=tool, returncode=1)
                raise
            self.on_action_result(action, result)
            self.emit_event("tool_end", tool=tool, returncode=result.get("returncode"))
            return result

        def execute_action(action):
            if (
                "tool" in action
                and getattr(getattr(self.model, "config", None), "protocol", None)
                == "native"
            ):
                if action["tool"] in {tool.name for tool in self.builtin_tools.tools}:
                    return self.builtin_tools.execute(action)
                for provider in self.tool_providers:
                    if action["tool"] in {tool.name for tool in provider.tools}:
                        return provider.execute(action)
                if self.mcp_runtime:
                    return self.mcp_runtime.execute(action)
                return {
                    "output": f"Unknown tool: {action['tool']}",
                    "returncode": 1,
                    "exception_info": "",
                }
            return self.env.execute(action)

        def flush():
            if parallel_batch:
                with ThreadPoolExecutor(
                    max_workers=self.config.max_parallel_tools
                ) as pool:
                    outputs.extend(pool.map(execute, parallel_batch))
                parallel_batch.clear()

        for action in actions:
            if action.get("tool") in self.config.parallel_tools:
                parallel_batch.append(action)
            else:
                flush()
                outputs.append(execute(action))
        flush()
        for output in outputs:
            text = output.get("output", "")
            if len(text) > 50000:
                output["output"] = (
                    text[:25000] + "\n[output truncated]\n" + text[-25000:]
                )
        return self.add_messages(
            *self.model.format_observation_messages(
                message, outputs, self.get_template_vars()
            )
        )

    def estimated_cost(self):
        """Return cost only when prices and usage are complete."""
        config = getattr(self.model, "config", None)
        if not (
            getattr(config, "input_cost_per_mtok", 0)
            and getattr(config, "output_cost_per_mtok", 0)
        ):
            return None
        usages = [m.get("extra", {}).get("usage") for m in self.messages]
        usages = [u for u in usages if isinstance(u, dict)]
        if len(usages) != self.n_calls or not usages:
            return None
        if not all(
            type(u.get(key)) is int and u[key] >= 0
            for u in usages
            for key in ("input", "output")
        ):
            return None
        return self.cost

    def serialize(self, *extra_dicts) -> dict:
        """Serialize agent state as a JSON-compatible dictionary."""
        last_message = self.messages[-1] if self.messages else {}
        last_extra = last_message.get("extra", {})
        usages = [m.get("extra", {}).get("usage") for m in self.messages]
        usages = [u for u in usages if isinstance(u, dict)]

        def total_usage(key):
            values = [u.get(key) for u in usages]
            return (
                sum(values)
                if len(values) == self.n_calls
                and values
                and all(type(v) is int for v in values)
                else None
            )

        agent_data = {
            "scam_record": {
                "version": 1,
                "started_at_unix": self._start_time,
                "elapsed_seconds": max(0.0, time.time() - self._start_time),
                "outcome": last_extra.get("exit_status") or None,
                "prompt_provenance": self.prompt_provenance,
                "model_calls": self.n_calls,
                "usage": {
                    "input": total_usage("input"),
                    "output": total_usage("output"),
                },
                "estimated_cost": self.estimated_cost(),
                "events": list(self.events),
                "events_omitted": self.events_omitted,
            },
            "info": {
                "model_stats": {
                    "instance_cost": self.cost,
                    "api_calls": self.n_calls,
                },
                "config": {
                    "agent": config_as_dict(self.config),
                    "agent_type": (
                        f"{self.__class__.__module__}.{self.__class__.__name__}"
                    ),
                },
                "exit_status": last_extra.get("exit_status", ""),
                "submission": last_extra.get("submission", ""),
            },
            "messages": self.messages,
            "trajectory_format": TRAJECTORY_FORMAT,
        }
        return recursive_merge(
            agent_data,
            self.model.serialize(),
            self.env.serialize(),
            *extra_dicts,
        )

    def save(self, path: Path | None, *extra_dicts) -> dict:
        """Save the trajectory if a path is given; return serialized data."""
        data = self.serialize(*extra_dicts)
        if path:
            path = Path(path)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(data, indent=2, default=repr))
        return data
