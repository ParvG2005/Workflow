"""Stage 1 static error check: validate Harbor TaskPaths structure per tier."""

from __future__ import annotations

import json
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from . import config

REQUIRED_FILES = [
    "instruction.md",
    "task.toml",
    "metadata.json",
    "environment/Dockerfile",
    "tests/test.sh",
]
REQUIRED_DIRS = ["solution", "tests"]


@dataclass
class TierStatic:
    tier: str
    issues: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.issues


@dataclass
class FamilyStatic:
    per_tier: dict[str, TierStatic] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return all(t.ok for t in self.per_tier.values())

    def summary(self) -> str:
        return "; ".join(
            f"{t}: {', '.join(ts.issues)}" for t, ts in self.per_tier.items() if ts.issues
        ) or "all tiers structurally valid"


def _check_tier(tier: str, tdir: Path) -> TierStatic:
    ts = TierStatic(tier)
    for rel in REQUIRED_FILES:
        p = tdir / rel
        if not p.is_file():
            ts.issues.append(f"missing file {rel}")
        elif p.stat().st_size == 0:
            ts.issues.append(f"empty file {rel}")
    for rel in REQUIRED_DIRS:
        if not (tdir / rel).is_dir():
            ts.issues.append(f"missing dir {rel}/")

    tt = tdir / "task.toml"
    if tt.is_file():
        try:
            tomllib.loads(tt.read_text(encoding="utf-8"))
        except Exception as e:  # noqa: BLE001 - report any parse failure
            ts.issues.append(f"task.toml unparseable: {e}")
    md = tdir / "metadata.json"
    if md.is_file():
        try:
            json.loads(md.read_text(encoding="utf-8"))
        except Exception as e:  # noqa: BLE001
            ts.issues.append(f"metadata.json unparseable: {e}")
    return ts


def check(tiers: dict[str, Path]) -> FamilyStatic:
    fs = FamilyStatic()
    for tier, tdir in tiers.items():
        fs.per_tier[tier] = _check_tier(tier, tdir)
    return fs
