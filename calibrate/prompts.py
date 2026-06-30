"""Prompt construction for the constrained editor LLM (Stage 4 / CASE A-B-C).

The editor is never given free rein: it receives the band gap, the alignment
worksheet, verifier counts, and the relevant MODEL_FAILURES patterns, and is
bound by the workflow's guardrails as hard rules.
"""

from __future__ import annotations

from pathlib import Path

GUARDRAILS = """\
HARD RULES (non-negotiable — a violation invalidates the edit):
1. ZERO solution/test-answer leak. Never put reference_solution.diff content,
   solve steps, or expected test outputs into instruction.md or any .md.
2. ALIGNMENT INVARIANT: every verifier test must map to something instruction.md
   actually states (goal / deliverable / result contract / stated step / edge
   case). If a needed test has no instruction basis, ADD that contract to
   instruction.md FIRST (no answer leak), THEN add the test. Never test
   undocumented behaviour.
3. Preserve oracle=1.0 and nop=0.0. Do not edit solution/ or weaken tests/test.sh
   in a way that breaks the gate. The reference solution must still pass every
   test you add.
4. Preserve ordering easy > medium > hard. Edits to one tier must not invert it.
5. Only edit: this tier's instruction.md and tests/_verifier/*.py (add cases).
   Do not touch jobs/, MODEL_FAILURES.md, graphify-out/, or the vault.
6. PYTHON 2.7 SOURCE: tests/_verifier/*.py run under Python 2.7. Write ASCII-only
   characters in those files — NO smart/curly quotes, em/en dashes, ellipses, or
   any other non-ASCII (use plain ' " - ... and ``backticks`` only). A non-ASCII
   byte without a `# -*- coding: utf-8 -*-` header on line 1 is a SyntaxError that
   fails import and breaks the gate. If you must keep a non-ASCII char, ensure the
   file's FIRST line is exactly `# -*- coding: utf-8 -*-`.
"""

CASE_GUIDANCE = {
    "A": (
        "CASE A (too hard, RAISE score): the model is failing — add MINIMAL hints to "
        "instruction.md that clarify intent + the result contract, never the answer or "
        "steps. Ground the hints in the OBSERVED-MODEL-FAILURE evidence and HINTS material "
        "below (what the model actually got wrong) — clarify exactly those misunderstood "
        "contracts. Adding edge cases the model missed is fine, but they go in "
        "tests/_verifier/*.py, never spelled out in instruction.md."
    ),
    "B": (
        "CASE B (too easy, LOWER score): trim instruction.md AGGRESSIVELY THIS ITERATION — "
        "strip it down HARDER than it currently is. Keep ONLY a plain statement of WHAT the "
        "task is and WHAT the deliverable is. DELETE all description, rationale, background, "
        "examples, hints, steps, procedure, signatures, field lists, formats, and any "
        "hand-holding. No 'why', no 'how', no extra info — just task + deliverable in plain "
        "terms. Then ADD more HARD edge-case tests (each instruction-aligned) to pull the "
        "score down. NEVER reveal those tests/edge values in instruction.md. Each iteration "
        "this runs, cut MORE than the last."
    ),
    "C": (
        "CASE C (mixed): calibrate THIS tier toward its band while preserving "
        "easy>medium>hard. Too-high → trim instruction aggressively + add edge-case tests "
        "(no leak); too-low → add hints grounded in the failure evidence (no leak)."
    ),
}


