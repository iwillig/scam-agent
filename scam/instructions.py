"""Load workspace instructions from AGENTS.md files in ancestor directories."""

from pathlib import Path


def load_project_instructions(cwd):
    directory = Path(cwd).resolve()
    entries = []
    for parent in reversed((directory, *directory.parents)):
        path = parent / "AGENTS.md"
        if path.is_file():
            text = path.read_text(encoding="utf-8")
            if len(text) > 50000:
                raise ValueError(f"Instructions file exceeds 50000 characters: {path}")
            entries.append((str(path), text))
    return entries
