"""Build bounded prompt provenance without storing template variables or text."""

import hashlib
import os
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path


def _distribution_version():
    try:
        return version("scam-agent")
    except PackageNotFoundError:
        return None


def _part(part):
    if part is None:
        return None
    return {
        "name": part.name,
        "sha256": part.sha256,
        "revision": part.revision,
    }


def _parts(parts):
    return None if parts is None else [_part(part) for part in parts]


def comparison_system_text(agent, prompt_text):
    """Normalize only workspace paths in generated instruction headers."""
    env_config = getattr(agent.env, "config", None)
    root = Path(getattr(env_config, "cwd", None) or os.getcwd()).resolve()
    pieces = [prompt_text]
    for path, text in agent.project_instructions:
        try:
            relative = Path(path).relative_to(root)
        except ValueError:
            label = str(path)
        else:
            label = f"<workspace>/{relative.as_posix()}"
        pieces.append(f"\n\nProject instructions ({label}):\n{text}")
    return "".join(pieces)


def build_prompt_provenance(agent, system_text, comparison_text=None):
    """Return metadata for the system text composed for this new session."""
    resolved = agent.resolved_system_prompt
    instructions = [
        {
            "path": str(path),
            "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        }
        for path, text in agent.project_instructions
    ]
    return {
        "version": 2,
        "reference": getattr(resolved, "catalog_name", None),
        "project_root": agent.config.system_prompt_root if resolved else None,
        "mode": getattr(resolved, "mode", "legacy"),
        "prompt_name": getattr(resolved, "name", None),
        "prompt_version": getattr(resolved, "version", None),
        "source": getattr(resolved, "source", None),
        "source_sha256": getattr(resolved, "source_sha256", None),
        "layout": _part(getattr(resolved, "layout", None)),
        "fragments": _parts(getattr(resolved, "fragments", None)),
        "skills": _parts(getattr(resolved, "skills", None)),
        "artifact_variant": getattr(resolved, "artifact_variant", None),
        "manifest_version": getattr(resolved, "manifest_version", None),
        "input_provenance": (
            "manifest_claim"
            if getattr(resolved, "mode", None) == "artifact"
            else "live_render"
            if resolved
            else None
        ),
        "prompt_sha256": getattr(resolved, "sha256", None),
        "system_sha256": hashlib.sha256(system_text.encode("utf-8")).hexdigest(),
        "system_comparison_sha256": (
            hashlib.sha256(comparison_text.encode("utf-8")).hexdigest()
            if comparison_text is not None
            else None
        ),
        "system_comparison_scheme": (
            "workspace-instruction-headers-v1" if comparison_text is not None else None
        ),
        "instruction_policy": agent.config.project_instructions_enabled,
        "instruction_inputs": instructions,
        "harness": getattr(resolved, "harness", None),
        "scam_version": _distribution_version(),
        "spb_version": getattr(resolved, "spb_version", None),
        "model": getattr(getattr(agent.model, "config", None), "model_name", None),
        "protocol": getattr(getattr(agent.model, "config", None), "protocol", None),
        "builtin_tools": sorted(tool.name for tool in agent.builtin_tools.tools),
        "mcp_tools": sorted(tool.name for tool in agent.active_mcp_tools),
        "tool_schema_sha256": agent._tool_schema_hash(),
    }
