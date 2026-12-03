"""Delivery of queued user input between agent steps (steering)."""

import json
import threading

from scam.agent.default_agent import DefaultAgent
from scam.agent.environments import LocalEnvironment
from scam.agent.models import (
    DEFAULT_ACTION_REGEX,
    format_observation_messages,
    parse_regex_actions,
)
from scam.agent.prompts import (
    DEFAULT_FORMAT_ERROR_TEMPLATE,
    DEFAULT_OBSERVATION_TEMPLATE,
)


def response(command: str) -> str:
    return f"THOUGHT: run it\n\n```mswea_bash_command\n{command}\n```"


class HookedModel:
    """Scripted shell-protocol responses with a per-query hook."""

    def __init__(self, *responses, on_query=None):
        self.responses = list(responses)
        self.on_query = on_query
        self.histories = []

    def query(self, messages):
        if self.on_query is not None:
            self.on_query(len(self.histories) + 1, messages)
        self.histories.append(list(messages))
        content = self.responses.pop(0)
        actions = parse_regex_actions(
            content,
            action_regex=DEFAULT_ACTION_REGEX,
            format_error_template=DEFAULT_FORMAT_ERROR_TEMPLATE,
        )
        return {
            "role": "assistant",
            "content": content,
            "extra": {"actions": actions, "cost": 0.0},
        }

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


def test_pending_input_is_delivered_between_steps():
    holder = []
    model = HookedModel(
        response("echo hello"),
        response("echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT"),
        on_query=lambda number, messages: (
            holder[0].submit_input("switch to plan B") if number == 1 else None
        ),
    )
    agent = DefaultAgent(model, LocalEnvironment(timeout=5))
    holder.append(agent)
    result = agent.run("start")

    assert result["exit_status"] == "Submitted"
    # The second model call saw the steering message before its own prompt.
    second_call = model.histories[1]
    assert second_call[-1] == {"role": "user", "content": "switch to plan B"}
    assert {
        "type": "input_delivered",
        "model_calls": 1,
        "text": "switch to plan B",
    } in (agent.events)


def test_delivered_input_is_recorded_in_the_trajectory(tmp_path):
    trajectory_path = tmp_path / "run.traj.json"
    holder = []
    model = HookedModel(
        response("echo hello"),
        response("echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT"),
        on_query=lambda number, messages: (
            holder[0].submit_input("switch to plan B") if number == 1 else None
        ),
    )
    agent = DefaultAgent(
        model, LocalEnvironment(timeout=5), output_path=trajectory_path
    )
    holder.append(agent)
    agent.run("start")

    data = json.loads(trajectory_path.read_text())
    delivered = [
        event
        for event in data["scam_record"]["events"]
        if event["type"] == "input_delivered"
    ]
    assert delivered == [
        {"type": "input_delivered", "model_calls": 1, "text": "switch to plan B"}
    ]
    contents = [message.get("content") for message in data["messages"]]
    assert "switch to plan B" in contents


def test_input_submitted_from_another_thread_is_delivered(tmp_path):
    started = threading.Event()
    release = threading.Event()
    holder = []

    def on_query(number, messages):
        if number != 1:
            return
        started.set()
        assert release.wait(5)
        release.clear()

    model = HookedModel(
        response("echo hello"),
        response("echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT"),
        on_query=on_query,
    )
    agent = DefaultAgent(model, LocalEnvironment(timeout=5))
    holder.append(agent)
    outcome = []
    thread = threading.Thread(target=lambda: outcome.append(agent.run("start")))
    thread.start()
    assert started.wait(3)
    # The user submits while the first model call is still running.
    agent.submit_input("switch to plan B")
    release.set()
    thread.join(5)
    assert not thread.is_alive()
    assert outcome[0]["exit_status"] == "Submitted"
    assert model.histories[1][-1] == {"role": "user", "content": "switch to plan B"}
    assert agent.pending_inputs == []


def test_run_start_discards_stale_pending_input():
    model = HookedModel(response("echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT"))
    agent = DefaultAgent(model, LocalEnvironment(timeout=5))
    agent.submit_input("stale request")
    result = agent.run("fresh task")
    assert result["exit_status"] == "Submitted"
    assert agent.pending_inputs == []
    assert all(message.get("content") != "stale request" for message in agent.messages)
