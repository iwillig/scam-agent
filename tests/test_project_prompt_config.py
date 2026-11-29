"""Keep the SPB harness metadata aligned with SCAM's native tools."""

from pathlib import Path

import yaml

from scam.agent.builtin_tools import BuiltinTools
from scam.agent.environments import LocalEnvironment
from scam.config import load_config_file


ROOT = Path(__file__).resolve().parents[1]


def test_scam_harness_tool_schemas_match_builtin_tools(tmp_path):
    config = yaml.safe_load((ROOT / ".spb/config.yaml").read_text())
    tools = config["tool_provider_metadata"]["scam_agent"]["tools"]
    metadata = {tool["name"]: tool["parameters"] for tool in tools}
    builtins = BuiltinTools(LocalEnvironment(cwd=str(tmp_path))).tools
    assert metadata == {tool.name: tool.input_schema for tool in builtins}
    assert "scam_agent" in config["support_harness"]
    assert any(target["harness"] == "scam_agent" for target in config["renders"])


def test_scam_project_config_loads_rendered_prompt(tmp_path):
    config = yaml.safe_load((ROOT / "scam.yml").read_text())
    agent_config = config["agents"][config["default_agent"]]
    assert agent_config["prompts"]["system_file"] == (
        ".spb/build/scam_agent/project-assistant.md"
    )
    prompt_path = tmp_path / agent_config["prompts"]["system_file"]
    prompt_path.parent.mkdir(parents=True)
    prompt_path.write_text("Example rendered SCAM prompt.")
    config_path = tmp_path / "scam.yml"
    config_path.write_text(yaml.safe_dump(config))
    project = load_config_file(config_path)
    agent = project["agents"][project["default_agent"]]
    assert agent["agent"]["system_template"] == "Example rendered SCAM prompt."
    assert agent["agent"]["instance_template"] == "{{task}}"
