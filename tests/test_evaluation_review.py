from types import SimpleNamespace

import pytest

from scam.agent.default_agent import DefaultAgent
from scam.evaluation import compare_runs, run_suite


class FakeAgent:
    messages = []
    n_calls = 1
    cost = 0

    def __init__(self, config):
        self.config = config

    def run(self, task):
        return {"exit_status": "Submitted"}


def test_evaluation_identity_and_limits(tmp_path):
    fixture = tmp_path / "fixture"
    fixture.mkdir()
    file = fixture / "data"
    file.write_text("one")
    suite = tmp_path / "suite.yml"
    suite.write_text(
        "version: 1\ncases:\n  - {id: x, task: do, fixture: fixture, check: 'true'}\n"
    )
    seen = []

    def factory(config):
        seen.append(config)
        return FakeAgent(config)

    config = {"agent": {"step_limit": 3, "wall_time_limit_seconds": 0}}
    first = run_suite(suite, config, agent_factory=factory)
    assert seen[0]["agent"]["step_limit"] == 3
    assert seen[0]["agent"]["wall_time_limit_seconds"] == 300
    assert first["cases"][0]["estimated_cost"] is None
    assert compare_runs(first, first)[0]["case_identity_warning"] is None
    file.write_text("two")
    second = run_suite(suite, config, agent_factory=factory)
    assert "differs" in compare_runs(first, second)[0]["case_identity_warning"]
    old = {"cases": [{"id": "x", "passed": True}]}
    assert "missing" in compare_runs(first, old)[0]["case_identity_warning"]
    with pytest.raises(ValueError, match="step_limit"):
        run_suite(suite, config, step_limit=0, agent_factory=factory)


def test_compare_old_and_missing_cases_keeps_unknown_costs():
    old = {"cases": [{"id": "old", "passed": True, "estimated_cost": 0}]}
    new = {
        "cases": [
            {
                "id": "old",
                "passed": False,
                "case_identity": "hash",
                "cost_policy": 1,
                "estimated_cost": 0,
            },
            {
                "id": "new",
                "passed": True,
                "case_identity": "hash",
                "cost_policy": 1,
                "estimated_cost": 0,
            },
        ]
    }
    added, changed = compare_runs(old, new)
    assert added["id"] == "new" and added["before"] is None
    assert "missing" in added["case_identity_warning"]
    assert changed["id"] == "old"
    assert "missing" in changed["case_identity_warning"]
    assert changed["estimated_cost_before"] is None
    assert changed["estimated_cost_after"] == 0
    assert changed["cost_warning"] is not None


def test_cost_requires_complete_usage_and_prices():
    model = SimpleNamespace(
        config=SimpleNamespace(input_cost_per_mtok=1, output_cost_per_mtok=1)
    )
    agent = DefaultAgent(model, SimpleNamespace())
    agent.n_calls = 1
    agent.cost = 0.0
    agent.messages = [{"extra": {"usage": {"input": 0, "output": 0}}}]
    assert agent.estimated_cost() == 0
    agent.messages = [{"extra": {"usage": {"input": 0, "output": None}}}]
    assert agent.estimated_cost() is None
    agent.messages = [{"extra": {"usage": {"input": 0, "output": 5}}}]
    model.config.output_cost_per_mtok = 0
    assert agent.estimated_cost() is None


def test_fixture_identity_tracks_executable_bit_and_symlink(tmp_path):
    from scam.evaluation import _case_identity

    fixture = tmp_path / "fixture"
    fixture.mkdir()
    file = fixture / "data"
    file.write_text("hello")
    link = fixture / "link"
    link.symlink_to("missing-one")
    case = {"task": "task", "check": "true"}
    initial = _case_identity(case, fixture)
    file.chmod(file.stat().st_mode | 0o111)
    executable = _case_identity(case, fixture)
    assert executable != initial
    link.unlink()
    link.symlink_to("missing-two")
    assert _case_identity(case, fixture) != executable
    assert _case_identity({**case, "task": "different"}, fixture) != _case_identity(
        case, fixture
    )
    assert _case_identity({**case, "check": "false"}, fixture) != _case_identity(
        case, fixture
    )
