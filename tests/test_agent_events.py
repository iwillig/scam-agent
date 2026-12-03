"""Structured core events shared by run, chat display, and evaluation records."""

import json
import threading
from pathlib import Path

import pytest

from scam.agent.default_agent import DefaultAgent
from scam.agent.environments import LocalEnvironment
from scam.agent.interactive import InteractiveAgent
from scam.agent.models import (
    DEFAULT_ACTION_REGEX,
    format_observation_messages,
    parse_regex_actions,
)
from scam.agent.prompts import (
    DEFAULT_FORMAT_ERROR_TEMPLATE,
    DEFAULT_OBSERVATION_TEMPLATE,
)
from scam.evaluation import run_suite


class ScriptedModel:
    """Replay scripted responses through the real parsing path."""

    def __init__(self, *responses, usage=None):
        self.responses = list(responses)
        self.usage = usage

    def query(self, messages, **kwargs):
        content = self.responses.pop(0)
        actions = parse_regex_actions(
            content,
            action_regex=DEFAULT_ACTION_REGEX,
            format_error_template=DEFAULT_FORMAT_ERROR_TEMPLATE,
        )
        extra = {"actions": actions, "cost": 0.0}
        if self.usage is not None:
            extra["usage"] = self.usage
        return {"role": "assistant", "content": content, "extra": extra}

    def format_message(self, **kwargs):
        return dict(kwargs)

    def format_observation_messages(self, message, outputs, template_vars=None):
        return format_observation_messages(
            outputs,
            observation_template=DEFAULT_OBSERVATION_TEMPLATE,
            template_vars=template_vars,
        )

    def get_template_vars(self, **kwargs):
        return {}

    def serialize(self):
        return {}


def response(command: str) -> str:
    return f"THOUGHT: run it\n\n```mswea_bash_command\n{command}\n```"


def test_core_events_recorded_in_trajectory(tmp_path):
    trajectory_path = tmp_path / "run.traj.json"
    model = ScriptedModel(
        response("echo hello"),
        response("echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT"),
        usage={"input": 10, "output": 5},
    )
    agent = DefaultAgent(
        model, LocalEnvironment(timeout=5), output_path=trajectory_path
    )
    result = agent.run("say hello")

    assert result["exit_status"] == "Submitted"
    assert [event["type"] for event in agent.events] == [
        "budget",
        "model_call_start",
        "model_call_end",
        "tool_start",
        "tool_end",
        "budget",
        "model_call_start",
        "model_call_end",
        "tool_start",
        "tool_end",
        "run_end",
    ]
    assert agent.events[1]["model_call"] == 1
    assert agent.events[2]["usage"] == {"input": 10, "output": 5}
    assert agent.events[3]["tool"] == "bash"
    assert agent.events[4]["returncode"] == 0
    # The submit sentinel raises inside the tool, after the command ran.
    assert agent.events[9]["interrupted"] is True
    assert agent.events[-1]["exit_status"] == "Submitted"

    data = json.loads(trajectory_path.read_text())
    assert data["scam_record"]["events"] == agent.events
    assert data["scam_record"]["events_omitted"] == 0


def test_budget_event_records_remaining_allowances():
    model = ScriptedModel(response("echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT"))
    agent = DefaultAgent(
        model,
        LocalEnvironment(timeout=5),
        step_limit=3,
        wall_time_limit_seconds=100,
    )
    agent.run("finish")
    budgets = [event for event in agent.events if event["type"] == "budget"]
    assert len(budgets) == 1
    assert budgets[0]["steps_left"] == 2
    assert 98 <= budgets[0]["seconds_left"] <= 100
    assert budgets[0]["cost_left"] == 3.0


def test_budget_event_omits_disabled_limits():
    model = ScriptedModel(response("echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT"))
    agent = DefaultAgent(
        model,
        LocalEnvironment(timeout=5),
        step_limit=0,
        wall_time_limit_seconds=0,
        cost_limit=0,
    )
    agent.run("finish")
    budgets = [event for event in agent.events if event["type"] == "budget"]
    assert budgets == [
        {
            "type": "budget",
            "model_calls": 1,
            "steps_left": None,
            "seconds_left": None,
            "cost_left": None,
        }
    ]


