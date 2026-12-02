"""Run trusted local task suites in disposable fixture copies."""

import copy
import hashlib
import json
import os
import stat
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


def _case_identity(case, workspace, *, include_symlinks=False):
    """Hash the copied fixture without following symlinks."""
    entries = []

    def visit(directory):
        for path in sorted(directory.iterdir(), key=lambda item: item.name):
            info = path.lstat()
            name = path.relative_to(workspace).as_posix()
            if stat.S_ISLNK(info.st_mode):
                entries.append([name, "symlink", os.readlink(path)])
            elif stat.S_ISDIR(info.st_mode):
                entries.append([name, "directory"])
                visit(path)
            elif stat.S_ISREG(info.st_mode):
                entries.append(
                    [
                        name,
                        "file",
                        bool(info.st_mode & 0o111),
                        hashlib.sha256(path.read_bytes()).hexdigest(),
                    ]
                )
            else:
                raise ValueError(f"Unsupported fixture entry: {name}")

    visit(workspace)
    data = {
        "version": 1,
        "task": case["task"],
        "check": case["check"],
        "entries": entries,
    }
    identity = hashlib.sha256(
        json.dumps(data, sort_keys=True, ensure_ascii=True).encode()
    ).hexdigest()
    if include_symlinks:
        return identity, any(entry[1] == "symlink" for entry in entries)
    return identity


def run_suite(
    path,
    config,
    *,
    check_timeout=30,
    step_limit=20,
    wall_time_limit=300,
    agent_factory=build_agent,
):
    import shutil

    for name, value in (
        ("check_timeout", check_timeout),
        ("step_limit", step_limit),
        ("wall_time_limit", wall_time_limit),
    ):
        if type(value) is not int or value <= 0:
            raise ValueError(f"{name} must be a positive integer")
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
        identity = None
        has_symlinks = None
        limits = None
        agent = None
        setup_complete = False
        status, passed, detail, check_code = "Error", False, "", None
        try:
            with tempfile.TemporaryDirectory(prefix="scam-eval-") as temp:
                workspace = Path(temp) / "workspace"
                shutil.copytree(base / case["fixture"], workspace, symlinks=True)
                identity, has_symlinks = _case_identity(
                    case, workspace, include_symlinks=True
                )
                options = copy.deepcopy(config)
                options["environment"] = {
                    "environment_class": "local",
                    "cwd": str(workspace),
                    "timeout": 30,
                }
                agent_config = options.setdefault("agent", {})
                agent_config["output_path"] = None
                for key, limit in (
                    ("step_limit", step_limit),
                    ("wall_time_limit_seconds", wall_time_limit),
                ):
                    configured = agent_config.get(key, 0)
                    agent_config[key] = (
                        min(configured, limit) if configured > 0 else limit
                    )
                limits = {
                    "step_limit": agent_config["step_limit"],
                    "wall_time_limit_seconds": agent_config["wall_time_limit_seconds"],
                    "check_timeout": check_timeout,
                }
                agent = agent_factory(options)
                if frozen_prompt is not None:
                    agent.frozen_system_prompt = frozen_prompt
                setup_complete = True
                outcome = agent.run(case["task"])
                status = outcome.get("exit_status", "Unknown")
                result = _run(case["check"], str(workspace), None, check_timeout)
                passed = status == "Submitted" and result.returncode == 0
                detail = result.stdout
                check_code = result.returncode
        except Exception as exc:
            if not setup_complete:
                agent = None
            status, passed, detail, check_code = "Error", False, str(exc)[:50000], None
        estimate = getattr(agent, "estimated_cost", None)
        results.append(
            {
                "id": case["id"],
                "case_identity": identity,
                "fixture_has_symlinks": has_symlinks,
                "limits": limits,
                "status": status,
                "passed": passed,
                "check_returncode": check_code,
                "check_output": detail,
                "model_calls": getattr(agent, "n_calls", None),
                "estimated_cost": estimate() if callable(estimate) else None,
                "cost_policy": 1,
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


def _limit_warnings(left, right):
    warnings = []
    for key in ("step_limit", "wall_time_limit_seconds", "check_timeout"):
        a = (left or {}).get(key)
        b = (right or {}).get(key)
        if a is None or b is None:
            warnings.append(f"{key} is unknown in one or both runs.")
        elif a != b:
            warnings.append(f"{key} differs between runs.")
    return warnings


def _symlink_warning(left, right):
    if left is True or right is True:
        return (
            "Fixture contains symlinks; target contents are not included in identity."
        )
    if left is not False or right is not False:
        return "Fixture symlink status is unknown in one or both runs."
    return None


def compare_runs(before, after):
    left = {c["id"]: c for c in before["cases"]}
    right = {c["id"]: c for c in after["cases"]}
    return [
        {
            "id": name,
            "case_identity_warning": (
                "Case identity is missing from one or both runs."
                if not left.get(name, {}).get("case_identity")
                or not right.get(name, {}).get("case_identity")
                else "Case identity differs between runs."
                if left[name]["case_identity"] != right[name]["case_identity"]
                else None
            ),
            "limits_before": left.get(name, {}).get("limits"),
            "limits_after": right.get(name, {}).get("limits"),
            "limit_warnings": _limit_warnings(
                left.get(name, {}).get("limits"), right.get(name, {}).get("limits")
            ),
            "symlink_warning": _symlink_warning(
                left.get(name, {}).get("fixture_has_symlinks"),
                right.get(name, {}).get("fixture_has_symlinks"),
            ),
            "before": left.get(name, {}).get("passed"),
            "after": right.get(name, {}).get("passed"),
            "model_calls_before": left.get(name, {}).get("model_calls"),
            "model_calls_after": right.get(name, {}).get("model_calls"),
            "estimated_cost_before": left[name].get("estimated_cost")
            if left.get(name, {}).get("cost_policy") == 1
            else None,
            "estimated_cost_after": right[name].get("estimated_cost")
            if right.get(name, {}).get("cost_policy") == 1
            else None,
            "cost_warning": "Cost is unknown for one or both runs."
            if left.get(name, {}).get("cost_policy") != 1
            or right.get(name, {}).get("cost_policy") != 1
            or left.get(name, {}).get("estimated_cost") is None
            or right.get(name, {}).get("estimated_cost") is None
            else None,
            "prompt_before": left.get(name, {}).get("prompt_provenance"),
            "prompt_after": right.get(name, {}).get("prompt_provenance"),
            "provenance_warnings": _provenance_warnings(
                left.get(name, {}).get("prompt_provenance"),
                right.get(name, {}).get("prompt_provenance"),
            ),
        }
        for name in sorted(left.keys() | right.keys())
    ]
