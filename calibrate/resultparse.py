"""Parse a Harbor ``jobs/<TS>/result.json`` into a structured RunResult.

The schema we rely on (confirmed against real job dirs)::

    stats.n_completed_trials / n_errored_trials / n_cancelled_trials
    stats.cost_usd, n_input_tokens, n_cache_tokens, n_output_tokens
    stats.evals.<eval_name>.reward_stats.reward  -> {score_str: [trial_id,...]}
    stats.evals.<eval_name>.exception_stats.<ErrorClass> -> [trial_id,...]

Trial ids are prefixed by tier: ``easy__YXfGnB6`` / ``medium__..`` / ``hard__..``.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import config


def tier_of(trial_id: str) -> str | None:
    for tier in config.TIERS:
        if trial_id.startswith(tier + "__") or trial_id == tier:
            return tier
    return None


@dataclass
class RunResult:
    job_dir: Path
    # tier -> list of reward scores (one entry per trial of that tier)
    tier_scores: dict[str, list[float]] = field(default_factory=dict)
    # tier -> exception class name, for trials that errored
    tier_exceptions: dict[str, str] = field(default_factory=dict)
    cost_usd: float = 0.0
    n_input_tokens: int = 0
    n_output_tokens: int = 0
    n_cache_tokens: int = 0
    n_completed: int = 0
    n_errored: int = 0
    n_cancelled: int = 0

    def mean_scores(self) -> dict[str, float]:
        return {t: sum(v) / len(v) for t, v in self.tier_scores.items() if v}


def parse(job_dir: str | Path) -> RunResult:
    job_dir = Path(job_dir)
    data = json.loads((job_dir / "result.json").read_text(encoding="utf-8"))
    stats = data.get("stats", {})

    rr = RunResult(
        job_dir=job_dir,
        cost_usd=float(stats.get("cost_usd", 0.0) or 0.0),
        n_input_tokens=int(stats.get("n_input_tokens", 0) or 0),
        n_output_tokens=int(stats.get("n_output_tokens", 0) or 0),
        n_cache_tokens=int(stats.get("n_cache_tokens", 0) or 0),
        n_completed=int(stats.get("n_completed_trials", 0) or 0),
        n_errored=int(stats.get("n_errored_trials", 0) or 0),
        n_cancelled=int(stats.get("n_cancelled_trials", 0) or 0),
    )

    for eval_block in stats.get("evals", {}).values():
        reward_map = (eval_block.get("reward_stats", {}) or {}).get("reward", {}) or {}
        for score_str, trials in reward_map.items():
            try:
                score = float(score_str)
            except (TypeError, ValueError):
                continue
            for trial_id in trials or []:
                tier = tier_of(trial_id)
                if tier:
                    rr.tier_scores.setdefault(tier, []).append(score)

        for exc_class, trials in (eval_block.get("exception_stats", {}) or {}).items():
            for trial_id in trials or []:
                tier = tier_of(trial_id)
                if tier:
                    rr.tier_exceptions[tier] = exc_class

    return rr


# --- per-trial failure evidence (feeds MODEL_FAILURES_<fam> + HINTS_<fam>) --
@dataclass
class TierEvidence:
    """What the model actually did wrong on a tier, mined from its trial dir."""

    tier: str
    reward: float | None = None
    failing_tests: list[str] = field(default_factory=list)
    verifier_excerpt: str = ""
    agent_excerpt: str = ""


_FAIL_LINE = re.compile(
    r"(FAILED|AssertionError|^E\s|Traceback|REWARD\s*=\s*0(?:\.0+)?\b|\bFAIL\b)",
    re.IGNORECASE,
)


def _read_text(path: Path, max_chars: int) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")[:max_chars]
    except Exception:  # noqa: BLE001
        return ""


def _failing_lines(stdout: str, limit: int = 30) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for raw in stdout.splitlines():
        s = raw.strip()
        if not s or not _FAIL_LINE.search(s):
            continue
        s = s[:200]
        if s not in seen:
            seen.add(s)
            out.append(s)
        if len(out) >= limit:
            break
    return out


def _agent_excerpt(agent_dir: Path, max_chars: int = 1500) -> str:
    """Best-effort final agent output, robust across agent/job layouts."""
    eps = sorted(agent_dir.glob("episode-*/response.txt"))
    if eps:
        return _read_text(eps[-1], max_chars).strip()
    traj = agent_dir / "trajectory.json"
    if traj.is_file():
        try:
            data = json.loads(traj.read_text(encoding="utf-8", errors="replace"))
            steps = data.get("steps", []) or []
            for step in reversed(steps):
                if step.get("source") in ("assistant", "agent", "model"):
                    return str(step.get("message", ""))[:max_chars].strip()
            if steps:
                return str(steps[-1].get("message", ""))[:max_chars].strip()
        except Exception:  # noqa: BLE001
            pass
    panes = sorted(agent_dir.glob("*.pane"))
    if panes:
        return _read_text(panes[-1], 8000)[-max_chars:].strip()
    return ""


def extract_evidence(job_dir: str | Path) -> dict[str, TierEvidence]:
    """Mine per-tier failure evidence from a Harbor job dir.

    For every ``<tier>__<id>/`` trial dir: the failing/observed verifier lines
    and reward from ``verifier/``, plus a trimmed excerpt of the agent's final
    output. Defensive — missing files yield empty fields, never an exception.
    """
    job_dir = Path(job_dir)
    out: dict[str, TierEvidence] = {}
    if not job_dir.is_dir():
        return out
    for sub in sorted(job_dir.iterdir()):
        if not sub.is_dir():
            continue
        tier = tier_of(sub.name)
        if not tier:
            continue
        ev = out.setdefault(tier, TierEvidence(tier=tier))
        vdir = sub / "verifier"
        stdout = _read_text(vdir / "test-stdout.txt", 8000)
        if stdout:
            for line in _failing_lines(stdout):
                if line not in ev.failing_tests:
                    ev.failing_tests.append(line)
            if not ev.verifier_excerpt:
                ev.verifier_excerpt = stdout[-1500:]
        rtxt = _read_text(vdir / "reward.txt", 50).strip()
        if rtxt and ev.reward is None:
            try:
                ev.reward = float(rtxt)
            except ValueError:
                pass
        adir = sub / "agent"
        if adir.is_dir() and not ev.agent_excerpt:
            ev.agent_excerpt = _agent_excerpt(adir)
    return out
