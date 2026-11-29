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


def test_scam_project_config_resolves_named_prompt():
    from scam.system_prompts import resolve_system_prompt

    project = load_config_file(ROOT / "scam.yml")
    agent = project["agents"][project["default_agent"]]["agent"]
    assert agent["system_prompt_ref"] == "project-assistant"
    assert agent["instance_template"] == "{{task}}"
    prompt = resolve_system_prompt(
        agent["system_prompt_root"], agent["system_prompt_ref"], "native"
    )
    assert prompt.catalog_name == "project-assistant"
    assert "running in scam_agent" in prompt.content
    assert "old_text" in prompt.content
