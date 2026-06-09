"""Artifacts: calibration_report.md, md skeletons, TODO checklist, state.json.

State is a plain JSON-serialisable dict so it round-trips across invocations
(resume). The report renders that same state as human-readable markdown.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from . import config


# --- MODEL_FAILURES patterns + HINTS material (editor inputs) --------------
def load_patterns_excerpt(repo_root: Path = config.REPO_ROOT, max_chars: int = 2500) -> str:
    mf = repo_root / config.MODEL_FAILURES
    if not mf.is_file():
        return "(MODEL_FAILURES.md not found)"
    text = mf.read_text(encoding="utf-8", errors="replace")
    # grab the "### N. <title>" headers + their first line
    out: list[str] = []
    for m in re.finditer(r"^### (\d+\.[^\n]+)\n([^\n]*)", text, re.MULTILINE):
        out.append(f"#{m.group(1).strip()} — {m.group(2).strip()}")
    excerpt = "\n".join(out) or text[:max_chars]
    return excerpt[:max_chars]


def hints_path(family) -> Path:
    return family.path / f"HINTS_{family.name}.md"


def model_failures_path(family) -> Path:
    return family.path / f"MODEL_FAILURES_{family.name}.md"


def load_hints(family, max_chars: int = 2500) -> str:
    p = hints_path(family)
    if p.is_file():
        # CASE A reads the END of the file: the freshest per-iteration material.
        text = p.read_text(encoding="utf-8", errors="replace")
        return text[-max_chars:] if len(text) > max_chars else text
    return "(no HINTS file yet)"


def load_model_failures(family, max_chars: int = 2500) -> str:
    """Per-family observed model failures (NOT the global catalog) — CASE A
    evidence so the editor knows what the model actually got wrong."""
    p = model_failures_path(family)
    if p.is_file():
        text = p.read_text(encoding="utf-8", errors="replace")
        return text[-max_chars:] if len(text) > max_chars else text
    return "(no per-family MODEL_FAILURES file yet)"


# --- skeletons -------------------------------------------------------------
def write_skeletons(family) -> list[Path]:
    written = []
    mf = model_failures_path(family)
    if not mf.exists():
        mf.write_text(
            f"# MODEL_FAILURES_{family.name}.md\n\n"
            "Genuine model-failure patterns observed for this family (fold into "
            "MODEL_FAILURES.md patterns #1–#7). Evidence: each tier's "
            "verifier/test-stdout.txt + agent/episode-N/response.txt.\n\n"
            "## easy\n- (pattern + evidence)\n\n## medium\n- \n\n## hard\n- \n\n"
            "> NO solution/test-answer leak in this file.\n",
            encoding="utf-8",
        )
        written.append(mf)
    hf = hints_path(family)
    if not hf.exists():
        hf.write_text(
            f"# HINTS_{family.name}.md\n\n"
            "Hints + edge cases that clarify the contract (used for CASE A to "
            "raise score). NEVER reveal the answer or steps.\n\n"
            "## easy\n- \n\n## medium\n- \n\n## hard\n- \n",
            encoding="utf-8",
        )
        written.append(hf)
    return written


# --- per-iteration evidence (Trigger: update failures+hints every iteration) -
def _append(path: Path, text: str) -> None:
    with path.open("a", encoding="utf-8") as f:
        f.write(text)


def _job_stamp(job_dir) -> str:
    try:
        return Path(job_dir).name
    except Exception:  # noqa: BLE001
        return "iteration"


def _themes_from_tests(failing: list[str]) -> list[str]:
    """Turn failing-test identifiers into human contract themes (NO answers).

    ``f.py::test_rejects_negative_amount`` -> ``rejects negative amount``. Only
    test *names* are used (contract descriptions), never agent output or values.
    """
    out: list[str] = []
    seen: set[str] = set()
    for line in failing:
        for m in re.finditer(r"test_([a-zA-Z0-9_]+)", line):
            theme = m.group(1).replace("_", " ").strip()
            if theme and theme not in seen:
                seen.add(theme)
                out.append(theme)
    return out


def append_iteration_evidence(family, *, iter_no: int, job_dir, evidence: dict, scores: dict) -> tuple[Path, Path]:
    """Append this iteration's mined evidence to the per-family failures + hints
    files. Called EVERY iteration. MODEL_FAILURES_<fam>.md gets the raw failure
    evidence (failing tests + agent output); HINTS_<fam>.md gets only contract
    *themes* derived from test names (never agent code) so CASE A has fresh,
    non-leaking material to draw hints from.
    """
    write_skeletons(family)  # ensure both files exist
    mf = model_failures_path(family)
    hf = hints_path(family)
    stamp = _job_stamp(job_dir)

    mlines = [f"\n## iter {iter_no} — job {stamp}"]
    hlines = [f"\n## candidate clarifications from iter {iter_no} (job {stamp}) — turn into NON-LEAKING hints"]
    any_theme = False
    for tier in config.TIERS:
        ev = evidence.get(tier)
        if ev is None:
            continue
        sc = scores.get(tier)
        scs = f"{sc:.3f}" if sc is not None else "—"
        mlines.append(f"### {tier} (score {scs}, reward {ev.reward})")
        if ev.failing_tests:
            mlines.append("- failing / observed in verifier:")
            for t in ev.failing_tests[:12]:
                mlines.append(f"  - `{t}`")
        if ev.agent_excerpt:
            ex = " ".join(ev.agent_excerpt.split())[:500]
            mlines.append(f"- agent final output (evidence — do NOT leak into instruction): {ex}")
        if not ev.failing_tests and not ev.agent_excerpt:
            mlines.append("- (no verifier/agent evidence captured this run)")

        themes = _themes_from_tests(ev.failing_tests)
        if themes:
            any_theme = True
            hlines.append(f"### {tier}")
            for th in themes[:10]:
                hlines.append(f"- contract the model missed: {th}")

    _append(mf, "\n".join(mlines) + "\n")
    if any_theme:
        _append(hf, "\n".join(hlines) + "\n")
    return mf, hf


# --- CLAUDE.md convergence log (Trigger: in-range -> end loop + update docs) -
CLAUDE_MD = "CLAUDE.md"
_CONV_HEADER = "## 🤖 Auto-calibration convergence log (managed by calibrate/)"


def _convergence_entry(family, state: dict) -> str:
    iters = state.get("iterations", []) or []
    last = iters[-1] if iters else {}
    scores = last.get("scores", {}) or {}
    counts = last.get("verifier_counts", {}) or {}

    def sc(t: str) -> str:
        return f"{scores[t]:.3f}" if t in scores else "—"

    def cc(t: str):
        return counts.get(t, "?")

    return (
        f"- **{family.name}** converged after {len(iters)} iter "
        f"(cost ${state.get('cumulative_cost_usd', 0.0):.2f}): "
        f"easy={sc('easy')} medium={sc('medium')} hard={sc('hard')}; "
        f"verifier cases easy/med/hard = {cc('easy')}/{cc('medium')}/{cc('hard')} "
        f"(pre-run floor >{config.VERIFIER_PRERUN_FLOOR}); "
        f"bands easy {config.BANDS['easy'].lo}-{config.BANDS['easy'].hi}, "
        f"medium {config.BANDS['medium'].lo}-{config.BANDS['medium'].hi}, "
        f"hard {config.BANDS['hard'].lo}-{config.BANDS['hard'].hi}; ordering easy>medium>hard preserved."
    )


def append_claude_md_convergence(repo_root, family, state: dict) -> Path | None:
    """On convergence, record a one-line per-family summary in the project
    CLAUDE.md under a managed section. Idempotent: re-running replaces the
    family's prior line rather than duplicating it. Never edits anything else.
    """
    p = Path(repo_root) / CLAUDE_MD
    if not p.is_file():
        return None
    text = p.read_text(encoding="utf-8", errors="replace")
    entry = _convergence_entry(family, state)
    marker = f"- **{family.name}** converged"

    if _CONV_HEADER not in text:
        block = (
            "\n\n---\n\n"
            f"{_CONV_HEADER}\n\n"
            "_Appended automatically when a family's tiers land in their score bands. "
            "One line per family; do not hand-edit._\n\n"
            f"{entry}\n"
        )
        p.write_text(text.rstrip() + block + "\n", encoding="utf-8")
        return p

    # drop any prior line for this family, then append the fresh one at the end
    kept = [ln for ln in text.splitlines() if not ln.startswith(marker)]
    new_text = "\n".join(kept).rstrip() + "\n" + entry + "\n"
    p.write_text(new_text, encoding="utf-8")
    return p


# --- state -----------------------------------------------------------------
def state_path(family) -> Path:
    return family.path / "calibration_state.json"


def load_state(family) -> dict:
    p = state_path(family)
    if p.is_file():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            pass
    return {"family": family.name, "iterations": [], "flagged": None, "cumulative_cost_usd": 0.0}


def save_state(family, state: dict) -> Path:
    p = state_path(family)
    p.write_text(json.dumps(state, indent=2), encoding="utf-8")
    return p


# --- report ----------------------------------------------------------------
def _todo_lines(state: dict) -> list[str]:
    todos: list[str] = []
    last = state["iterations"][-1] if state["iterations"] else {}
    counts = last.get("verifier_counts", {})
    scores = last.get("scores", {})
    for tier in config.TIERS:
        c = counts.get(tier)
        if c is not None and c <= config.VERIFIER_PRERUN_FLOOR:
            todos.append(
                f"[ ] {tier}: verifier has {c} cases (≤ pre-run floor {config.VERIFIER_PRERUN_FLOOR}) — "
                f"add ≥{max(1, config.VERIFIER_PRERUN_TARGET - c)} HARD task-aligned cases "
                "(bias to MODEL_FAILURES #1–#7; state which; never leak into instruction.md)."
            )
        s = scores.get(tier)
        if s is None:
            continue
        band = config.BANDS[tier]
        if s > band.soft_hi():
            todos.append(f"[ ] {tier}: score {s:.3f} > soft band hi {band.soft_hi():.2f} (±{config.ACCEPTABLE_MARGIN}) — CASE B/C: trim instruction + add edge cases.")
        elif s < band.soft_lo():
            todos.append(f"[ ] {tier}: score {s:.3f} < soft band lo {band.soft_lo():.2f} (±{config.ACCEPTABLE_MARGIN}) — CASE A: add hints (no leak).")
    return todos or ["[x] all tiers in band — no calibration action needed."]


def write_report(family, state: dict, alignment: dict) -> Path:
    iters = state["iterations"]
    last = iters[-1] if iters else {}
    lines: list[str] = [
        f"# Calibration report — {family.name}",
        "",
        f"- Flagged: **{state.get('flagged') or 'no'}**",
        f"- Cumulative cost: **${state.get('cumulative_cost_usd', 0.0):.2f}** (cap ${config.DEFAULT_COST_CAP_USD})",
        f"- Iterations run: {len(iters)}",
        "",
        "## Score history (per iteration)",
        "",
        "| iter | easy | medium | hard | ordering | in-band | cost $ |",
        "|---|---|---|---|---|---|---|",
    ]
    for i, it in enumerate(iters, 1):
        sc = it.get("scores", {})
        def g(t):
            return f"{sc[t]:.3f}" if t in sc else "—"
        lines.append(
            f"| {i} | {g('easy')} | {g('medium')} | {g('hard')} | "
            f"{'OK' if it.get('ordering_ok') else 'BROKEN'} | "
            f"{'yes' if it.get('converged') else 'no'} | {it.get('cost_usd', 0.0):.2f} |"
        )

    lines += [
        "",
        f"## Verifier counts (pre-run floor >{config.VERIFIER_PRERUN_FLOOR}, target >{config.VERIFIER_PRERUN_TARGET})",
        "",
    ]
    for tier, c in (last.get("verifier_counts", {}) or {}).items():
        flag = " ⚠ BELOW PRE-RUN FLOOR" if c <= config.VERIFIER_PRERUN_FLOOR else ""
        lines.append(f"- {tier}: {c} cases{flag}")

    lines += ["", "## Error classification (Stage 3)", ""]
    for tier, info in (last.get("classification", {}) or {}).items():
        lines.append(f"- {tier}: {info}")

    lines += ["", "## TODO checklist (judgment actions)", ""]
    lines += _todo_lines(state)

    lines += ["", "## Alignment worksheet (Stage 3.5 — fill test → instruction item)", ""]
    for tier, ta in alignment.items():
        lines.append(f"### {tier}")
        lines.append("Instruction deliverables (source of truth):")
        for d in ta.deliverables[:25]:
            lines.append(f"  - {d}")
        lines.append("")
        lines.append("| verifier test | maps to instruction item? (fill) | in-scope? |")
        lines.append("|---|---|---|")
        for t in ta.test_cases:
            lines.append(f"| {t} |  |  |")
        lines.append("")

    p = family.path / f"calibration_report_{family.name}.md"
    p.write_text("\n".join(lines), encoding="utf-8")
    return p
