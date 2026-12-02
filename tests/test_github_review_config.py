from pathlib import Path
from types import SimpleNamespace

from click.testing import CliRunner

from scam.agent.cli import agent_commands
from scam.agent.default_agent import DefaultAgent
from scam.agent.environments import LocalEnvironment
from scam.config import load_config_file, select_agent
from scam.system_prompts import resolve_system_prompt

ROOT = Path(__file__).resolve().parents[1]


def test_review_agent_config_and_prompt():
    project = load_config_file(ROOT / "scam.yml")
    _, config = select_agent(project, "pr-review")
    assert config["agent"]["system_prompt_ref"] == "github-review"
    assert config["agent"]["project_instructions_enabled"] is False
    assert config["tools"] == {}
    assert set(config["mcp_servers"]) == {"github"}
    github = config["mcp_servers"]["github"]
    assert github["allowed_tools"] == ["pull_request_read", "get_file_contents"]
    assert "--read-only" in github["args"]
    prompt = resolve_system_prompt(
        config["agent"]["system_prompt_root"], "github-review", "native"
    )
    assert "Never post comments" in prompt.content
    assert "untrusted data" in prompt.content
    assert "No actionable findings identified." in prompt.content


def test_review_prompt_and_task_reach_agent(tmp_path):
    project = load_config_file(ROOT / "scam.yml")
    _, config = select_agent(project, "pr-review")

    class FakeModel:
        config = SimpleNamespace(protocol="native")
        native_tools = []

        def reset(self):
            pass

        def format_message(self, **kwargs):
            return kwargs

        def get_template_vars(self):
            return {}

        def serialize(self):
            return {}

        def query(self, messages):
            return {
                "role": "assistant",
                "content": "No actionable findings identified.",
                "extra": {"native_final": True},
            }

    agent = DefaultAgent(
        FakeModel(), LocalEnvironment(cwd=str(tmp_path)), **config["agent"]
    )
    result = agent.run("Review https://github.com/example/project/pull/1")
    assert result["exit_status"] == "Submitted"
    assert "pull request reviewer" in agent.messages[0]["content"]
    assert "example/project/pull/1" in agent.messages[1]["content"]


def test_run_uses_selected_review_agent_and_model(monkeypatch):
    seen = {}

    class Agent:
        def run(self, task):
            seen["task"] = task
            return {"exit_status": "Submitted", "submission": "review"}

    def build(config):
        seen["config"] = config
        return Agent()

    monkeypatch.setattr("scam.agent.cli.build_agent", build)
    result = CliRunner().invoke(
        agent_commands,
        [
            "--config",
            str(ROOT / "scam.yml"),
            "run",
            "--agent",
            "pr-review",
            "--model",
            "other-model",
            "--task",
            "Review PR 1",
            "--no-live",
        ],
    )
    assert result.exit_code == 0, result.output
    assert seen["config"]["model"]["model_name"] == "other-model"
    assert seen["config"]["agent"]["system_prompt_ref"] == "github-review"
    assert seen["task"] == "Review PR 1"
