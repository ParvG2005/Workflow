"""Family discovery: locate family dirs, unzip family-*.zip, validate tiers."""

from __future__ import annotations

import zipfile
from dataclasses import dataclass
from pathlib import Path

from . import config


@dataclass
class Family:
    name: str            # e.g. "family-c9f548ee"
    path: Path
    tiers: dict[str, Path]   # tier -> tier dir (only those that exist)

    @property
    def complete(self) -> bool:
        return all(t in self.tiers for t in config.TIERS)


def _ensure_unzipped(repo_root: Path) -> None:
    for zp in repo_root.glob("family-*.zip"):
        target = repo_root / zp.stem
        if not target.exists():
            with zipfile.ZipFile(zp) as zf:
                zf.extractall(repo_root)


def find(names: list[str] | None, *, repo_root: Path = config.REPO_ROOT) -> list[Family]:
    """Return families. If ``names`` is None, discover all family-* dirs."""
    _ensure_unzipped(repo_root)
    if names:
        dirs = [repo_root / n for n in names]
    else:
        dirs = sorted(p for p in repo_root.glob("family-*") if p.is_dir())

    out: list[Family] = []
    for d in dirs:
        if not d.is_dir():
            continue
        tiers = {t: d / t for t in config.TIERS if (d / t).is_dir()}
        out.append(Family(name=d.name, path=d, tiers=tiers))
    return out
