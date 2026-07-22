"""Repo discovery: find every .py file and derive its dotted module name."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

# Directories excluded from analysis.
SKIP_DIRS = {
    ".git", ".hg", ".svn", "__pycache__", ".mypy_cache", ".pytest_cache",
    ".ruff_cache", ".tox", ".nox", ".venv", "venv", "env", ".env",
    "node_modules", "build", "dist", "site-packages", ".eggs", ".idea",
    ".vscode",
}


@dataclass(frozen=True)
class SourceFile:
    """A Python file and the dotted module name derived from its path."""

    module: str          # dotted name, e.g. "pkg.sub.mod"
    path: Path
    is_package: bool     # True for __init__.py; changes relative import resolution


def discover(root: Path) -> list[SourceFile]:
    """Return every .py file under *root* with its dotted module name.

    Module names are relative to *root*. A leading ``src/`` component is
    stripped so that src-layout projects produce natural module names.
    """
    root = root.resolve()
    files: list[SourceFile] = []
    for dirpath, dirnames, filenames in os.walk(root):
        # Pruning in place stops os.walk from descending into these.
        dirnames[:] = sorted(
            d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")
        )
        for filename in sorted(filenames):
            if not filename.endswith(".py"):
                continue
            path = Path(dirpath) / filename
            rel = path.relative_to(root)
            parts = list(rel.parts)
            if parts and parts[0] == "src":
                parts = parts[1:]
            if not parts:
                continue
            is_package = parts[-1] == "__init__.py"
            if is_package:
                parts = parts[:-1]
                if not parts:      # bare __init__.py at the root
                    continue
            else:
                parts[-1] = parts[-1][: -len(".py")]
            module = ".".join(parts)
            files.append(SourceFile(module=module, path=path, is_package=is_package))
    return files
