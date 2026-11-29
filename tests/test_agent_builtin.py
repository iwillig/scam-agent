from scam.agent.builtin_tools import BuiltinTools
from scam.agent.environments import LocalEnvironment


def test_read_edit_and_shell(tmp_path):
    path = tmp_path / "a.txt"
    path.write_text("one\ntwo\n")
    tools = BuiltinTools(LocalEnvironment(cwd=str(tmp_path)))
    assert (
        "two"
        in tools.execute(
            {"tool": "read", "arguments": {"path": "a.txt", "offset": 2}}
        )["output"]
    )
    assert (
        tools.execute(
            {
                "tool": "edit",
                "arguments": {
                    "path": "a.txt",
                    "old_text": "two",
                    "new_text": "three",
                },
            }
        )["returncode"]
        == 0
    )
    assert path.read_text() == "one\nthree\n"
    assert (
        "ok"
        in tools.execute(
            {"tool": "bash", "arguments": {"command": "echo ok"}}
        )["output"]
    )


def test_read_large_line_is_bounded_without_read_text(tmp_path, monkeypatch):
    from pathlib import Path

    (tmp_path / "large").write_text("x" * 200000)
    monkeypatch.setattr(
        Path,
        "read_text",
        lambda *a, **kw: (_ for _ in ()).throw(
            AssertionError("unbounded read")
        ),
    )
    tools = BuiltinTools(LocalEnvironment(cwd=str(tmp_path)))
    result = tools.execute({"tool": "read", "arguments": {"path": "large"}})
    assert result["returncode"] == 0
    assert len(result["output"]) < 50100
    assert "[output truncated]" in result["output"]


def test_read_offset_skips_long_lines_and_limits_selected_lines(tmp_path):
    (tmp_path / "file").write_text("x" * 200000 + "\nsecond\nthird\n")
    tools = BuiltinTools(LocalEnvironment(cwd=str(tmp_path)))
    result = tools.execute(
        {
            "tool": "read",
            "arguments": {"path": "file", "offset": 2, "limit": 1},
        }
    )
    assert result["output"] == "second"


def test_read_edit_reject_escape_and_ambiguous_edits(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    (tmp_path / "outside").write_text("secret")
    (root / "link").symlink_to(tmp_path / "outside")
    (root / "a.txt").write_text("same same")
    tools = BuiltinTools(LocalEnvironment(cwd=str(root)))
    assert (
        tools.execute({"tool": "read", "arguments": {"path": "link"}})[
            "returncode"
        ]
        != 0
    )
    assert (
        tools.execute({"tool": "read", "arguments": {"path": "../outside"}})[
            "returncode"
        ]
        != 0
    )
    assert (
        tools.execute(
            {
                "tool": "edit",
                "arguments": {
                    "path": "a.txt",
                    "old_text": "same",
                    "new_text": "x",
                },
            }
        )["returncode"]
        != 0
    )
    assert (root / "a.txt").read_text() == "same same"
