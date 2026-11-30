"""Bounded offline properties for storage, configuration, CLI and provenance."""

import hashlib
import os
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from click.testing import CliRunner
from hypothesis import given, settings
from hypothesis import strategies as st
from sqlalchemy.exc import NoResultFound

from scam.agent.cli import agent_commands
from scam.mcp_config import normalize_servers
from scam.prompt_provenance import comparison_system_text
from scam.storage import Storage

json_scalar = st.none() | st.booleans() | st.integers() | st.text(max_size=40)
json_value = st.recursive(
    json_scalar,
    lambda child: (
        st.lists(child, max_size=4)
        | st.dictionaries(st.text(max_size=20), child, max_size=4)
    ),
    max_leaves=12,
)
records = st.dictionaries(st.text(max_size=20), json_value, max_size=4)


@settings(max_examples=35, deadline=None)
@given(first=records, second=records)
def test_storage_round_trip_and_record_isolation(first, second):
    # Each example has its own database; SQLite timing can vary across hosts.
    with tempfile.TemporaryDirectory(prefix="scam-property-") as directory:
        storage = Storage(Path(directory) / "private" / "records.sqlite")
        try:
            one = storage.start_session(directory, "fake")
            two = storage.start_session(directory, "fake")
            assert one != two
            storage.save_session(one, "Submitted", first)
            storage.save_session(two, "Submitted", second)
            assert storage.get_session(one)["record"] == first
            assert storage.get_session(two)["record"] == second
            evaluation = storage.save_evaluation(first)
            assert storage.get_evaluation(evaluation) == first
        finally:
            storage.engine.dispose()


def test_storage_missing_ids_are_reported():
    with tempfile.TemporaryDirectory(prefix="scam-property-") as directory:
        storage = Storage(Path(directory) / "private" / "records.sqlite")
        try:
            with pytest.raises(KeyError):
                storage.get_session("missing")
            with pytest.raises(KeyError):
                storage.save_session("missing", "Submitted", {})
            with pytest.raises(NoResultFound):
                storage.get_evaluation("missing")
        finally:
            storage.engine.dispose()


@settings(max_examples=50)
@given(
    name=st.text(
        alphabet="abcdefghijklmnopqrstuvwxyz0123456789-", min_size=1, max_size=20
    ),
    args=st.lists(st.text(max_size=20), max_size=4),
)
def test_mcp_stdio_normalization_preserves_arguments(name, args):
    result = normalize_servers({name: {"command": "fake-command", "args": args}})
    assert result == {
        name: {"transport": "stdio", "command": "fake-command", "args": args}
    }


@settings(max_examples=25)
@given(name=st.sampled_from(["", "_bad__name", "a/b", "space name", "é", ".", "x__y"]))
def test_mcp_invalid_names_are_rejected(name):
    with pytest.raises(ValueError, match="Invalid MCP server name"):
        normalize_servers({name: {"command": "not-executed"}})


@settings(max_examples=20)
@given(
    bad_args=st.one_of(
        st.none(),
        st.integers(),
        st.text(),
        st.lists(st.integers(), min_size=1, max_size=3),
    )
)
def test_mcp_invalid_argument_shapes_fail_deterministically(bad_args):
    config = {"server": {"command": "not-executed", "args": bad_args}}
    messages = []
    for _ in range(2):
        with pytest.raises(ValueError) as error:
            normalize_servers(config)
        messages.append(str(error.value))
    assert messages[0] == messages[1]


@settings(max_examples=35)
@given(
    text=st.text(max_size=80),
    root=st.text(alphabet="abcdefghijklmnopqrstuvwxyz", min_size=1, max_size=12),
)
def test_comparison_hash_normalizes_only_workspace_header(text, root):
    def formatted(workspace, content):
        agent = SimpleNamespace(
            env=SimpleNamespace(config=SimpleNamespace(cwd=workspace)),
            project_instructions=[(str(Path(workspace) / "AGENTS.md"), content)],
        )
        return comparison_system_text(agent, "system")

    workspace_a, workspace_b = f"/tmp/{root}/a", f"/tmp/{root}/b"
    normalized_a = formatted(workspace_a, text)
    normalized_b = formatted(workspace_b, text)
    assert normalized_a == normalized_b
    assert workspace_a in formatted(workspace_a, f"literal {workspace_a}")
    assert (
        hashlib.sha256(normalized_a.encode()).digest()
        != hashlib.sha256(formatted(workspace_a, text + "x").encode()).digest()
    )
    exact_a = f"system\n\nProject instructions ({workspace_a}/AGENTS.md):\n{text}"
    exact_b = f"system\n\nProject instructions ({workspace_b}/AGENTS.md):\n{text}"
    assert (
        hashlib.sha256(exact_a.encode()).digest()
        != hashlib.sha256(exact_b.encode()).digest()
    )


@settings(max_examples=12, deadline=None)
@given(command=st.sampled_from([[], ["chat"], ["run"], ["eval"], ["prompt"]]))
def test_cli_help_exits_successfully_in_isolated_directory(command):
    # Import and process scheduling can exceed Hypothesis's default deadline.
    runner = CliRunner()
    with runner.isolated_filesystem():
        Path("scam.yml").write_text("version: 1\n")
        safe_env = {"HOME": os.getcwd(), "PATH": os.defpath}
        with patch.dict(os.environ, safe_env, clear=True):
            result = runner.invoke(
                agent_commands, ["--config", "scam.yml", *command, "--help"]
            )
    assert result.exit_code == 0, result.output
    assert "Usage:" in result.output
    assert "--help" in result.output
