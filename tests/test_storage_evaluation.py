import os
from pathlib import Path

import pytest

from scam.evaluation import compare_runs, run_suite
from scam.instructions import load_project_instructions
from scam.storage import Storage


def test_storage_private_and_roundtrip(tmp_path):
    storage = Storage(tmp_path / "private" / "db.sqlite")
    session = storage.start_session(tmp_path, "fake")
    storage.save_session(session, "Submitted", {"messages": [{"content": "hello"}]})
    assert storage.get_session(session)["record"]["messages"][0]["content"] == "hello"
    assert storage.list_sessions()[0]["id"] == session
    if os.name == "posix":
        assert storage.path.stat().st_mode & 0o077 == 0
        assert storage.path.parent.stat().st_mode & 0o077 == 0
    run_id = storage.save_evaluation({"cases": []})
    assert storage.get_evaluation(run_id) == {"cases": []}


def test_rejects_insecure_database_directory(tmp_path):
    if os.name != "posix":
        pytest.skip("POSIX permissions")
    directory = tmp_path / "unsafe"
    directory.mkdir(mode=0o755)
    directory.chmod(0o755)
    with pytest.raises(PermissionError):
        Storage(directory / "db")


def test_local_suite_uses_copy_and_requires_check(tmp_path):
    fixture = tmp_path / "fixture"
    fixture.mkdir()
    (fixture / "value.txt").write_text("initial")
    suite = tmp_path / "suite.yml"
    suite.write_text(
        'version: 1\ncases:\n  - id: case1\n    task: edit\n    fixture: fixture\n    check: "grep -q changed value.txt"\n'
    )

    class Agent:
        n_calls = 1
        cost = 0

        def __init__(self, config):
            self.cwd = Path(config["environment"]["cwd"])

        def run(self, task):
            (self.cwd / "value.txt").write_text("changed")
            return {"exit_status": "Submitted"}

    result = run_suite(suite, {"environment": {}, "agent": {}}, agent_factory=Agent)
    assert result["cases"][0]["passed"]
    assert (fixture / "value.txt").read_text() == "initial"
    comparison = compare_runs(result, result)[0]
    assert (comparison["id"], comparison["before"], comparison["after"]) == (
        "case1",
        True,
        True,
    )
    assert comparison["model_calls_before"] == 1


def test_instructions_load_from_ancestors(tmp_path):
    root = tmp_path / "root"
    child = root / "child"
    child.mkdir(parents=True)
    (root / "AGENTS.md").write_text("root instructions")
    (child / "AGENTS.md").write_text("child instructions")
    entries = load_project_instructions(child)
    assert [text for path, text in entries][-2:] == [
        "root instructions",
        "child instructions",
    ]
