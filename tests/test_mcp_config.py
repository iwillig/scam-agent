import pytest

from scam.agent.mcp_client import _expand_env
from scam.config import load_config_file, select_agent


def write_config(tmp_path, body):
    path = tmp_path / "scam.yml"
    path.write_text(body)
    return path


def test_shared_servers_and_agent_overrides(tmp_path):
    path = write_config(
        tmp_path,
        """version: 1
mcpServers:
  symbolic:
    command: symbolic
    args: [serve]
    exposure: direct
  remote:
    url: https://example.invalid/mcp
    headers: {Authorization: "Bearer ${MCP_TOKEN}"}
default_agent: one
agents:
  one:
    model: {model_name: example, protocol: native}
    mcp_servers:
      symbolic: {enabled: false}
  two:
    model: {model_name: example, protocol: native}
    mcp_servers:
      symbolic: {command: other, args: [serve]}
""",
    )
    config = load_config_file(path)
    first = select_agent(config, "one")[1]["mcp_servers"]
    assert set(first) == {"remote"}
    assert first["remote"]["transport"] == "http"
    assert first["remote"]["headers"]["Authorization"] == "Bearer ${MCP_TOKEN}"
    second = select_agent(config, "two")[1]["mcp_servers"]
    assert second["symbolic"]["command"] == "other"
    assert second["symbolic"]["transport"] == "stdio"


def test_existing_per_agent_format_and_shell_rejection(tmp_path):
    path = write_config(
        tmp_path,
        """version: 1
agents:
  one:
    model: {model_name: x, protocol: native}
    mcp_servers:
      local: {transport: stdio, command: echo}
""",
    )
    assert (
        load_config_file(path)["agents"]["one"]["mcp_servers"]["local"]["transport"]
        == "stdio"
    )
    path.write_text(path.read_text().replace("protocol: native", "protocol: shell"))
    with pytest.raises(ValueError, match="native"):
        load_config_file(path)


@pytest.mark.parametrize(
    "bad", ["exposure: codemode", "oauth: {}", "timeout: -1", "enabled: nope"]
)
def test_unsupported_and_invalid_fields_are_rejected(tmp_path, bad):
    path = write_config(
        tmp_path, f"version: 1\nmcpServers:\n  tool: {{command: echo, {bad}}}\n"
    )
    with pytest.raises(ValueError):
        load_config_file(path)


def test_environment_interpolation_is_lazy_and_does_not_expose_secret(monkeypatch):
    monkeypatch.setenv("MCP_TEST_TOKEN", "secret-value")
    assert _expand_env("Bearer ${MCP_TEST_TOKEN}") == "Bearer secret-value"
    monkeypatch.delenv("MCP_TEST_TOKEN")
    with pytest.raises(ValueError, match="MCP_TEST_TOKEN") as error:
        _expand_env("Bearer ${MCP_TEST_TOKEN}")
    assert "secret-value" not in str(error.value)
