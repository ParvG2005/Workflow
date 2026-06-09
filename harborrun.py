"""Drive ``harbor run`` and locate the job dir it produced.

Harbor writes a new ``jobs/<TS>/`` dir per run. We snapshot the jobs dir
before the run and diff after, which is robust to stdout format changes.
A single ``harbor run --path <family_dir>`` can cover all three tiers at once
(trials keyed easy__/medium__/hard__); pointing ``--path`` at one tier dir
covers just that tier.
"""

from __future__ import annotations

import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

from . import config


@dataclass
class HarborInvocation:
    cmd: list[str]
    target: Path
    agent: str
    model: str | None
    job_dir: Path | None = None       # None on dry-run or failure
    returncode: int | None = None
    dry_run: bool = False

    def describe(self) -> str:
        return " ".join(self.cmd)


def _jobs_dir(repo_root: Path) -> Path:
    return repo_root / config.JOBS_DIRNAME


def _snapshot(jobs_dir: Path) -> set[str]:
    if not jobs_dir.exists():
        return set()
    return {p.name for p in jobs_dir.iterdir() if p.is_dir()}


def _eval_matches(job_dir: Path, *, agent: str, family: str) -> bool:
    """True if this job dir's result.json holds an eval for THIS agent+family.

    Harbor eval keys look like ``oracle__family-c9f548ee`` /
    ``terminus-2__claude-opus-4-7__family-c9f548ee``. When several calibrate
    runs share one ``jobs/`` dir, the before/after snapshot diff can surface a
    sibling run's dir; this lets us pick the dir that is actually ours.
    """
    try:
        import json

        data = json.loads((job_dir / "result.json").read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 -- dir may be mid-write or partial
        return False
    for name in (data.get("stats", {}).get("evals", {}) or {}):
        if name.startswith(agent + "__") and name.endswith("__" + family):
            return True
    return False


def _pick_job_dir(
    jobs_dir: Path, new: list[str], *, agent: str, family: str
) -> Path:
    """Choose the new dir that belongs to this agent+family run.

    Prefer the newest dir whose result.json matches; fall back to the newest
    new dir (legacy behavior) if none match yet (e.g. result.json not written).
    """
    for name in sorted(new, reverse=True):
        cand = jobs_dir / name
        if _eval_matches(cand, agent=agent, family=family):
            return cand
    return jobs_dir / sorted(new)[-1]


def build_cmd(target: Path, agent: str, model: str | None) -> list[str]:
    # harbor run -p <task> -a <agent> [-m <model>]
    #   oracle: -a oracle            (expect 1.0, no model)
    #   nop:    -a nop               (expect 0.0, no model)
    #   model:  -a terminus-2 -m claude-opus-4-7
    cmd = ["harbor", "run", "-p", str(target), "-a", agent]
    if model and agent not in (config.ORACLE_AGENT, config.NOP_AGENT):
        cmd += ["-m", model]
    return cmd


def run(
    target: str | Path,
    *,
    agent: str,
    model: str | None,
    repo_root: Path = config.REPO_ROOT,
    dry_run: bool = False,
    timeout: float | None = None,
) -> HarborInvocation:
    """Run Harbor against ``target`` and return the new job dir.

    On ``dry_run`` the command is built and returned but not executed.
    """
    target = Path(target)
    cmd = build_cmd(target, agent, model)
    inv = HarborInvocation(cmd=cmd, target=target, agent=agent, model=model, dry_run=dry_run)
    if dry_run:
        return inv

    jobs_dir = _jobs_dir(repo_root)
    before = _snapshot(jobs_dir)
    proc = subprocess.run(cmd, cwd=str(repo_root), timeout=timeout)
    inv.returncode = proc.returncode

    # Give the filesystem a beat, then find the new dir that is OURS. Other
    # concurrent calibrate runs may drop their own dirs into the shared jobs/
    # dir, so match on the result.json eval name (agent + family) rather than
    # blindly taking the newest new dir.
    family = target.name
    for _ in range(6):
        after = _snapshot(jobs_dir)
        new = sorted(after - before)
        if new:
            picked = _pick_job_dir(jobs_dir, new, agent=agent, family=family)
            # Only stop once result.json confirms it's ours (or after retries).
            if _eval_matches(picked, agent=agent, family=family):
                inv.job_dir = picked
                break
            inv.job_dir = picked  # best-effort fallback, keep retrying for a match
        time.sleep(0.5)
    return inv
