"""Exercise evaluation prompt provenance with the installed SPB resolver."""

import hashlib
from types import SimpleNamespace

import pytest
import yaml
from spb.manifest import build_manifest
from spb.rendering import render_prompt

from scam.agent.default_agent import DefaultAgent
from scam.agent.environments import LocalEnvironment
from scam.evaluation import compare_runs, run_suite
from scam.prompt_provenance import comparison_system_text


def _project(tmp_path):
    spb = tmp_path / ".spb"
    (spb / "prompts").mkdir(parents=True)
    (spb / "config.yaml").write_text(
        "version: 1\nsupport_harness: [scam_agent]\n"
        "tool_provider_metadata: {scam_agent: {tools: []}}\n"
        "prompts:\n"
        "  live: {kind: source, prompt: .spb/prompts/p.md, harness: scam_agent}\n"
        "  release: {kind: artifact, prompt: .spb/artifact.md, "
        "manifest: .spb/artifact.yaml}\n"
    )
    prompt = spb / "prompts/p.md"
    prompt.write_text(
        "---\nname: Demo\nversion: 1.0.0\nskills: []\n---\nOriginal {{ literal }}.\n"
    )
    rendered = render_prompt(tmp_path, prompt, harness="scam_agent")
    (spb / "artifact.md").write_text(rendered.content)
    (spb / "artifact.yaml").write_text(
        yaml.safe_dump(build_manifest(prompt, "scam_agent", rendered))
    )
    for name in ("first", "second"):
        fixture = tmp_path / name
        fixture.mkdir()
        (fixture / "AGENTS.md").write_text(f"{name} instruction")
    suite = tmp_path / "suite.yaml"
    suite.write_text("""version: 1
cases:
  - {id: one, task: first, fixture: first, check: 'true'}
  - {id: two, task: second, fixture: second, check: 'true'}
""")
    return spb, prompt, suite


class FakeModel:
    config = SimpleNamespace(protocol="native", model_name="fake")

    def __init__(self, callback=None):
        self.callback = callback

    def reset(self):
        pass

    def get_template_vars(self):
        return {}

    def format_message(self, **kwargs):
        return kwargs

    def serialize(self):
        return {}

    def query(self, messages):
        if self.callback:
            self.callback()
        return {"role": "assistant", "content": "done", "extra": {"native_final": True}}


def _config(root, reference):
    return {
        "agent": {
            "system_prompt_ref": reference,
            "system_prompt_root": str(root),
            "project_instructions_enabled": True,
            "instance_template": "{{ task }}",
        },
        "model": {"protocol": "native"},
    }


def _factory(callback=None):
    def make(options):
        settings = dict(options["environment"])
        settings.pop("environment_class")
        env = LocalEnvironment(**settings)
        return DefaultAgent(FakeModel(callback), env, **options["agent"])

    return make


def test_live_suite_freezes_prompt_but_uses_each_fixture_instructions(tmp_path):
    _, prompt, suite = _project(tmp_path)

    def change_source():
        prompt.write_text(
            "---\nname: Demo\nversion: 1.0.0\nskills: []\n---\nChanged.\n"
        )

    result = run_suite(
        suite, _config(tmp_path, "live"), agent_factory=_factory(change_source)
    )
    one, two = result["cases"]
    assert one["passed"] and two["passed"]
    first, second = one["messages"][0]["content"], two["messages"][0]["content"]
    assert "Original" in first and "Original" in second
    assert "Changed." not in second
    assert "first instruction" in first and "second instruction" in second
    for case in (one, two):
        text = case["messages"][0]["content"]
        assert (
            case["prompt_provenance"]["system_sha256"]
            == hashlib.sha256(text.encode()).hexdigest()
        )
    assert (
        one["prompt_provenance"]["prompt_sha256"]
        == two["prompt_provenance"]["prompt_sha256"]
    )
    assert (
        one["prompt_provenance"]["system_sha256"]
        != two["prompt_provenance"]["system_sha256"]
    )


