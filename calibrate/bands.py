"""Band membership and the easy>medium>hard ordering check.

Pure functions over a {tier: score} mapping. No I/O, trivially testable.
"""

from __future__ import annotations

from dataclasses import dataclass

from . import config


@dataclass(frozen=True)
class BandVerdict:
    in_band: dict[str, bool]
    ordering_ok: bool
    converged: bool
    detail: str


def _representative(scores: dict[str, list[float] | float]) -> dict[str, float]:
    """Collapse per-tier score samples to a single representative (mean)."""
    out: dict[str, float] = {}
    for tier, val in scores.items():
        if isinstance(val, (int, float)):
            out[tier] = float(val)
        elif val:
            out[tier] = sum(val) / len(val)
    return out


def evaluate(scores: dict[str, list[float] | float]) -> BandVerdict:
    """Return whether every present tier is in band and ordering holds.

    `scores` maps tier -> score (or list of trial scores). Tiers missing from
    the mapping are treated as not-yet-measured and excluded from convergence.
    """
    rep = _representative(scores)
    # Soft band membership (±ACCEPTABLE_MARGIN); ordering below stays strict.
    in_band = {
        t: config.BANDS[t].contains(s, config.ACCEPTABLE_MARGIN)
        for t, s in rep.items()
        if t in config.BANDS
    }

    present = [t for t in config.ORDERING if t in rep]
    ordering_ok = all(
        rep[present[i]] >= rep[present[i + 1]] for i in range(len(present) - 1)
    )

    all_tiers_present = any(t in rep for t in config.TIERS)
    converged = all_tiers_present and all(in_band.values()) and ordering_ok

    bits = [f"{t}={rep[t]:.3f}{'✓' if in_band.get(t) else '✗'}" for t in config.ORDERING if t in rep]
    detail = "  ".join(bits) + f"  | ordering {'OK' if ordering_ok else 'BROKEN'} (±{config.ACCEPTABLE_MARGIN} soft band)"
    return BandVerdict(in_band=in_band, ordering_ok=ordering_ok, converged=converged, detail=detail)
