import json
import os
import shlex
import sys
import time
from pathlib import Path

import pytest
from click.testing import CliRunner

from scam.agent.cli import agent_commands
from scam.agent.environments import _run
from scam.evaluation import compare_runs, run_suite
from scam.storage import Storage


class FakeAgent:
    messages = []
    n_calls = 1

    def run(self, task):
        return {"exit_status": "Submitted"}


@pytest.mark.skipif(os.name != "posix", reason="POSIX process groups")
@pytest.mark.parametrize("redirect", [True, False])
def test_background_child_stops_when_shell_exits(tmp_path, redirect):
    marker = tmp_path / "marker"
    ready = tmp_path / "ready"
    script = (
        "import pathlib,time; "
        f"pathlib.Path({str(ready)!r}).touch(); time.sleep(0.8); "
        f"pathlib.Path({str(marker)!r}).touch()"
    )
    command = f"{shlex.quote(sys.executable)} -c {shlex.quote(script)}"
    if redirect:
        command += " >/dev/null 2>&1"
    command += f" & while [ ! -f {shlex.quote(str(ready))} ]; do sleep 0.01; done"
    result = _run(command, str(tmp_path), None, 3)
    assert result.returncode == 0
    time.sleep(1)
    assert not marker.exists()


def test_limits_and_symlink_comparison(tmp_path):
    fixture = tmp_path / "fixture"
    fixture.mkdir()
    target = tmp_path / "external"
    target.write_text("one")
    (fixture / "link").symlink_to(target)
    suite = tmp_path / "suite.yml"
    suite.write_text(
        "version: 1\ncases:\n  - {id: x, task: t, fixture: fixture, check: 'grep -q one link'}\n"
    )
    first = run_suite(suite, {}, step_limit=1, agent_factory=lambda _: FakeAgent())
    target.write_text("two")
    second = run_suite(suite, {}, step_limit=20, agent_factory=lambda _: FakeAgent())
    comparison = compare_runs(first, second)[0]
    assert first["cases"][0]["passed"] and not second["cases"][0]["passed"]
    assert comparison["case_identity_warning"] is None
    assert "symlinks" in comparison["symlink_warning"]
    assert comparison["limits_before"]["step_limit"] == 1
    assert comparison["limits_after"]["step_limit"] == 20
    assert comparison["limit_warnings"] == ["step_limit differs between runs."]
    old = {"cases": [{"id": "x", "passed": True}]}
    comparison = compare_runs(old, second)[0]
    assert len(comparison["limit_warnings"]) == 3
    assert "symlinks" in comparison["symlink_warning"]
    assert "unknown" in compare_runs(old, old)[0]["symlink_warning"]


@pytest.mark.parametrize(
    "field", ["step_limit", "wall_time_limit_seconds", "check_timeout"]
)
def test_compare_limits(field):
    limits = {"step_limit": 1, "wall_time_limit_seconds": 2, "check_timeout": 3}
    case = {"id": "x", "limits": limits, "fixture_has_symlinks": False}
    other = {**case, "limits": {**limits, field: 42}}
    comparison = compare_runs({"cases": [case]}, {"cases": [other]})[0]
    assert comparison["limit_warnings"] == [f"{field} differs between runs."]
    assert comparison["symlink_warning"] is None
    assert not compare_runs({"cases": [case]}, {"cases": [case]})[0]["limit_warnings"]


@pytest.mark.parametrize("failure", ["copy", "identity", "factory"])
def test_setup_failure_preserves_other_cases(tmp_path, monkeypatch, failure):
    import shutil

    import scam.evaluation as evaluation

    for name in ("one", "two", "three"):
        (tmp_path / name).mkdir()
    suite = tmp_path / "suite.yml"
    suite.write_text(
        "version: 1\ncases:\n"
        + "".join(
            f"  - {{id: {name}, task: t, fixture: {name}, check: 'true'}}\n"
            for name in ("one", "two", "three")
        )
    )
    original_copy = shutil.copytree
    original_identity = evaluation._case_identity
    count = 0

    def copy(src, dst, **kwargs):
        if failure == "copy" and Path(src).name == "two":
            raise OSError("copy failed")
        return original_copy(src, dst, **kwargs)

    def identity(case, workspace, **kwargs):
        if failure == "identity" and case["id"] == "two":
            raise ValueError("identity failed")
        return original_identity(case, workspace, **kwargs)

    def factory(config):
        nonlocal count
        count += 1
        if failure == "factory" and count == 2:
            raise ValueError("factory failed")
        return FakeAgent()

    monkeypatch.setattr(shutil, "copytree", copy)
    monkeypatch.setattr(evaluation, "_case_identity", identity)
    results = run_suite(suite, {}, agent_factory=factory)["cases"]
    assert [case["status"] for case in results] == ["Submitted", "Error", "Submitted"]
    assert results[1]["check_returncode"] is None
    assert results[1]["model_calls"] is None
    assert failure in results[1]["check_output"]


def test_cli_saves_setup_failure(tmp_path, monkeypatch):
    import scam.evaluation as evaluation

    (tmp_path / "fixture").mkdir()
    suite = tmp_path / "suite.yml"
    suite.write_text(
        "version: 1\ncases:\n  - {id: x, task: t, fixture: fixture, check: 'true'}\n"
    )
    config = tmp_path / "scam.yml"
    config.write_text(
        "version: 1\ndefault_agent: x\nagents:\n  x:\n    model: {model_name: fake}\n"
    )
    storage = Storage(tmp_path / "private" / "db")
    monkeypatch.setattr("scam.storage.Storage", lambda: storage)
    original = evaluation.run_suite

    def failing_factory(config):
        raise ValueError("setup failed")

    monkeypatch.setattr(
        evaluation,
        "run_suite",
        lambda *a, **kw: original(*a, **kw, agent_factory=failing_factory),
    )
    result = CliRunner().invoke(
        agent_commands, ["--config", str(config), "eval", "run", str(suite)]
    )
    assert result.exit_code == 1, result.output
    record = json.loads(result.output)
    assert storage.get_evaluation(record["run_id"])["cases"][0]["status"] == "Error"


def test_fixture_symlink_metadata_without_following_links(tmp_path):
    from scam.evaluation import _case_identity

    fixture = tmp_path / "fixture"
    fixture.mkdir()
    (fixture / "file").write_text("data")
    case = {"task": "t", "check": "true"}
    plain, links = _case_identity(case, fixture, include_symlinks=True)
    assert links is False
    (fixture / "internal").symlink_to("file")
    (fixture / "dangling").symlink_to(tmp_path / "missing")
    linked, links = _case_identity(case, fixture, include_symlinks=True)
    assert links is True
    assert linked != plain
    (fixture / "dangling").unlink()
    (fixture / "dangling").symlink_to(tmp_path / "another-missing")
    assert _case_identity(case, fixture, include_symlinks=True)[0] != linked


def test_partial_limits_and_missing_case_are_unknown():
    case = {"id": "x", "limits": {"step_limit": 3}, "fixture_has_symlinks": False}
    result = compare_runs({"cases": [case]}, {"cases": []})[0]
    assert len(result["limit_warnings"]) == 3
    assert "unknown" in result["symlink_warning"]
    assert result["limits_after"] is None