def test_same_fixture_has_matching_normalized_hash_across_workspaces(tmp_path):
    _, _, suite = _project(tmp_path)
    first = run_suite(suite, _config(tmp_path, "live"), agent_factory=_factory())
    second = run_suite(suite, _config(tmp_path, "live"), agent_factory=_factory())
    for before, after, comparison in zip(
        first["cases"], second["cases"], compare_runs(first, second), strict=True
    ):
        left, right = before["prompt_provenance"], after["prompt_provenance"]
        assert left["system_sha256"] != right["system_sha256"]
        assert left["system_comparison_sha256"] == right["system_comparison_sha256"]
        assert (
            "system_sha256 differs between runs." in comparison["provenance_warnings"]
        )
        assert any(
            "normalized system hashes match" in x
            for x in comparison["provenance_warnings"]
        )
    (tmp_path / "first/AGENTS.md").write_text("different instruction")
    changed = run_suite(suite, _config(tmp_path, "live"), agent_factory=_factory())
    assert (
        first["cases"][0]["prompt_provenance"]["system_comparison_sha256"]
        != (changed["cases"][0]["prompt_provenance"]["system_comparison_sha256"])
    )


def test_normalization_does_not_rewrite_prompt_text_or_external_headers(tmp_path):
    root = tmp_path / "workspace"
    root.mkdir()
    outside = tmp_path / "AGENTS.md"
    agent = SimpleNamespace(
        env=SimpleNamespace(config=SimpleNamespace(cwd=str(root))),
        project_instructions=[
            (str(root / "AGENTS.md"), f"contains {root}"),
            (str(outside), "outside"),
        ],
    )
    result = comparison_system_text(agent, f"prompt contains {root}")
    assert f"prompt contains {root}" in result
    assert f"contains {root}" in result
    assert f"Project instructions ({outside})" in result
    assert "Project instructions (<workspace>/AGENTS.md)" in result


def test_verified_artifact_suite_and_tamper_fail_before_agent_creation(tmp_path):
    spb, _, suite = _project(tmp_path)
    result = run_suite(suite, _config(tmp_path, "release"), agent_factory=_factory())
    assert all(case["passed"] for case in result["cases"])
    assert all(
        case["prompt_provenance"]["mode"] == "artifact" for case in result["cases"]
    )
    (spb / "artifact.md").write_text("tampered")
    created = []
    with pytest.raises(ValueError, match="hash mismatch"):
        run_suite(
            suite,
            _config(tmp_path, "release"),
            agent_factory=lambda _: created.append(True),
        )
    assert created == []


def test_comparisons_warn_for_old_and_different_model_and_tools():
    def record(provenance):
        return {
            "cases": [{"id": "one", "passed": True, "prompt_provenance": provenance}]
        }

    before = {
        "reference": "live",
        "mode": "source",
        "prompt_sha256": "original",
        "model": "a",
        "protocol": "native",
        "builtin_tools": ["read"],
        "mcp_tools": [],
        "tool_schema_sha256": "one",
    }
    after = before | {
        "reference": "release",
        "mode": "artifact",
        "prompt_sha256": "changed",
        "model": "b",
        "builtin_tools": ["read", "bash"],
        "tool_schema_sha256": "two",
    }
    result = compare_runs(record(before), record(after))[0]
    assert "reference differs between runs." in result["provenance_warnings"]
    assert "mode differs between runs." in result["provenance_warnings"]
    assert "prompt_sha256 differs between runs." in result["provenance_warnings"]
    assert "model differs between runs." in result["provenance_warnings"]
    assert "builtin_tools differs between runs." in result["provenance_warnings"]
    assert "tool_schema_sha256 differs between runs." in result["provenance_warnings"]
    assert any("unknown" in warning for warning in result["provenance_warnings"])
    old = compare_runs(record(None), record(after))[0]
    assert "missing" in old["provenance_warnings"][0]
