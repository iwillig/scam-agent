"""Resolve named SPB prompts for SCAM's native tool protocol."""

from pathlib import Path


def resolve_system_prompt(root, reference, protocol):
    """Resolve literal prompt text before a new run, never for continuation."""
    if protocol != "native":
        raise ValueError("Named SCAM prompts require model.protocol: native")
    if not root:
        raise ValueError("Named system prompts require an SPB project root")
    try:
        from spb.resolution import resolve_catalog_prompt
    except ImportError as exc:
        raise ValueError(
            "Named system prompts require an SPB release with catalog resolution"
        ) from exc
    return resolve_catalog_prompt(Path(root), reference, expected_harness="scam_agent")
