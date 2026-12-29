"""Helpers shared by the experimental SDK tests: fresh-interpreter runs and the
scanner that finds ``common_grants_sdk.experimental`` imports."""

from __future__ import annotations

import ast
import subprocess
import sys
import textwrap
from pathlib import Path

SDK_ROOT = Path(__file__).resolve().parents[2]
PACKAGE_ROOT = SDK_ROOT / "common_grants_sdk"


def run_python(code: str) -> subprocess.CompletedProcess[str]:
    """Run ``code`` in a fresh interpreter, so first-import behavior is observable."""
    return subprocess.run(
        [sys.executable, "-c", textwrap.dedent(code)],
        capture_output=True,
        text=True,
        cwd=SDK_ROOT,
        check=False,
    )


def experimental_imports(source: str, module: str) -> list[str]:
    """Absolute names of every ``common_grants_sdk.experimental`` import in
    ``source``, the code of dotted ``module`` (relative imports resolved)."""
    return imports_of(source, module, "common_grants_sdk.experimental")


def imports_of(source: str, module: str, target: str) -> list[str]:
    """Absolute names of every import of ``target`` (or a module beneath it) in
    ``source``, the code of dotted ``module`` (relative imports resolved)."""
    # The containing package: ``pkg`` for both ``pkg.mod`` and ``pkg.__init__``.
    package = module.split(".")[:-1]
    found: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            targets = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            name = node.module or ""
            if node.level:
                base = package[: len(package) - node.level + 1]
                name = ".".join(base + ([name] if name else []))
            targets = [name] + [f"{name}.{alias.name}" for alias in node.names]
        else:
            continue
        found += [t for t in targets if t == target or t.startswith(f"{target}.")]
    return found


def module_name(path: Path) -> str:
    return ".".join(path.relative_to(PACKAGE_ROOT.parent).with_suffix("").parts)
