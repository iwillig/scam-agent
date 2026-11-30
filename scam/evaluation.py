"""Run trusted local task suites in disposable fixture copies."""

import copy
import subprocess
import tempfile
from pathlib import Path

import yaml

from scam.agent.environments import _run
from scam.agent_config import build_agent


def load_suite(path):
    path = Path(path).resolve()
    suite = yaml.safe_load(path.read_text(encoding="utf-8"))
    if (
        not isinstance(suite, dict)
        or set(suite) != {"version", "cases"}
        or suite["version"] != 1
    ):
        raise ValueError("Suite must contain version: 1 and cases")
    cases = suite["cases"]
    if not isinstance(cases, list) or not cases:
        raise ValueError("cases must be a nonempty list")
    seen = set()
    for case in cases:
        if not isinstance(case, dict) or set(case) != {
            "id",
            "task",
            "fixture",
            "check",
        }:
            raise ValueError("Each case must contain id, task, fixture and check")
        if not all(isinstance(v, str) and v.strip() for v in case.values()):
            raise ValueError("Case fields must be nonempty strings")
        if case["id"] in seen:
            raise ValueError("Case ids must be unique")
        seen.add(case["id"])
        if not (path.parent / case["fixture"]).is_dir():
            raise ValueError(f"Fixture directory not found: {case['fixture']}")
    return suite, path.parent


def run_suite(path, config, *, check_timeout=30, agent_factory=build_agent):
    import shutil

    suite, base = load_suite(path)
    agent_options = config.get("agent", {})
    frozen_prompt = None
    if agent_options.get("system_prompt_ref"):
        from scam.system_prompts import resolve_system_prompt

        frozen_prompt = resolve_system_prompt(
            agent_options.get("system_prompt_root"),
            agent_options["system_prompt_ref"],
            config.get("model", {}).get("protocol", "shell"),
        )
    results = []
    for case in suite["cases"]:
        with tempfile.TemporaryDirectory(prefix="scam-eval-") as temp:
            workspace = Path(temp) / "workspace"
            shutil.copytree(base / case["fixture"], workspace, symlinks=True)
            options = copy.deepcopy(config)
            options["environment"] = {
                "environment_class": "local",
                "cwd": str(workspace),
                "timeout": 30,
            }
            options.setdefault("agent", {})["output_path"] = None
            agent = agent_factory(options)
            if frozen_prompt is not None:
                agent.frozen_system_prompt = frozen_prompt
            try:
                outcome = agent.run(case["task"])
                status = outcome.get("exit_status", "Unknown")
                result = _run(case["check"], str(workspace), None, check_timeout)
                passed = status == "Submitted" and result.returncode == 0
                detail = result.stdout
                check_code = result.returncode
            except (Exception, subprocess.TimeoutExpired) as exc:
                status, passed, detail, check_code = "Error", False, str(exc), None
            results.append(
                {
                    "id": case["id"],
                    "status": status,
                    "passed": passed,
                    "check_returncode": check_code,
                    "check_output": detail,
                    "model_calls": getattr(agent, "n_calls", None),
                    "estimated_cost": getattr(agent, "cost", None),
                    "messages": getattr(agent, "messages", []),
                    "prompt_provenance": getattr(agent, "prompt_provenance", None),
                }
            )
    return {"version": 1, "suite": str(Path(path).resolve()), "cases": results}


def _provenance_warnings(left, right):
    if not left or not right:
        return ["Prompt provenance is missing from one or both runs."]
    fields = (
        "reference",
        "mode",
        "prompt_name",
        "prompt_version",
        "prompt_sha256",
        "system_sha256",
        "model",
        "protocol",
        "scam_version",
        "spb_version",
        "builtin_tools",
        "mcp_tools",
        "tool_schema_sha256",
    )
    warnings = []
    for field in fields:
        if left.get(field) is None or right.get(field) is None:
            warnings.append(f"{field} is unknown in one or both runs.")
        elif left[field] != right[field]:
            warnings.append(f"{field} differs between runs.")
    if (
        left.get("system_sha256") is not None
        and right.get("system_sha256") is not None
        and left["system_sha256"] != right["system_sha256"]
        and left.get("system_comparison_scheme") == "workspace-instruction-headers-v1"
        and right.get("system_comparison_scheme") == "workspace-instruction-headers-v1"
        and left.get("system_comparison_sha256") is not None
        and left["system_comparison_sha256"] == right.get("system_comparison_sha256")
    ):
        warnings.append(
            "Workspace-normalized system hashes match; exact system messages still differ."
        )
    return warnings


def compare_runs(before, after):
    left = {c["id"]: c for c in before["cases"]}
    right = {c["id"]: c for c in after["cases"]}
    return [
        {
            "id": name,
            "before": left.get(name, {}).get("passed"),
            "after": right.get(name, {}).get("passed"),
            "model_calls_before": left.get(name, {}).get("model_calls"),
            "model_calls_after": right.get(name, {}).get("model_calls"),
            "estimated_cost_before": left.get(name, {}).get("estimated_cost"),
            "estimated_cost_after": right.get(name, {}).get("estimated_cost"),
            "prompt_before": left.get(name, {}).get("prompt_provenance"),
            "prompt_after": right.get(name, {}).get("prompt_provenance"),
            "provenance_warnings": _provenance_warnings(
                left.get(name, {}).get("prompt_provenance"),
                right.get(name, {}).get("prompt_provenance"),
            ),
        }
        for name in sorted(left.keys() | right.keys())
    ]
