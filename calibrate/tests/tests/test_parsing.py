"""Unit tests for the deterministic core, run against real jobs/ fixtures.

These spend nothing (no Harbor, no editor) — they parse existing job dirs and
exercise band/verifier/classify logic. Run with: python -m pytest calibrate/tests
"""

from __future__ import annotations

from pathlib import Path

import pytest

from calibrate import bands, classify, config, resultparse, verifiercount
from calibrate.discover import find

REPO = config.REPO_ROOT
FIXTURE_JOB = REPO / "jobs" / "2026-06-08__18-50-16"


def test_tier_of():
    assert resultparse.tier_of("easy__YXfGnB6") == "easy"
    assert resultparse.tier_of("hard__jrbpDLr") == "hard"
    assert resultparse.tier_of("weird__x") is None


@pytest.mark.skipif(not FIXTURE_JOB.exists(), reason="fixture job dir absent")
def test_resultparse_real_job():
    rr = resultparse.parse(FIXTURE_JOB)
    means = rr.mean_scores()
    assert means.get("easy") == 1.0
    assert means.get("hard") == 0.0
    assert rr.cost_usd > 0
    # medium errored with CancelledError in this job
    assert rr.tier_exceptions.get("medium") == "CancelledError"


@pytest.mark.skipif(not FIXTURE_JOB.exists(), reason="fixture job dir absent")
def test_classify_marks_cancelled_as_blocking():
    rr = resultparse.parse(FIXTURE_JOB)
    rc = classify.classify(rr)
    assert rc.per_tier["medium"].kind == "env_ourside"
    assert rc.per_tier["medium"].blocking is True
    # easy completed at 1.0 -> ok, not a model failure
    assert rc.per_tier["easy"].kind == "ok"


def test_bands_membership_and_ordering():
    v = bands.evaluate({"easy": 0.8, "medium": 0.6, "hard": 0.3})
    assert v.in_band == {"easy": True, "medium": True, "hard": True}
    assert v.ordering_ok is True
    assert v.converged is True

    # easy 0.4 is below the soft lower bound (0.7 - 0.15 = 0.55) -> out of band
    v2 = bands.evaluate({"easy": 0.4, "medium": 0.6, "hard": 0.3})
    assert v2.converged is False
    assert v2.in_band["easy"] is False


def test_soft_margin_accepts_near_misses_but_keeps_ordering_strict():
    # 0.95 is outside the strict easy band (0.7-0.9) but inside the ±0.15 soft band
    assert config.BANDS["easy"].contains(0.95, config.ACCEPTABLE_MARGIN)
    assert not config.BANDS["easy"].contains(0.95)  # strict
    # all within soft bands AND strictly ordered -> converged
    v = bands.evaluate({"easy": 0.95, "medium": 0.6, "hard": 0.3})
    assert v.converged is True
    # within soft bands but ordering NOT strict (easy == medium) -> not converged
    v2 = bands.evaluate({"easy": 0.6, "medium": 0.6, "hard": 0.3})
    assert v2.ordering_ok is False
    assert v2.converged is False


def test_band_definitions():
    assert config.BANDS["easy"].contains(0.7)
    assert config.BANDS["easy"].contains(0.9)
    assert not config.BANDS["easy"].contains(0.69)        # strict, no margin
    assert config.BANDS["easy"].contains(0.69, config.ACCEPTABLE_MARGIN)  # soft
    assert config.BANDS["hard"].contains(0.0)
    # soft bounds clamp to [0,1]
    assert config.BANDS["hard"].soft_lo() == 0.0
    assert config.BANDS["easy"].soft_hi() <= 1.0


@pytest.mark.skipif(not (REPO / "family-c9f548ee").exists(), reason="family absent")
def test_verifier_count_family():
    fams = find(["family-c9f548ee"], repo_root=REPO)
    assert fams and fams[0].complete
    counts = verifiercount.count(fams[0].tiers)
    # every tier should report a non-negative effective case count
    for tier in config.TIERS:
        assert counts[tier].effective_cases >= 0
