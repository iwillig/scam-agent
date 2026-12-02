"""Discovery and validation of SCAM configuration."""

from copy import deepcopy
from pathlib import Path

import yaml


def find_config(cwd=None):
    directory = Path(cwd or Path.cwd()).resolve()
    return next(
        (
            p / "scam.yml"
            for p in (directory, *directory.parents)
            if (p / "scam.yml").is_file()
        ),
        None,
    )


def load_config_file(path=None, *, cwd=None, defer_prompt_files=False):
    path = Path(path).resolve() if path is not None else find_config(cwd)
    if path is None:
        return {"llm": {"logging": {"enabled": False}}}
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        if data is None:
            data = {}
    except yaml.YAMLError as exc:
        raise ValueError(f"Invalid SCAM configuration: {exc}") from exc
    if not isinstance(data, dict) or set(data) - {
        "version",
        "agents",
        "default_agent",
        "llm",
        "mcpServers",
    }:
        raise ValueError("scam.yml must contain only recognized fields")
    version = data.get("version", 1)
    if type(version) is not int or version != 1:
        raise ValueError("version must be 1")
    if "agents" in data and "version" not in data:
        raise ValueError("version: 1 is required when defining agents")
    agents = data.get("agents", {})
    if not isinstance(agents, dict) or any(
        not isinstance(n, str) or not n for n in agents
    ):
        raise ValueError("agents must be a mapping of nonempty names")
    llm = data.get("llm", {})
    if not isinstance(llm, dict) or set(llm) - {"logging"}:
        raise ValueError("llm must contain only logging")
    logging = llm.get("logging", {})
    if not isinstance(logging, dict) or set(logging) - {"enabled", "database"}:
        raise ValueError("llm.logging must contain only enabled and database")
    enabled = logging.get("enabled", False)
    if type(enabled) is not bool:
        raise ValueError("llm.logging.enabled must be a boolean")
    database = logging.get("database")
    if database is not None and (not isinstance(database, str) or not database.strip()):
        raise ValueError("llm.logging.database must be a nonempty path")
    if enabled and not database:
        raise ValueError("llm.logging.database is required when logging is enabled")
    normalized_logging = {"enabled": enabled}
    if database:
        normalized_logging["database"] = str(
            (path.parent / Path(database).expanduser()).absolute()
        )
    output = {"llm": {"logging": normalized_logging}, "agents": {}}
    from scam.agent_config import normalize_config, validate_project_agent
    from scam.mcp_config import normalize_servers

    shared = data.get("mcpServers", {})
    normalize_servers(shared)
    for name in agents:
        agent = normalize_config(
            {"agents": agents},
            path=path,
            agent_name=name,
            defer_prompt_files=defer_prompt_files,
        )
        overrides = agent.get("mcp_servers", {})
        if not isinstance(overrides, dict):
            raise ValueError(f"agents.{name}.mcp_servers must be a mapping")
        merged = deepcopy(shared)
        for server, override in overrides.items():
            if (
                isinstance(override, dict)
                and server in merged
                and set(override)
                <= {"enabled", "exposure", "description", "allowed_tools"}
            ):
                merged[server] = dict(merged[server]) | override
            else:
                merged[server] = override
        normalized_servers = normalize_servers(merged)
        if normalized_servers:
            agent["mcp_servers"] = normalized_servers
        else:
            agent.pop("mcp_servers", None)
        validate_project_agent(agent, name=name)
        output["agents"][name] = agent
    default = data.get("default_agent")
    if default is not None:
        if not isinstance(default, str) or default not in agents:
            raise ValueError("default_agent must name an agent in agents")
        output["default_agent"] = default
    return output


def select_agent(project, name=None, *, model_override=None):
    name = name or project.get("default_agent")
    if not name:
        raise ValueError("Select an agent with --agent or default_agent")
    if name not in project.get("agents", {}):
        raise ValueError(f"Unknown agent: {name}")
    config = deepcopy(project["agents"][name])
    model = config["model"]
    if model.get("model_class", "llm") == "llm" and not (
        model_override or model.get("model_name")
    ):
        raise ValueError(f"agents.{name}.model.model_name or --model is required")
    return name, config
