"""F4 item 5: flat-text derivatives (`source_text`) never auto-publish.

Derivatives are generated output a human copies or downloads. Nothing in
`backend/src/derivatives/` may reach a publish path: the Author Commons, the published
artifact store, or the export pipeline. `trust.publish_gate` is allowed: derivatives only
READ its approval check (`assert_topic_version_approved`) to refuse unapproved content.
A new import that reaches a publish path fails this test, so the rule cannot erode."""

from __future__ import annotations

import ast
from pathlib import Path

DERIVATIVES = Path(__file__).resolve().parents[1] / "src" / "derivatives"

FORBIDDEN_PREFIXES = (
    "backend.src.library",
    "backend.src.export",
)


def _imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    mods: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            mods.add(node.module)
            # `from backend.src.library import commons_repo` names the child module too.
            for alias in node.names:
                mods.add(f"{node.module}.{alias.name}")
        elif isinstance(node, ast.Import):
            mods.update(alias.name for alias in node.names)
    return mods


def test_derivatives_package_imports_no_publish_path():
    files = sorted(DERIVATIVES.rglob("*.py"))
    assert files, "derivatives package not found"
    offenders = {}
    for f in files:
        bad = sorted(
            m
            for m in _imported_modules(f)
            if any(m == p or m.startswith(p + ".") for p in FORBIDDEN_PREFIXES)
        )
        if bad:
            offenders[str(f.relative_to(DERIVATIVES))] = bad
    assert offenders == {}, f"derivatives must not reach a publish path: {offenders}"
