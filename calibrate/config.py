"""Static configuration for the calibration harness.

Everything here is data, not behaviour: target score bands, the cost cap,
the catalog of failure classes, and default Harbor agent/model names. Keeping
it in one place means the policy knobs live apart from the logic that reads
them.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

# --- repo layout -----------------------------------------------------------
# The package lives at <repo>/calibrate/, so the repo root is its parent.
REPO_ROOT = Path(__file__).resolve().parent.parent
JOBS_DIRNAME = "jobs"
MODEL_FAILURES = "MODEL_FAILURES.md"
TIERS = ("easy", "medium", "hard")


# --- target score bands (GOAL in workflow.txt) -----------------------------
# Scores within this margin of a band edge are still acceptable. The bands are
# soft targets; only the easy>medium>hard ORDERING is strict.
ACCEPTABLE_MARGIN = 0.15


@dataclass(frozen=True)
class Band:
    lo: float
    hi: float

    def contains(self, score: float, margin: float = 0.0) -> bool:
        return self.soft_lo(margin) <= score <= self.soft_hi(margin)

    def soft_lo(self, margin: float = ACCEPTABLE_MARGIN) -> float:
        return max(0.0, self.lo - margin)

    def soft_hi(self, margin: float = ACCEPTABLE_MARGIN) -> float:
        return min(1.0, self.hi + margin)


BANDS: dict[str, Band] = {
    "easy": Band(0.7, 0.9),
    "medium": Band(0.5, 0.7),
    "hard": Band(0.0, 0.5),
}

# Ordering invariant the calibration must preserve.
ORDERING = ("easy", "medium", "hard")  # strictly decreasing representative score


# --- run control defaults --------------------------------------------------
DEFAULT_AGENT = "terminus-2"          # model-scoring agent (workflow.txt)
DEFAULT_MODEL = "claude-opus-4-7"     # model-scoring model
ORACLE_AGENT = "oracle"               # must score 1.0
NOP_AGENT = "nop"                     # must score 0.0
DEFAULT_MAX_ITER = 3                  # auto-loop iterations
HARD_MAX_ITER = 5                     # hard cap regardless of request
DEFAULT_COST_CAP_USD = 15.0           # per-family cumulative spend cap
DEFAULT_TRIALS = 1                    # scoring trials per tier per iteration

# Editor (LLM-in-the-loop) defaults.
EDITOR_CLI = "claude"
EDITOR_ALLOWED_TOOLS = "Read,Edit,Write,Bash,Glob,Grep"


# --- verifier-count floor (Stage 4b) ---------------------------------------
VERIFIER_FLOOR = 6        # strictly greater-than this many cases required
VERIFIER_TARGET = 9       # preferred
VERIFIER_IDEAL = 20       # best case

# --- pre-run verifier gate -------------------------------------------------
# Checked BEFORE every model-scoring Harbor run: each tier must have strictly
# MORE than this many effective cases; aim for VERIFIER_PRERUN_TARGET (>20 is
# best). If a tier is at/below the floor, the editor adds hard, task/deliverable
# aligned cases to tests/_verifier/*.py — NEVER leaking them into instruction.md.
VERIFIER_PRERUN_FLOOR = 9    # require effective_cases > 9 before scoring
VERIFIER_PRERUN_TARGET = 20  # best case (>20 ideal)


# --- failure-class catalog (Stage 3) ---------------------------------------
# Every class here is an environment / our-side error and is EXCLUDED from the
# genuine model-failure catalog. A trial that simply completed with a low score
# (no exception, no infra hit) is the genuine model failure.
ENV_OURSIDE_EXCEPTIONS = {
    "AgentTimeoutError",
    "VerifierTimeoutError",
    "VerifierOutputParseError",
    "RewardFileEmptyError",
    "RewardFileNotFoundError",
    "AgentNotFound",
    "CancelledError",
}

# Regexes scanned in job.log for infra failures that may not surface as a
# named exception class in result.json.
JOBLOG_INFRA_PATTERNS = [
    r"DecodeError: Wrong wire type",       # protobuf
    r"protobuf",
    r"failed to build|build failed|env-build",
    r"docker(?:d)?[^\n]*error",
    r"RuntimeError",
    r"semgrep[^\n]*skipp",                 # semgrep skipping tests/
]