def test_event_sink_receives_every_event():
    seen = []
    model = ScriptedModel(response("echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT"))
    agent = DefaultAgent(model, LocalEnvironment(timeout=5))
    agent.event_sink = seen.append
    agent.run("finish")
    assert seen == agent.events


def test_reused_agent_has_fresh_event_log():
    model = ScriptedModel(
        response("echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT"),
        response("echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT"),
    )
    agent = DefaultAgent(model, LocalEnvironment(timeout=5))
    agent.run("first")
    first_events = list(agent.events)
    agent.run("second")
    assert agent.events == first_events
    assert agent.events[-1]["type"] == "run_end"


def test_event_log_is_bounded_and_counts_omissions(tmp_path):
    trajectory_path = tmp_path / "run.traj.json"
    model = ScriptedModel(response("echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT"))
    agent = DefaultAgent(
        model,
        LocalEnvironment(timeout=5),
        event_log_limit=3,
        output_path=trajectory_path,
    )
    agent.run("finish")
    # Five model/tool events plus run_end; the three oldest are dropped.
    assert len(agent.events) == 3
    assert agent.events_omitted == 3
    data = json.loads(trajectory_path.read_text())
    assert data["scam_record"]["events_omitted"] == 3
    assert data["scam_record"]["events"] == agent.events


def test_event_log_limit_must_be_positive():
    model = ScriptedModel()
    with pytest.raises(ValueError):
        DefaultAgent(model, LocalEnvironment(timeout=5), event_log_limit=0)


def test_limit_exceeded_is_recorded():
    model = ScriptedModel(response("echo hi"))
    agent = DefaultAgent(model, LocalEnvironment(timeout=5), step_limit=1)
    result = agent.run("loop forever")
    assert result["exit_status"] == "LimitsExceeded"
    assert {"type": "limit_exceeded", "model_calls": 1, "limit": "step_limit"} in (
        agent.events
    )


def test_format_error_is_recorded():
    model = ScriptedModel(
        "no action here", response("echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT")
    )
    agent = DefaultAgent(model, LocalEnvironment(timeout=5))
    result = agent.run("retry")
    assert result["exit_status"] == "Submitted"
    assert any(event["type"] == "format_error" for event in agent.events)


def test_user_interrupt_is_recorded():
    model = ScriptedModel(response("echo hello"))
    agent = InteractiveAgent(model, LocalEnvironment(timeout=5))
    stop_event = threading.Event()
    stop_event.set()
    agent.stop_event = stop_event
    result = agent.run("stop me")
    # UserInterruption is an InterruptAgentFlow: the loop records the exit
    # message and returns instead of raising.
    assert result["exit_status"] == "UserInterruption"
    assert {"type": "user_interrupt", "model_calls": 0} in agent.events
    # The interactive agent appends its own run summary after run_end.
    assert agent.events[-2]["type"] == "run_end"
    assert agent.events[-1]["type"] == "run_summary"


def test_evaluation_records_events(tmp_path):
    fixture = tmp_path / "fixture"
    fixture.mkdir()
    (fixture / "value.txt").write_text("initial")
    suite = tmp_path / "suite.yml"
    suite.write_text(
        "version: 1\ncases:\n  - id: case1\n    task: edit\n"
        '    fixture: fixture\n    check: "grep -q changed value.txt"\n'
    )

    class Agent:
        n_calls = 1
        cost = 0
        events = [{"type": "run_end", "model_calls": 1, "exit_status": "Submitted"}]
        events_omitted = 0

        def __init__(self, config):
            self.cwd = Path(config["environment"]["cwd"])

        def run(self, task):
            (self.cwd / "value.txt").write_text("changed")
            return {"exit_status": "Submitted"}

    result = run_suite(suite, {"environment": {}, "agent": {}}, agent_factory=Agent)
    case = result["cases"][0]
    assert case["passed"]
    assert case["events"] == Agent.events
    assert case["events_omitted"] == 0
