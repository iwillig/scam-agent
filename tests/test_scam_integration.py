import json
import os
import subprocess
import sys

import pytest
from click.testing import CliRunner

from scam.agent.cli import agent_commands
from scam.config import load_config_file, select_agent


def test_config_paths_and_selection(tmp_path):
    (tmp_path / "prompt.txt").write_text("Complete {{ task }}")
    config = tmp_path / "scam.yml"
    config.write_text("""version: 1
default_agent: coding
agents:
  coding:
    model: {model_name: example, protocol: native}
    prompts: {system_file: prompt.txt}
    tools: {read: {}, bash: {}}
""")
    name, agent = select_agent(load_config_file(config))
    assert name == "coding"
    assert agent["agent"]["system_template"] == "Complete {{ task }}"
    assert agent["agent"]["system_prompt_name"] == "file: prompt.txt"
    assert agent["tools"] == {"read": {}, "bash": {}}
    agent["model"]["model_name"] = "changed"
    assert select_agent(load_config_file(config))[1]["model"]["model_name"] == "example"


def test_rejects_unsupported_tools(tmp_path):
    config = tmp_path / "scam.yml"
    config.write_text(
        "version: 1\nagents:\n  x:\n    model: {protocol: native}\n    tools: {github: {}}\n"
    )
    with pytest.raises(ValueError, match="invalid tool"):
        load_config_file(config)


def test_cli_requires_selected_agent(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    result = CliRunner().invoke(agent_commands, ["run", "--task", "test"])
    assert result.exit_code != 0
    assert "Select an agent" in result.output


def test_cli_fake_model_trajectory(tmp_path):
    (tmp_path / "fake_backend.py").write_text("""
from types import SimpleNamespace
class Model:
    config = SimpleNamespace(protocol="native")
    def __init__(self, **kwargs): pass
    def reset(self): pass
    def get_template_vars(self): return {}
    def format_message(self, **kwargs): return kwargs
    def serialize(self): return {}
    def query(self, messages):
        return {"role": "assistant", "content": "finished", "extra": {"native_final": True}}
""")
    config = tmp_path / "scam.yml"
    config.write_text(
        "version: 1\ndefault_agent: test\nagents:\n  test:\n    model: {model_class: fake_backend.Model}\n"
    )
    trajectory = tmp_path / "record.json"
    env = os.environ | {"PYTHONPATH": str(tmp_path) + os.pathsep + os.getcwd()}
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "scam",
            "--config",
            str(config),
            "run",
            "--no-live",
            "--task",
            "test",
            "--output",
            str(trajectory),
        ],
        env=env,
        text=True,
        capture_output=True,
    )
    assert result.returncode == 0, result.stderr
    assert "finished" in result.stdout
    record = json.loads(trajectory.read_text())
    assert record["scam_record"]["version"] == 1
    assert record["scam_record"]["outcome"] == "Submitted"
    assert record["scam_record"]["model_calls"] == 1
    assert record["scam_record"]["usage"]["input"] is None
    assert record["scam_record"]["estimated_cost"] is None
