"""Normalize the supported Pi-style MCP server configuration subset."""

import re


def normalize_servers(servers):
    if not isinstance(servers, dict):
        raise ValueError("MCP servers must be a mapping")
    result = {}
    for name, raw in servers.items():
        if (
            not isinstance(name, str)
            or not re.fullmatch(r"[A-Za-z0-9_-]+", name)
            or "__" in name
        ):
            raise ValueError(f"Invalid MCP server name: {name!r}")
        if not isinstance(raw, dict):
            raise ValueError(f"MCP server {name!r} must be a mapping")
        enabled = raw.get("enabled", True)
        if type(enabled) is not bool:
            raise ValueError(f"MCP server {name!r}: enabled must be a boolean")
        exposure = raw.get("exposure", "direct")
        if exposure != "direct":
            raise ValueError(f"MCP server {name!r}: only direct exposure is supported")
        if not enabled:
            if set(raw) == {"enabled"}:
                continue
        kind = raw.get("type", raw.get("transport"))
        if "type" in raw and "transport" in raw and raw["type"] != raw["transport"]:
            raise ValueError(f"MCP server {name!r}: conflicting transport types")
        kind = kind or (
            "stdio" if "command" in raw else "http" if "url" in raw else None
        )
        if kind == "streamable-http":
            kind = "http"
        if kind not in {"stdio", "http"}:
            raise ValueError(f"MCP server {name!r}: expected stdio or http transport")
        common = {
            "type",
            "transport",
            "enabled",
            "exposure",
            "description",
            "timeout",
            "allowed_tools",
        }
        allowed = common | (
            {"command", "args", "env", "env_from", "cwd"}
            if kind == "stdio"
            else {"url", "headers", "headers_env"}
        )
        unknown = set(raw) - allowed
        if unknown:
            raise ValueError(
                f"MCP server {name!r}: unsupported fields {sorted(unknown)}"
            )
        key = "command" if kind == "stdio" else "url"
        if not isinstance(raw.get(key), str) or not raw[key].strip():
            raise ValueError(f"MCP server {name!r}: {key} is required")
        if "allowed_tools" in raw:
            tools = raw["allowed_tools"]
            if (
                not isinstance(tools, list)
                or not all(
                    isinstance(tool, str) and re.fullmatch(r"[A-Za-z0-9_-]+", tool)
                    for tool in tools
                )
                or len(tools) != len(set(tools))
            ):
                raise ValueError(f"MCP server {name!r}: invalid allowed_tools")
        if "description" in raw and not isinstance(raw["description"], str):
            raise ValueError(f"MCP server {name!r}: description must be a string")
        timeout = raw.get("timeout", 60)
        if type(timeout) not in (int, float) or timeout <= 0:
            raise ValueError(f"MCP server {name!r}: timeout must be positive")
        if "args" in raw and (
            not isinstance(raw["args"], list)
            or not all(isinstance(arg, str) for arg in raw["args"])
        ):
            raise ValueError(f"MCP server {name!r}: args must be strings")
        if "cwd" in raw and not isinstance(raw["cwd"], str):
            raise ValueError(f"MCP server {name!r}: cwd must be a string")
        for field in ("env", "env_from", "headers", "headers_env"):
            if field in raw and (
                not isinstance(raw[field], dict)
                or not all(
                    isinstance(k, str) and isinstance(v, str)
                    for k, v in raw[field].items()
                )
            ):
                raise ValueError(
                    f"MCP server {name!r}: {field} must map strings to strings"
                )
        if enabled:
            result[name] = {
                k: v
                for k, v in raw.items()
                if k not in {"type", "enabled", "exposure", "description"}
            } | {"transport": kind}
    return result
