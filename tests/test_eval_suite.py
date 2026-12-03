"""Offline verification of the checked-in example evaluation suite."""

import shutil
import subprocess
import tempfile
from pathlib import Path

from scam.evaluation import load_suite

SUITE = Path(__file__).parent.parent / "evals" / "coding-basics.yml"


def solve(workspace: Path, case_id: str) -> None:
    """Apply the intended solution for one suite case."""
    if case_id == "create-file":
        (workspace / "result.txt").write_text("hello\n")
    elif case_id == "fix-bug":
        (workspace / "tiny_module.py").write_text(
            '"""A tiny arithmetic helper used by the SCAM evaluation fixture."""\n'
            "\n"
            "\n"
            "def add(a, b):\n"
            "    return a + b\n"
        )
    elif case_id == "config-edit":
        (workspace / "app.conf").write_text(
            "# Application settings used by the SCAM evaluation fixture.\n"
            "retries = 5\n"
            "timeout = 30\n"
        )
    elif case_id == "add-function":
        with (workspace / "greet.py").open("a") as handle:
            handle.write('\n\ndef farewell(name):\n    return f"Goodbye, {name}!"\n')
    else:  # pragma: no cover - guards against suite changes without solvers
        raise AssertionError(f"No solver for case {case_id}")


def test_example_suite_loads_with_expected_cases():
    suite, base = load_suite(SUITE)
    assert suite["version"] == 1
    assert [case["id"] for case in suite["cases"]] == [
        "create-file",
        "fix-bug",
        "config-edit",
        "add-function",
    ]
    for case in suite["cases"]:
        assert (base / case["fixture"]).is_dir()


def test_every_case_check_fails_before_and_passes_after_the_solution():
    suite, base = load_suite(SUITE)
    for case in suite["cases"]:
        with tempfile.TemporaryDirectory() as temp:
            workspace = Path(temp) / "workspace"
            shutil.copytree(base / case["fixture"], workspace)
            before = subprocess.run(
                case["check"],
                shell=True,
                cwd=workspace,
                capture_output=True,
                text=True,
            )
            solve(workspace, case["id"])
            after = subprocess.run(
                case["check"],
                shell=True,
                cwd=workspace,
                capture_output=True,
                text=True,
            )
        assert before.returncode != 0, f"{case['id']} check passed without a solution"
        assert after.returncode == 0, (
            f"{case['id']} check failed after the solution: {after.stdout} {after.stderr}"
        )
