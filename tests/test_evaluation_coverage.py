import json
import subprocess

import pytest
from click.testing import CliRunner

from scam.agent.cli import agent_commands
from scam.evaluation import load_suite, run_suite
from scam.storage import Storage


@pytest.fixture
def suite_path(tmp_path):
    (tmp_path / "fixture").mkdir()
    path = tmp_path / "suite.yml"
    path.write_text(
        "version: 1\ncases:\n  - {id: case, task: test, fixture: fixture, check: 'true'}\n"
    )
    return path


class FakeAgent:
    messages = []
    n_calls = 1
    cost = 0
    prompt_provenance = None

    def run(self, task):
        return {"exit_status": "Submitted"}


def test_eval_cli_runs_saves_and_compares(suite_path, tmp_path, monkeypatch):
    config = tmp_path / "scam.yml"
    config.write_text(
        "version: 1\ndefault_agent: x\nagents:\n  x:\n    model: {model_name: fake}\n"
    )
    storage = Storage(tmp_path / "private" / "db")
    monkeypatch.setattr("scam.storage.Storage", lambda: storage)
    monkeypatch.setattr(
        "scam.evaluation.run_suite",
        lambda *args, **kwargs: run_suite(
            *args, **kwargs, agent_factory=lambda config: FakeAgent()
        ),
    )
    runner = CliRunner()
    base = ["--config", str(config)]
    result = runner.invoke(
        agent_commands,
        base + ["eval", "run", str(suite_path), "--step-limit", "4"],
    )
    assert result.exit_code == 0, result.output
    run = json.loads(result.output)
    assert run["cases"][0]["passed"]
    assert run["cases"][0]["limits"]["step_limit"] == 4
    assert storage.get_evaluation(run["run_id"])["cases"][0]["passed"]
    comparison = runner.invoke(
        agent_commands, base + ["eval", "compare", run["run_id"], run["run_id"]]
    )
    assert comparison.exit_code == 0, comparison.output
    compared = json.loads(comparison.output)[0]
    assert compared["before"] is True
    assert compared["limits_before"]["step_limit"] == 4
    assert compared["limit_warnings"] == []
    assert compared["symlink_warning"] is None
    missing = runner.invoke(
        agent_commands, base + ["eval", "compare", "missing", "missing"]
    )
    assert missing.exit_code == 1
    assert "not found" in missing.output
    invalid = runner.invoke(
        agent_commands, base + ["eval", "run", str(suite_path), "--step-limit", "0"]
    )
    assert invalid.exit_code != 0
    assert "--step-limit" in invalid.output


def test_eval_cli_failed_check_exits_nonzero(suite_path, tmp_path, monkeypatch):
    suite_path.write_text(suite_path.read_text().replace("'true'", "'false'"))
    config = tmp_path / "scam.yml"
    config.write_text(
        "version: 1\ndefault_agent: x\nagents:\n  x:\n    model: {model_name: fake}\n"
    )
    storage = Storage(tmp_path / "private" / "db")
    monkeypatch.setattr("scam.storage.Storage", lambda: storage)
    monkeypatch.setattr(
        "scam.evaluation.run_suite",
        lambda *args, **kwargs: run_suite(
            *args, **kwargs, agent_factory=lambda config: FakeAgent()
        ),
    )
    result = CliRunner().invoke(
        agent_commands, ["--config", str(config), "eval", "run", str(suite_path)]
    )
    assert result.exit_code == 1
    saved = json.loads(result.output)
    assert saved["cases"][0]["passed"] is False
    assert storage.get_evaluation(saved["run_id"])["cases"][0]["check_returncode"] != 0


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("version: 2\ncases: []", "version: 1"),
        ("version: 1\ncases: []", "nonempty list"),
        ("version: 1\ncases: [{}]", "must contain"),
        (
            "version: 1\ncases: [{id: '', task: x, fixture: fixture, check: x}]",
            "nonempty strings",
        ),
        (
            "version: 1\ncases: [{id: x, task: x, fixture: missing, check: x}]",
            "Fixture directory not found",
        ),
        (
            "version: 1\ncases: [{id: x, task: x, fixture: fixture, check: x}, {id: x, task: x, fixture: fixture, check: x}]",
            "unique",
        ),
    ],
)
def test_suite_rejects_invalid_cases(suite_path, content, message):
    suite_path.write_text(content)
    with pytest.raises(ValueError, match=message):
        load_suite(suite_path)


