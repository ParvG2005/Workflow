"""Stage 3 run-error classification.

Separates GENUINE MODEL FAILURES (the model's own code/strategy lost test
cases: trial completed, no exception, score below the tier's band) from
ENVIRONMENT / OUR-SIDE bugs (named infra exceptions or job.log infra hits),
which are EXCLUDED from the failures catalog and are *blocking* — the loop must
not calibrate or misattribute them as model failures.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from . import config
from .resultparse import RunResult


@dataclass
class TierClassification:
    tier: str
    kind: str               # "genuine_model" | "env_ourside" | "ok" | "missing"
    detail: str
    blocking: bool          # env/our-side errors block the family/tier


@dataclass
class RunClassification:
    per_tier: dict[str, TierClassification] = field(default_factory=dict)
    joblog_infra_hits: list[str] = field(default_factory=list)

    @property
    def has_blocking(self) -> bool:
        return any(c.blocking for c in self.per_tier.values())

    def blocking_summary(self) -> str:
        bits = [f"{c.tier}: {c.detail}" for c in self.per_tier.values() if c.blocking]
        return "; ".join(bits)


def _scan_joblog(job_dir: Path) -> list[str]:
    log = job_dir / "job.log"
    if not log.exists():
        return []
    text = log.read_text(encoding="utf-8", errors="replace")
    hits: list[str] = []
    for pat in config.JOBLOG_INFRA_PATTERNS:
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            hits.append(m.group(0)[:120])
    return hits


def classify(rr: RunResult) -> RunClassification:
    rc = RunClassification(joblog_infra_hits=_scan_joblog(rr.job_dir))

    for tier in config.TIERS:
        exc = rr.tier_exceptions.get(tier)
        scores = rr.tier_scores.get(tier)

        if exc:
            blocking = exc in config.ENV_OURSIDE_EXCEPTIONS or True  # any exception is infra/our-side
            rc.per_tier[tier] = TierClassification(
                tier, "env_ourside", f"{exc} (env/our-side, excluded)", blocking=blocking
            )
            continue

        if not scores:
            rc.per_tier[tier] = TierClassification(
                tier, "missing", "no score and no exception (trial absent)", blocking=False
            )
            continue

        mean = sum(scores) / len(scores)
        band = config.BANDS[tier]
        if mean < band.soft_lo():
            rc.per_tier[tier] = TierClassification(
                tier, "genuine_model",
                f"completed, score={mean:.3f} < soft band.lo {band.soft_lo():.2f} (model lost cases)",
                blocking=False,
            )
        else:
            rc.per_tier[tier] = TierClassification(
                tier, "ok", f"completed, score={mean:.3f}", blocking=False
            )

    # A job.log infra hit is blocking even if no per-trial exception surfaced.
    if rc.joblog_infra_hits:
        for tier, c in rc.per_tier.items():
            if c.kind in ("missing", "ok"):
                c.blocking = True
                c.detail += f" | job.log infra: {rc.joblog_infra_hits[0]}"
    return rc
