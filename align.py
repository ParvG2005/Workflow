"""Stage 3.5 alignment extraction.

Deterministic extraction only: pull the instruction's deliverable-like lines
and the verifier's test-case inventory, then emit an UNFILLED worksheet mapping
each test -> one instruction item. The mapping itself is judgment (done by the
editor LLM or a human); this module never invents a mapping.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import config

_DELIVERABLE_HINTS = re.compile(
    r"\b(must|return|returns|should|deliverable|implement|raise|reject|validate|provide|output)\b",
    re.IGNORECASE,
)


@dataclass
class TierAlignment:
    tier: str
    deliverables: list[str] = field(default_factory=list)
    test_cases: list[str] = field(default_factory=list)


def _extract_deliverables(instruction: Path) -> list[str]:
    if not instruction.is_file():
        return []
    out: list[str] = []
    for raw in instruction.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line:
            continue
        is_heading = line.startswith("#")
        is_bullet = line.startswith(("-", "*", "•")) or re.match(r"^\d+[.)]", line)
        if is_heading or (is_bullet and _DELIVERABLE_HINTS.search(line)) or (
            _DELIVERABLE_HINTS.search(line) and len(line) < 200
        ):
            out.append(line.lstrip("#-*• ").strip())
    # de-dup, keep order
    seen: set[str] = set()
    uniq = []
    for d in out:
        if d and d not in seen:
            seen.add(d)
            uniq.append(d)
    return uniq[:40]


def _extract_test_cases(tdir: Path) -> list[str]:
    vdir = tdir / "tests" / "_verifier"
    if not vdir.is_dir():
        return []
    cases: list[str] = []
    for py in sorted(vdir.glob("*.py")):
        try:
            tree = ast.parse(py.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            continue
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
                cases.append(f"{py.name}::{node.name}")
    return cases


def extract(tiers: dict[str, Path]) -> dict[str, TierAlignment]:
    out: dict[str, TierAlignment] = {}
    for tier, tdir in tiers.items():
        out[tier] = TierAlignment(
            tier=tier,
            deliverables=_extract_deliverables(tdir / "instruction.md"),
            test_cases=_extract_test_cases(tdir),
        )
    return out
