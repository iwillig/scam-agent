"""Manage MCP sessions for a synchronous agent run."""

import asyncio
import json
import logging
import threading
from concurrent.futures import Future
from contextlib import AsyncExitStack

from scam.agent.mcp_client import MCPConnection, MCPToolAdapter


class MCPRuntime:
    def __init__(self, servers):
        self.servers = dict(servers)
        self.tools = []
        self.adapters = {}
        self.warnings = []
        self._ready: Future[None] = Future()
        self._thread: threading.Thread | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._stop: asyncio.Event | None = None

    def __enter__(self):
        self._ready = Future()
        self.tools = []
        self.adapters = {}
        self.warnings = []
        self._loop = None
        self._stop = None
        self._thread = threading.Thread(target=self._run, name="scam-mcp", daemon=True)
        self._thread.start()
        try:
            self._ready.result(timeout=60)
        except BaseException:
            self._request_stop()
            self._thread.join(timeout=5)
            raise
        return self

    def _request_stop(self):
        loop, stop = self._loop, self._stop
        if loop is not None and stop is not None:
            loop.call_soon_threadsafe(stop.set)

    def _run(self):
        try:
            asyncio.run(self._serve())
        except BaseException as exc:
            if not self._ready.done():
                self._ready.set_exception(exc)

    async def _serve(self):
        self._loop = asyncio.get_running_loop()
        self._stop = asyncio.Event()
        async with AsyncExitStack() as stack:
            for name, config in self.servers.items():
                connection_config = {
                    k: v for k, v in config.items() if k != "allowed_tools"
                }
                connection = await stack.enter_async_context(
                    MCPConnection(connection_config)
                )
                adapter = MCPToolAdapter(name, connection, config.get("allowed_tools"))
                tools = await adapter.discover()
                if adapter.missing_tools:
                    warning = f"MCP server {name}: unavailable selected tools: {', '.join(adapter.missing_tools)}"
                    self.warnings.append(warning)
                    logging.getLogger(__name__).warning(warning)
                self.tools.extend(tools)
                self.adapters[name] = adapter
            self._ready.set_result(None)
            await self._stop.wait()

    def execute(self, action):
        name = action.get("tool", "")
        adapter = next(
            (a for a in self.adapters.values() if name.startswith(a.prefix)),
            None,
        )
        if adapter is None:
            return {
                "output": f"Unknown tool: {name}",
                "returncode": 1,
                "exception_info": "",
            }
        if self._loop is None:
            return {
                "output": "MCP runtime is not running",
                "returncode": 1,
                "exception_info": "",
            }
        future = asyncio.run_coroutine_threadsafe(
            adapter.call(name, action.get("arguments", {})), self._loop
        )
        try:
            server_name = name[len("mcp__") :].split("__", 1)[0]
            output = future.result(timeout=self.servers[server_name].get("timeout", 60))
            try:
                payload = json.loads(output)
            except TypeError, ValueError:
                payload = None  # The bounded output can be truncated JSON.
            is_error = isinstance(payload, dict) and payload.get("isError") is True
            return {
                "output": output,
                "returncode": 1 if is_error else 0,
                "exception_info": "",
            }
        except Exception as exc:
            future.cancel()
            return {
                "output": f"MCP tool failed: {type(exc).__name__}: {exc}",
                "returncode": 1,
                "exception_info": "",
            }

    def __exit__(self, *args):
        if self._loop is None or self._stop is None or self._thread is None:
            raise RuntimeError("MCP runtime was not started")
        self._loop.call_soon_threadsafe(self._stop.set)
        self._thread.join(timeout=10)
        if self._thread.is_alive():
            raise RuntimeError("MCP session did not close")
