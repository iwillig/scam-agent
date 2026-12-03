"""The lean coding-bench agent used for comparable evaluation runs."""

from pathlib import Path

from scam.config import load_config_file, select_agent

ROOT = Path(__file__).resolve().parents[1]


def test_coding_bench_agent_is_lean():
    project = load_config_file(ROOT / "scam.yml")
    _, config = select_agent(project, "coding-bench")
    agent = config["agent"]
    assert agent["step_limit"] == 20
    assert agent["wall_time_limit_seconds"] == 300
    # No named prompt and no project instructions: the default inline prompt.
    assert "system_prompt_ref" not in agent
    assert "system_prompt" not in config
    assert config["model"]["model_name"] == "hf-glm-5.3-flash"
    assert config["model"]["api_key_env"] == "HF_TOKEN"
    assert config["model"]["protocol"] == "native"
    assert set(config["tools"]) == {"read", "edit", "bash"}
    # The explicit {enabled: false} override drops the shared symbolic
    # server during config load, so this agent runs without MCP tools.
    assert "mcp_servers" not in config


def test_default_agent_keeps_symbolic_enabled():
    project = load_config_file(ROOT / "scam.yml")
    _, config = select_agent(project, "hf-glm")
    assert "symbolic" in config["mcp_servers"]
    assert config["agent"]["step_limit"] == 10000


def test_glm_agents_configure_token_prices():
    project = load_config_file(ROOT / "scam.yml")
    for name in ("hf-glm", "coding-bench", "pr-review"):
        _, config = select_agent(project, name)
        assert config["model"]["input_cost_per_mtok"] == 0.15, name
        assert config["model"]["output_cost_per_mtok"] == 0.5, name
