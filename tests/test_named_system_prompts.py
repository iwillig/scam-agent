from types import SimpleNamespace

import pytest
from click.testing import CliRunner

from scam.agent.cli import agent_commands
from scam.agent.default_agent import DefaultAgent
from scam.agent.environments import LocalEnvironment
from scam.config import load_config_file


class Model:
    config = SimpleNamespace(protocol="native")

    def reset(self):
        pass

    def format_message(self, **kwargs):
        return kwargs

    def get_template_vars(self):
        return {}

    def serialize(self):
        return {}

    def query(self, messages):
        return {"role": "assistant", "content": "done", "extra": {"native_final": True}}


def test_catalog_config_and_conflicting_sources(tmp_path):
    config = tmp_path / "scam.yml"
    config.write_text("""version: 1
agents:
  coding:
    model: {model_name: example, protocol: native}
    system_prompt: coding-live
    project_instructions: false
""")
    agent = load_config_file(config)["agents"]["coding"]["agent"]
    assert agent["system_prompt_ref"] == "coding-live"
    assert agent["system_prompt_root"] == str(tmp_path)
    assert agent["project_instructions_enabled"] is False
    config.write_text(config.read_text() + "    prompts: {system: inline}\n")
    with pytest.raises(ValueError, match="one system prompt source"):
        load_config_file(config)
    config.write_text(
        config.read_text()
        .replace("    prompts: {system: inline}\n", "")
        .replace("protocol: native", "protocol: shell")
    )
    with pytest.raises(ValueError, match="named system prompts require native"):
        load_config_file(config)


def test_prompt_catalog_inspection_is_static(tmp_path):
    spb = tmp_path / ".spb"
    spb.mkdir()
    (spb / "config.yaml").write_text(
        "support_harness: [scam_agent]\nprompts:\n"
        "  live: {kind: source, prompt: .spb/prompts/x.md, "
        "harness: scam_agent, variables: {token: private}}\n"
    )
    config = tmp_path / "scam.yml"
    config.write_text("version: 1\n")
    runner = CliRunner()
    result = runner.invoke(agent_commands, ["--config", str(config), "prompt", "list"])
    assert result.exit_code == 0, result.output
    assert "live\tsource" in result.output
    result = runner.invoke(
        agent_commands, ["--config", str(config), "prompt", "inspect", "live"]
    )
    assert result.exit_code == 0, result.output
    assert "token" in result.output and "private" not in result.output
    assert not (spb / "prompts").exists()


def test_chat_config_can_load_without_current_prompt_file(tmp_path):
    config = tmp_path / "scam.yml"
    config.write_text("""version: 1
agents:
  coding:
    model: {model_name: example, protocol: native}
    prompts: {system_file: missing.md}
""")
    agent = load_config_file(config, defer_prompt_files=True)["agents"]["coding"]
    assert agent["agent"]["system_template_path"] == str(tmp_path / "missing.md")
    with pytest.raises(FileNotFoundError):
        load_config_file(config)


def test_literal_prompt_is_refreshed_only_for_new_sessions(tmp_path, monkeypatch):
    calls = []

    def resolve(root, name, protocol):
        calls.append((root, name, protocol))
        return SimpleNamespace(content="Literal {{ task }} {% if x %}")

    monkeypatch.setattr("scam.system_prompts.resolve_system_prompt", resolve)
    agent = DefaultAgent(
        Model(),
        LocalEnvironment(cwd=str(tmp_path)),
        system_prompt_ref="live",
        system_prompt_root=str(tmp_path),
        instance_template="{{ task }}",
    )
    agent.run("first")
    assert agent.messages[0]["content"] == "Literal {{ task }} {% if x %}"
    assert agent.prompt_provenance is not None
    assert agent.prompt_provenance["system_sha256"]
    agent.run("next", continue_session=True)
    assert len(calls) == 1
    agent.run("new")
    assert len(calls) == 2


def test_bad_prompt_fails_before_starting_tools(tmp_path, monkeypatch):
    def reject(*_):
        raise ValueError("invalid prompt")

    monkeypatch.setattr("scam.system_prompts.resolve_system_prompt", reject)
    agent = DefaultAgent(
        Model(),
        LocalEnvironment(cwd=str(tmp_path)),
        system_prompt_ref="bad",
        system_prompt_root=str(tmp_path),
    )
    events = []
    agent.tool_providers = [SimpleNamespace(start_run=lambda: events.append("started"))]
    with pytest.raises(ValueError, match="invalid prompt"):
        agent.run("task")
    assert events == []
    assert agent.messages == []


def test_project_instructions_refresh_for_new_run(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "scam.system_prompts.resolve_system_prompt",
        lambda *_: SimpleNamespace(content="System."),
    )
    instructions = tmp_path / "AGENTS.md"
    instructions.write_text("First instruction.")
    agent = DefaultAgent(
        Model(),
        LocalEnvironment(cwd=str(tmp_path)),
        system_prompt_ref="live",
        system_prompt_root=str(tmp_path),
        project_instructions_enabled=True,
        instance_template="{{ task }}",
    )
    agent.run("one")
    assert agent.prompt_provenance is not None
    first_hash = agent.prompt_provenance["system_sha256"]
    assert "First instruction." in agent.messages[0]["content"]
    assert agent.prompt_provenance["instruction_policy"] is True
    assert agent.prompt_provenance["instruction_inputs"][-1]["path"] == str(
        instructions
    )
    assert "First instruction." not in str(agent.prompt_provenance)
    instructions.write_text("Second instruction.")
    agent.run("two", continue_session=True)
    assert agent.prompt_provenance is not None
    assert "First instruction." in agent.messages[0]["content"]
    assert agent.prompt_provenance["system_sha256"] == first_hash
    agent.run("new")
    assert agent.prompt_provenance is not None
    assert "Second instruction." in agent.messages[0]["content"]
    assert agent.prompt_provenance["system_sha256"] != first_hash


def test_real_spb_source_and_artifact(tmp_path):
    import yaml
    from spb.manifest import build_manifest
    from spb.rendering import render_prompt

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
        "---\nname: Demo\nversion: 1.0.0\nskills: []\n---\nLiteral {% if x %}.\n"
    )
    rendered = render_prompt(tmp_path, prompt, harness="scam_agent")
    (spb / "artifact.md").write_text(rendered.content)
    (spb / "artifact.yaml").write_text(
        yaml.safe_dump(build_manifest(prompt, "scam_agent", rendered))
    )
    for name in ("live", "release"):
        agent = DefaultAgent(
            Model(),
            LocalEnvironment(cwd=str(tmp_path)),
            system_prompt_ref=name,
            system_prompt_root=str(tmp_path),
            instance_template="{{ task }}",
        )
        agent.run("example")
        assert "{% if x %}" in agent.messages[0]["content"]
        record = agent.prompt_provenance
        assert record is not None
        assert record["version"] == 2
        assert record["reference"] == name
        assert record["prompt_name"] == "Demo"
        assert record["prompt_version"] == "1.0.0"
        assert record["source_sha256"]
        assert record["scam_version"]
        assert record["input_provenance"] == (
            "live_render" if name == "live" else "manifest_claim"
        )
        assert "{% if x %}" not in str(record)
    (spb / "artifact.md").write_text("tampered")
    agent = DefaultAgent(
        Model(),
        LocalEnvironment(cwd=str(tmp_path)),
        system_prompt_ref="release",
        system_prompt_root=str(tmp_path),
    )
    with pytest.raises(ValueError, match="hash mismatch"):
        agent.run("example")
