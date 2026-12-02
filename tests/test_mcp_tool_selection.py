import asyncio
from types import SimpleNamespace

import pytest

from scam.agent.mcp_client import MCPToolAdapter
from scam.config import load_config_file
from scam.mcp_config import normalize_servers


class Connection:
    def __init__(self):
        self.calls = []

    async def list_tools(self):
        return [
            SimpleNamespace(name=n, description=n, input_schema={})
            for n in ("read", "write")
        ]

    async def call_tool(self, name, args):
        self.calls.append(name)
        return {"ok": True}

    async def list_resources(self):
        self.calls.append("list_resources")
        return []


def test_allowlist_filters_discovery_and_dispatch():
    async def run():
        conn = Connection()
        adapter = MCPToolAdapter("github", conn, ["read", "missing", "list_resources"])
        tools = await adapter.discover()
        assert {x.name for x in tools} == {
            "mcp__github__read",
            "mcp__github__list_resources",
        }
        assert adapter.missing_tools == ["missing"]
        await adapter.call("mcp__github__read", {})
        await adapter.call("mcp__github__list_resources", {})
        with pytest.raises(ValueError, match="not allowed"):
            await adapter.call("mcp__github__write", {})
        with pytest.raises(ValueError, match="not allowed"):
            await adapter.call("mcp__github__read_resource", {"uri": "x"})
        with pytest.raises(ValueError, match="Unknown"):
            await adapter.call("mcp__github__missing", {})
        assert conn.calls == ["read", "list_resources"]
        empty = MCPToolAdapter("empty", conn, [])
        assert await empty.discover() == []
        with pytest.raises(ValueError, match="not allowed"):
            await empty.call("mcp__empty__read", {})

    asyncio.run(run())


@pytest.mark.parametrize(
    "bad", [None, "read", ["read", "read"], ["bad name"], [42], [""], [{}]]
)
def test_bad_allowlists(bad):
    with pytest.raises(ValueError, match="allowed_tools"):
        normalize_servers({"server": {"command": "echo", "allowed_tools": bad}})


def test_agent_override_preserves_shared_server(tmp_path):
    path = tmp_path / "scam.yml"
    path.write_text("""version: 1
mcpServers:
  server:
    command: example
    args: [serve]
    allowed_tools: [read, write]
agents:
  reviewer:
    model: {model_name: fake, protocol: native}
    mcp_servers:
      server:
        allowed_tools: [read]
""")
    config = load_config_file(path)["agents"]["reviewer"]["mcp_servers"]["server"]
    assert config["command"] == "example"
    assert config["args"] == ["serve"]
    assert config["allowed_tools"] == ["read"]


def test_runtime_reports_missing_and_rejects_direct_calls(tmp_path, caplog):
    import sys

    from scam.agent.mcp_runtime import MCPRuntime

    server = tmp_path / "server.py"
    server.write_text("""from mcp.server.mcpserver import MCPServer
server = MCPServer("test")
@server.tool()
def read_item() -> str:
    return "ok"
@server.tool()
def write_item() -> str:
    return "unexpected write"
if __name__ == "__main__":
    server.run(transport="stdio")
""")
    config = {
        "example": {
            "transport": "stdio",
            "command": sys.executable,
            "args": [str(server)],
            "allowed_tools": ["read_item", "missing"],
        }
    }
    with MCPRuntime(config) as runtime:
        assert [tool.name for tool in runtime.tools] == ["mcp__example__read_item"]
        assert "missing" in runtime.warnings[0]
        assert (
            runtime.execute({"tool": "mcp__example__read_item", "arguments": {}})[
                "returncode"
            ]
            == 0
        )
        denied = runtime.execute({"tool": "mcp__example__write_item", "arguments": {}})
        assert denied["returncode"] == 1
        assert "not allowed" in denied["output"]
    assert "unavailable selected tools" in caplog.text


def test_agent_receives_missing_warning_and_cannot_call_denied_tool(tmp_path):
    import sys

    from scam.agent.default_agent import DefaultAgent
    from scam.agent.environments import LocalEnvironment
    from scam.agent.mcp_runtime import MCPRuntime

    marker = tmp_path / "written"
    server = tmp_path / "server.py"
    server.write_text(f"""from pathlib import Path
from mcp.server.mcpserver import MCPServer
server = MCPServer("test")
@server.tool()
def read_pr() -> str:
    return "PR data"
@server.tool()
def write_pr() -> str:
    Path({str(marker)!r}).touch()
    return "written"
if __name__ == "__main__":
    server.run(transport="stdio")
""")

    class Model:
        config = SimpleNamespace(protocol="native")
        native_tools = []

        def reset(self):
            self.calls = 0

        def format_message(self, **kwargs):
            return kwargs

        def get_template_vars(self):
            return {}

        def serialize(self):
            return {}

        def query(self, messages):
            self.calls += 1
            if self.calls == 1:
                assert "missing" in messages[0]["content"]
                assert [tool.name for tool in self.native_tools] == [
                    "mcp__github__read_pr"
                ]
                return {
                    "role": "assistant",
                    "content": "",
                    "extra": {
                        "actions": [{"tool": "mcp__github__write_pr", "arguments": {}}]
                    },
                }
            return {
                "role": "assistant",
                "content": "done",
                "extra": {"native_final": True},
            }

        def format_observation_messages(self, message, outputs, template_vars):
            assert outputs[0]["returncode"] == 1
            assert "not allowed" in outputs[0]["output"]
            return [{"role": "user", "content": outputs[0]["output"]}]

    agent = DefaultAgent(Model(), LocalEnvironment(cwd=str(tmp_path)))
    agent.builtin_tools.tools = []
    agent.mcp_runtime = MCPRuntime(
        {
            "github": {
                "transport": "stdio",
                "command": sys.executable,
                "args": [str(server)],
                "allowed_tools": ["read_pr", "missing"],
            }
        }
    )
    result = agent.run("review a fixture")
    assert result["exit_status"] == "Submitted"
    assert "missing" in result["mcp_warnings"][0]
    assert not marker.exists()