def build_editor_prompt(
    *,
    tier: str,
    tier_dir: Path,
    case: str,
    current_score: float,
    band_lo: float,
    band_hi: float,
    verifier_cases: int,
    floor: int,
    target: int,
    deliverables: list[str],
    test_cases: list[str],
    patterns_excerpt: str,
    hints_excerpt: str,
    failures_excerpt: str = "",
) -> str:
    deliv = "\n".join(f"  - {d}" for d in deliverables) or "  (none extracted)"
    tests = "\n".join(f"  - {t}" for t in test_cases) or "  (none found)"
    need_more = max(0, target - verifier_cases)
    return f"""\
You are calibrating the **{tier}** tier of a Harbor eval task at:
  {tier_dir}

Goal: move the model-scoring reward into [{band_lo}, {band_hi}] while keeping
oracle=1.0 / nop=0.0 and easy>medium>hard.

Current model score: {current_score:.3f}  (target band {band_lo}–{band_hi})
Verifier cases now: {verifier_cases} (floor >{floor}, target >={target}). \
Add at least {need_more} more hard, instruction-aligned cases if below target.

{CASE_GUIDANCE.get(case, CASE_GUIDANCE['C'])}

Instruction deliverables currently stated (alignment source of truth):
{deliv}

Verifier tests currently present:
{tests}

Relevant MODEL_FAILURES patterns to bias new HARD cases toward (state which you used):
{patterns_excerpt}

OBSERVED model-failure evidence for THIS family (what the model actually got wrong;
use for CASE A to target the right clarifications — do NOT leak answers):
{failures_excerpt or "(none recorded yet)"}

HINTS / edge-case material for this family (use for CASE A; do NOT leak answers):
{hints_excerpt}

{GUARDRAILS}

Make the edits now using your file tools. When done, output a short summary:
the case applied, files changed, which MODEL_FAILURES pattern(s) each new test
targets, and confirm the alignment + no-leak rules held.
"""


def build_test_augment_prompt(
    *,
    tier: str,
    tier_dir: Path,
    verifier_cases: int,
    floor: int,
    target: int,
    deliverables: list[str],
    test_cases: list[str],
    patterns_excerpt: str,
) -> str:
    """Pre-run gate: add verifier cases ONLY (no instruction change) until the
    tier exceeds the pre-run floor. New cases must be task/deliverable-aligned
    and must NOT be leaked into instruction.md."""
    deliv = "\n".join(f"  - {d}" for d in deliverables) or "  (none extracted)"
    tests = "\n".join(f"  - {t}" for t in test_cases) or "  (none found)"
    need_more = max(1, target - verifier_cases)
    return f"""\
You are hardening the VERIFIER of the **{tier}** tier of a Harbor eval task at:
  {tier_dir}

This tier has only {verifier_cases} effective verifier cases. Before it can be
scored it must have strictly MORE than {floor} (aim for >{target}). Add at least
{need_more} NEW hard test cases to tests/_verifier/*.py.

HARD RULES (a violation invalidates the edit):
1. Edit ONLY tests/_verifier/*.py. Do NOT touch instruction.md, solution/, or
   tests/test.sh.
2. ZERO leak: do not reveal the new cases, their inputs, edge values, or expected
   outputs in instruction.md or any .md — they stay in the verifier only.
3. Every new case must map to something instruction.md already states (the task /
   a deliverable / the result contract). If a case needs a contract the
   instruction does not state, SKIP it — do not invent undocumented behaviour and
   do not add it to the instruction here (that is a separate CASE-A step).
4. Preserve oracle=1.0 and nop=0.0: the reference solution must still pass every
   case you add, and a no-op must still fail. Add hard edge cases, not impossible
   ones.
5. PYTHON 2.7 SOURCE: these files run under Python 2.7. Use ASCII-only characters
   (NO smart/curly quotes, em/en dashes, ellipses, or other non-ASCII; plain
   ' " - ... and ``backticks`` only). A non-ASCII byte without a
   `# -*- coding: utf-8 -*-` header on line 1 is a SyntaxError that breaks the gate.

Instruction deliverables (alignment source of truth — every new case maps to one):
{deliv}

Verifier tests currently present:
{tests}

Bias new HARD cases toward these MODEL_FAILURES patterns (state which you used):
{patterns_excerpt}

Make the edits now using your file tools. When done, output a short summary: how
many cases you added, which deliverable + MODEL_FAILURES pattern each targets, and
confirm rules 1–4 held.
"""
