"""Stage 2 hard gate: oracle must score 1.0 and nop must score 0.0 on every tier.

This invariant holds through ALL later edits; the loop re-checks it after every
editor change and reverts edits that break it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from . import config, harborrun, resultparse


@dataclass
class GateResult:
    oracle_scores: dict[str, float] = field(default_factory=dict)
    nop_scores: dict[str, float] = field(default_factory=dict)
    passed: bool = False
    failures: list[str] = field(default_factory=list)
    oracle_cost: float = 0.0
    nop_cost: float = 0.0

    @property
    def cost(self) -> float:
        return self.oracle_cost + self.nop_cost


def check(
    target: str | Path,
    *,
    repo_root: Path = config.REPO_ROOT,
    dry_run: bool = False,
    tol: float = 1e-9,
) -> GateResult:
    """Run oracle + nop on ``target`` and verify the 1.0/0.0 invariant."""
    gr = GateResult()
    if dry_run:
        gr.failures.append("dry-run: oracle/nop not executed")
        return gr

    oinv = harborrun.run(target, agent=config.ORACLE_AGENT, model=None, repo_root=repo_root)
    if oinv.job_dir:
        orr = resultparse.parse(oinv.job_dir)
        gr.oracle_scores = orr.mean_scores()
        gr.oracle_cost = orr.cost_usd

    ninv = harborrun.run(target, agent=config.NOP_AGENT, model=None, repo_root=repo_root)
    if ninv.job_dir:
        nrr = resultparse.parse(ninv.job_dir)
        gr.nop_scores = nrr.mean_scores()
        gr.nop_cost = nrr.cost_usd

    for tier in config.TIERS:
        o = gr.oracle_scores.get(tier)
        if o is None:
            gr.failures.append(f"{tier}: oracle produced no score")
        elif abs(o - 1.0) > tol:
            gr.failures.append(f"{tier}: oracle={o:.3f} (expected 1.0)")
        n = gr.nop_scores.get(tier)
        if n is None:
            gr.failures.append(f"{tier}: nop produced no score")
        elif abs(n - 0.0) > tol:
            gr.failures.append(f"{tier}: nop={n:.3f} (expected 0.0)")

    gr.passed = not gr.failures
    return gr
