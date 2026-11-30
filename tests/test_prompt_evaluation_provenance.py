from types import SimpleNamespace

from scam.evaluation import compare_runs, run_suite


def test_suite_freezes_prompt_once_and_records_each_case(tmp_path, monkeypatch):
    (tmp_path / "fixture").mkdir()
    suite = tmp_path / "suite.yml"
    suite.write_text("""version: 1
cases:
  - {id: one, task: first, fixture: fixture, check: 'true'}
  - {id: two, task: second, fixture: fixture, check: 'true'}
""")
    resolutions = []

    def resolve(*args):
        resolutions.append(args)
        return SimpleNamespace(content="frozen")

    monkeypatch.setattr("scam.system_prompts.resolve_system_prompt", resolve)
    seen = []

    class FakeAgent:
        frozen_system_prompt: SimpleNamespace
        messages = []
        n_calls = 0
        cost = 0
        prompt_provenance = {"system_sha256": "example"}

        def run(self, task):
            seen.append(self.frozen_system_prompt.content)
            return {"exit_status": "Submitted"}

    config = {
        "agent": {"system_prompt_ref": "live", "system_prompt_root": str(tmp_path)},
        "model": {"protocol": "native"},
    }
    result = run_suite(suite, config, agent_factory=lambda _: FakeAgent())
    assert len(resolutions) == 1
    assert seen == ["frozen", "frozen"]
    assert all(
        case["prompt_provenance"]["system_sha256"] == "example"
        for case in result["cases"]
    )


def test_compare_reports_changed_and_missing_provenance():
    def record(provenance):
        return {
            "cases": [{"id": "one", "passed": True, "prompt_provenance": provenance}]
        }

    left = {"reference": "first", "mode": "source", "system_sha256": "a"}
    right = {"reference": "second", "mode": "source", "system_sha256": "b"}
    comparison = compare_runs(record(left), record(right))[0]
    assert "reference differs between runs." in comparison["provenance_warnings"]
    assert "system_sha256 differs between runs." in comparison["provenance_warnings"]
    missing = compare_runs(record(None), record(right))[0]
    assert "missing" in missing["provenance_warnings"][0]
