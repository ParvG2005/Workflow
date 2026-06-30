"""Stage 4(b) verifier-count floor: count effective test cases per tier.

Counts ``def test_*`` functions in ``tests/_verifier/*.py`` and expands
``@pytest.mark.parametrize`` decorators by the size of their value list, so a
parametrized test counts as N cases (matching how the reward suite scores).
"""

from __future__ import annotations

import ast
from dataclasses import dataclass, field
from pathlib import Path

from . import config


@dataclass
class TierCount:
    tier: str
    functions: int = 0
    effective_cases: int = 0
    files: list[str] = field(default_factory=list)

    @property
    def below_floor(self) -> bool:
        return self.effective_cases <= config.VERIFIER_FLOOR

    def status(self) -> str:
        tag = "BELOW FLOOR" if self.below_floor else (
            "ok" if self.effective_cases >= config.VERIFIER_TARGET else "above floor, below target"
        )
        return f"{self.effective_cases} cases ({self.functions} fns) — {tag}"


def _parametrize_multiplier(decorator: ast.expr) -> int:
    """Return the number of param sets for a parametrize decorator, else 1."""
    if not isinstance(decorator, ast.Call):
        return 1
    func = decorator.func
    name = ""
    if isinstance(func, ast.Attribute):
        name = func.attr
    elif isinstance(func, ast.Name):
        name = func.id
    if name != "parametrize":
        return 1
    # second positional arg is the values list
    if len(decorator.args) >= 2:
        values = decorator.args[1]
        if isinstance(values, (ast.List, ast.Tuple)):
            return max(1, len(values.elts))
    return 1


def _count_file(path: Path) -> tuple[int, int]:
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return (0, 0)
    fns = cases = 0
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
            fns += 1
            mult = 1
            for dec in node.decorator_list:
                mult *= _parametrize_multiplier(dec)
            cases += mult
    return (fns, cases)


def count_tier(tier: str, tdir: Path) -> TierCount:
    tc = TierCount(tier)
    vdir = tdir / "tests" / "_verifier"
    if not vdir.is_dir():
        return tc
    # Recurse: some families nest the held-out suite at its repo-relative
    # destination (e.g. ``_verifier/tests/_verifier/test_detection.py``) so the
    # test.sh ``cp -rf /tests/_verifier/. /workspace/repo/`` reconstructs the
    # tree. A non-recursive glob would miss those and under-count to 0.
    for py in sorted(vdir.rglob("*.py")):
        fns, cases = _count_file(py)
        if fns:
            tc.files.append(py.name)
        tc.functions += fns
        tc.effective_cases += cases
    return tc


def count(tiers: dict[str, Path]) -> dict[str, TierCount]:
    return {tier: count_tier(tier, tdir) for tier, tdir in tiers.items()}