@pytest.mark.parametrize("name", ["step_limit", "wall_time_limit", "check_timeout"])
@pytest.mark.parametrize("value", [0, -1, True, 1.5, "1"])
def test_evaluation_limits_reject_non_positive_or_non_integer_values(
    suite_path, name, value
):
    with pytest.raises(ValueError, match=f"{name} must be a positive integer"):
        run_suite(suite_path, {}, **{name: value})


def test_check_timeout_is_failed_and_recorded(suite_path, monkeypatch):
    def timeout(*args):
        raise subprocess.TimeoutExpired("check", 1)

    monkeypatch.setattr("scam.evaluation._run", timeout)
    result = run_suite(
        suite_path, {}, check_timeout=1, agent_factory=lambda config: FakeAgent()
    )
    case = result["cases"][0]
    assert case["status"] == "Error"
    assert case["passed"] is False
    assert case["check_returncode"] is None
    assert "timed out" in case["check_output"]


def test_wall_time_limit_is_independent_for_each_case(suite_path, monkeypatch):
    from types import SimpleNamespace

    from scam.agent.default_agent import DefaultAgent
    from scam.agent.environments import LocalEnvironment

    suite_path.write_text(
        "version: 1\ncases:\n"
        "  - {id: one, task: test, fixture: fixture, check: 'true'}\n"
        "  - {id: two, task: test, fixture: fixture, check: 'true'}\n"
    )
    clock = [100.0]
    monkeypatch.setattr(
        "scam.agent.default_agent.time", SimpleNamespace(time=lambda: clock[0])
    )

    class Model:
        config = SimpleNamespace(protocol="native")
        native_tools = []

        def reset(self):
            pass

        def get_template_vars(self):
            return {}

        def format_message(self, **kwargs):
            return kwargs

        def serialize(self):
            return {}

        def query(self, messages):
            clock[0] += 2
            return {"role": "assistant", "content": "", "extra": {"actions": []}}

        def format_observation_messages(self, message, outputs, template_vars):
            return []

    def factory(config):
        return DefaultAgent(
            Model(),
            LocalEnvironment(cwd=config["environment"]["cwd"]),
            **config["agent"],
        )

    result = run_suite(suite_path, {}, wall_time_limit=1, agent_factory=factory)
    for case in result["cases"]:
        assert case["status"] == "TimeExceeded"
        assert case["model_calls"] == 1
        assert case["passed"] is False
        assert case["check_returncode"] == 0
        assert case["limits"]["wall_time_limit_seconds"] == 1


def test_model_call_limit_stops_unfinished_case(suite_path):
    from types import SimpleNamespace

    from scam.agent.default_agent import DefaultAgent
    from scam.agent.environments import LocalEnvironment

    class Model:
        config = SimpleNamespace(
            protocol="native", input_cost_per_mtok=0, output_cost_per_mtok=0
        )
        native_tools = []

        def reset(self):
            pass

        def get_template_vars(self):
            return {}

        def format_message(self, **kwargs):
            return kwargs

        def serialize(self):
            return {}

        def query(self, messages):
            return {"role": "assistant", "content": "", "extra": {"actions": []}}

        def format_observation_messages(self, message, outputs, template_vars):
            return []

    def factory(config):
        return DefaultAgent(
            Model(),
            LocalEnvironment(cwd=config["environment"]["cwd"]),
            **config["agent"],
        )

    result = run_suite(suite_path, {}, step_limit=2, agent_factory=factory)
    case = result["cases"][0]
    assert case["status"] == "LimitsExceeded"
    assert case["model_calls"] == 2
    assert case["passed"] is False
    assert case["check_returncode"] == 0
