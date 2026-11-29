import asyncio
from contextlib import asynccontextmanager

from scam.agent.mcp_client import MCPConnection
from scam.agent_config import build_agent


def test_agent_workspace_is_default_server_cwd(tmp_path, monkeypatch):
    class Model:
        def __init__(self, **kwargs):
            from types import SimpleNamespace

            self.config = SimpleNamespace(protocol="native")

    monkeypatch.setattr("scam.agent.models.LlmModel", Model)
    agent = build_agent(
        {
            "model": {"protocol": "native"},
            "environment": {"cwd": str(tmp_path)},
            "mcp_servers": {
                "test": {"transport": "stdio", "command": "x", "cwd": "server"}
            },
        }
    )
    assert agent.mcp_runtime.servers["test"]["cwd"] == str(tmp_path / "server")


def test_pi_style_stdio_env_and_http_headers_resolve_lazily(monkeypatch):
    captured = []
    monkeypatch.setenv("SCAM_MCP_TOKEN_TEST", "abc")

    @asynccontextmanager
    async def stdio(params):
        captured.append(params.env)
        yield ("read", "write")

    @asynccontextmanager
    async def http(url, *, http_client):
        captured.append(dict(http_client.headers))
        yield ("read", "write")

    class Session:
        def __init__(self, *args):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def initialize(self):
            pass

    monkeypatch.setattr("scam.agent.mcp_client.stdio_client", stdio)
    monkeypatch.setattr("scam.agent.mcp_client.streamable_http_client", http)
    monkeypatch.setattr("scam.agent.mcp_client.ClientSession", Session)

    async def run():
        async with MCPConnection(
            {
                "transport": "stdio",
                "command": "fake",
                "env": {"TOKEN": "${SCAM_MCP_TOKEN_TEST}"},
            }
        ):
            pass
        async with MCPConnection(
            {
                "transport": "http",
                "url": "https://example.invalid",
                "headers": {"Authorization": "Bearer ${SCAM_MCP_TOKEN_TEST}"},
            }
        ):
            pass

    asyncio.run(run())
    assert captured[0]["TOKEN"] == "abc"
    assert captured[1]["authorization"] == "Bearer abc"
