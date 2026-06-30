"""Stage 5 orchestration: the per-family auto-loop.

Per iteration: score (Stage 3) -> classify -> count + align (3.5/4b) -> band
verdict. Converged -> stop. Otherwise invoke the editor (Stage 4 CASE A/B/C),
re-gate oracle/nop, and loop. Stop on converged / cost>cap / max-iter, flagging
the family with full metadata on the latter two (or on a broken gate / env
error).

``dry_run`` does ALL static analysis (Stage 1, 3.5, 4b) and prints the Harbor
commands it *would* run, but spends nothing (no Harbor, no editor).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from . import (
    align,
    bands,
    classify,
    config,
    editor,
    gate,
    harborrun,
    prompts,
    report,
    resultparse,
    staticcheck,
    verifiercount,
)
from .discover import Family


@dataclass
class Options:
    agent: str = config.DEFAULT_AGENT
    model: str = config.DEFAULT_MODEL
    max_iter: int = config.DEFAULT_MAX_ITER
    cost_cap: float = config.DEFAULT_COST_CAP_USD
    trials: int = config.DEFAULT_TRIALS
    repo_root: Path = config.REPO_ROOT
    run: bool = False          # actually spend (Harbor + editor)
    tiers: tuple[str, ...] = config.TIERS

    @property
    def dry_run(self) -> bool:
        return not self.run


def _case_for(tier: str, score: float) -> str | None:
    # Soft bands: only calibrate a tier whose score is outside band ± margin.
    band = config.BANDS[tier]
    if score < band.soft_lo():
        return "A"   # raise
    if score > band.soft_hi():
        return "B"   # lower
    return None      # within acceptable margin


def _log(msg: str) -> None:
    print(f"[calibrate] {msg}", flush=True)


def _ensure_verifier_floor(family: Family, opts: Options, state: dict, alignment: dict, patterns: str) -> list[dict]:
    """Pre-run gate: before scoring, every tier must have strictly MORE than
    ``VERIFIER_PRERUN_FLOOR`` effective cases (aim ``VERIFIER_PRERUN_TARGET``).
    Tiers at/below the floor get hard, task-aligned cases added by the editor
    (tests only — never instruction.md, never leaked). Re-gates after any edit.

    Mutates ``state['cumulative_cost_usd']`` and may set ``state['flagged']``
    (``cost>cap`` / ``gate-broke-after-edit``). Returns edit records.
    """
    edits: list[dict] = []
    counts = {t: c.effective_cases for t, c in verifiercount.count(family.tiers).items()}
    need = {t: n for t, n in counts.items() if t in opts.tiers and n <= config.VERIFIER_PRERUN_FLOOR}
    if not need:
        return edits

    for tier, n in need.items():
        if state["cumulative_cost_usd"] >= opts.cost_cap:
            state["flagged"] = "cost>cap"
            return edits
        ta = alignment.get(tier)
        prompt = prompts.build_test_augment_prompt(
            tier=tier,
            tier_dir=family.tiers[tier],
            verifier_cases=n,
            floor=config.VERIFIER_PRERUN_FLOOR,
            target=config.VERIFIER_PRERUN_TARGET,
            deliverables=ta.deliverables if ta else [],
            test_cases=ta.test_cases if ta else [],
            patterns_excerpt=patterns,
        )
        er = editor.apply_edit(prompt, cwd=family.tiers[tier])
        state["cumulative_cost_usd"] += er.cost_usd
        edits.append({
            "tier": tier, "kind": "prerun-verifier-augment", "from_cases": n,
            "cost_usd": er.cost_usd, "summary": er.summary, "error": er.error,
        })
        _log(f"{family.name} pre-run verifier augment {tier} ({n} cases ≤ floor {config.VERIFIER_PRERUN_FLOOR}) cost=${er.cost_usd:.2f}")

    # re-gate after adding cases: oracle=1.0 / nop=0.0 must still hold
    g = gate.check(family.path, repo_root=opts.repo_root)
    state["cumulative_cost_usd"] += g.cost
    if not g.passed:
        state["flagged"] = "gate-broke-after-edit"
        state["gate_failures"] = g.failures
        _log(f"{family.name} GATE BROKE after pre-run verifier augment: {g.failures}")
    return edits


def calibrate_family(family: Family, opts: Options) -> dict:
    state = report.load_state(family)
    state["family"] = family.name

    # --- Stage 1: static -----------------------------------------------------
    fs = staticcheck.check(family.tiers)
    state["static"] = {t: ts.issues for t, ts in fs.per_tier.items()}
    _log(f"{family.name} static: {fs.summary()}")
    if not family.complete:
        state["flagged"] = "incomplete-family"
    missing_required = any(
        any(i.startswith(("missing file", "missing dir", "empty file")) for i in ts.issues)
        for ts in fs.per_tier.values()
    )
    if missing_required:
        state["flagged"] = state.get("flagged") or "static-unfixable"

    alignment = align.extract(family.tiers)
    counts = {t: c.effective_cases for t, c in verifiercount.count(family.tiers).items()}

    # --- DRY RUN: static-only, print planned commands ------------------------
    if opts.dry_run:
        planned = {}
        for tier, tdir in family.tiers.items():
            planned[tier] = {
                "oracle": harborrun.build_cmd(tdir, config.ORACLE_AGENT, None),
                "nop": harborrun.build_cmd(tdir, config.NOP_AGENT, None),
                "score": harborrun.build_cmd(tdir, opts.agent, opts.model),
            }
        state["iterations"].append({
            "kind": "dry-run-static",
            "scores": {},
            "verifier_counts": counts,
            "classification": {},
            "ordering_ok": None,
            "converged": False,
            "cost_usd": 0.0,
            "planned_commands": planned,
        })
        report.write_skeletons(family)
        rp = report.write_report(family, state, alignment)
        report.save_state(family, state)
        _log(f"{family.name} dry-run report: {rp}")
        return state

    # --- Stage 2: oracle/nop gate (hard) -------------------------------------
    if state.get("flagged"):
        report.save_state(family, state)
        _log(f"{family.name} halted before gate: {state['flagged']}")
        return state

    g = gate.check(family.path, repo_root=opts.repo_root)
    state["cumulative_cost_usd"] = state.get("cumulative_cost_usd", 0.0) + g.cost
    if not g.passed:
        state["flagged"] = "gate-red"
        state["gate_failures"] = g.failures
        report.write_report(family, state, alignment)
        report.save_state(family, state)
        _log(f"{family.name} GATE RED: {g.failures}")
        return state
    _log(f"{family.name} gate green (oracle=1.0 / nop=0.0)")

    # --- Stages 3-5: measure / edit loop -------------------------------------
    patterns = report.load_patterns_excerpt(opts.repo_root)
    for it in range(1, min(opts.max_iter, config.HARD_MAX_ITER) + 1):
        if state["cumulative_cost_usd"] >= opts.cost_cap:
            state["flagged"] = "cost>cap"
            break

        # Pre-run gate: ensure every tier has > floor verifier cases before scoring.
        prerun_edits = _ensure_verifier_floor(family, opts, state, alignment, patterns)
        if state.get("flagged") in ("cost>cap", "gate-broke-after-edit"):
            if prerun_edits:
                state["iterations"].append({
                    "kind": "prerun-verifier-augment", "edits": prerun_edits,
                    "verifier_counts": {t: c.effective_cases for t, c in verifiercount.count(family.tiers).items()},
                })
            break
        if prerun_edits:
            alignment = align.extract(family.tiers)  # tests changed

        inv = harborrun.run(family.path, agent=opts.agent, model=opts.model, repo_root=opts.repo_root)
        if not inv.job_dir:
            state["flagged"] = "score-run-no-jobdir"
            break
        rr = resultparse.parse(inv.job_dir)
        rc = classify.classify(rr)
        state["cumulative_cost_usd"] += rr.cost_usd
        verdict = bands.evaluate(rr.tier_scores)
        counts = {t: c.effective_cases for t, c in verifiercount.count(family.tiers).items()}

        iteration = {
            "kind": "score",
            "job_dir": str(inv.job_dir),
            "scores": rr.mean_scores(),
            "verifier_counts": counts,
            "classification": {t: c.detail for t, c in rc.per_tier.items()},
            "ordering_ok": verdict.ordering_ok,
            "converged": verdict.converged,
            "cost_usd": rr.cost_usd,
            "tokens": {"in": rr.n_input_tokens, "out": rr.n_output_tokens, "cache": rr.n_cache_tokens},
            "prerun_edits": prerun_edits,
            "edits": [],
        }
        _log(f"{family.name} iter {it}: {verdict.detail}  cost=${rr.cost_usd:.2f} cum=${state['cumulative_cost_usd']:.2f}")

        # Update per-family failures + hints from THIS iteration's evidence.
        try:
            evidence = resultparse.extract_evidence(inv.job_dir)
            mf, hf = report.append_iteration_evidence(
                family, iter_no=it, job_dir=inv.job_dir, evidence=evidence, scores=rr.mean_scores(),
            )
            iteration["evidence_updated"] = [mf.name, hf.name]
            _log(f"{family.name} iter {it}: updated {mf.name} + {hf.name}")
        except Exception as e:  # noqa: BLE001 - evidence is best-effort, never fatal
            iteration["evidence_error"] = str(e)
            _log(f"{family.name} iter {it}: evidence update skipped ({e})")

        # env / our-side error -> do NOT misattribute or calibrate; halt.
        if rc.has_blocking:
            iteration["blocking"] = rc.blocking_summary()
            state["iterations"].append(iteration)
            state["flagged"] = "env-error"
            break

        state["iterations"].append(iteration)

        if verdict.converged:
            state["flagged"] = None
            try:
                cp = report.append_claude_md_convergence(opts.repo_root, family, state)
                if cp:
                    _log(f"{family.name} CONVERGED — CLAUDE.md updated: {cp.name}")
            except Exception as e:  # noqa: BLE001 - doc update never blocks convergence
                _log(f"{family.name} CLAUDE.md update skipped ({e})")
            break
        if it >= min(opts.max_iter, config.HARD_MAX_ITER):
            state["flagged"] = "no-converge"
            break
        if state["cumulative_cost_usd"] >= opts.cost_cap:
            state["flagged"] = "cost>cap"
            break

        # --- Stage 4: editor (LLM-in-the-loop) -------------------------------
        # Hints + failure evidence were just refreshed from this iteration above.
        hints = report.load_hints(family)
        failures = report.load_model_failures(family)
        scores = rr.mean_scores()
        for tier in opts.tiers:
            if tier not in scores:
                continue
            case = _case_for(tier, scores[tier])
            if case is None:
                continue
            if state["cumulative_cost_usd"] >= opts.cost_cap:
                state["flagged"] = "cost>cap"
                break
            band = config.BANDS[tier]
            ta = alignment.get(tier)
            prompt = prompts.build_editor_prompt(
                tier=tier,
                tier_dir=family.tiers[tier],
                case=case,
                current_score=scores[tier],
                band_lo=band.lo,
                band_hi=band.hi,
                verifier_cases=counts.get(tier, 0),
                floor=config.VERIFIER_FLOOR,
                target=config.VERIFIER_TARGET,
                deliverables=ta.deliverables if ta else [],
                test_cases=ta.test_cases if ta else [],
                patterns_excerpt=patterns,
                hints_excerpt=hints,
                failures_excerpt=failures,
            )
            er = editor.apply_edit(prompt, cwd=family.tiers[tier])
            state["cumulative_cost_usd"] += er.cost_usd
            iteration["edits"].append({
                "tier": tier, "case": case, "cost_usd": er.cost_usd,
                "summary": er.summary, "error": er.error,
            })
            _log(f"{family.name} edit {tier} (CASE {case}) cost=${er.cost_usd:.2f}")

        # re-gate after edits: invariant must still hold
        g2 = gate.check(family.path, repo_root=opts.repo_root)
        state["cumulative_cost_usd"] += g2.cost
        iteration["regate_passed"] = g2.passed
        if not g2.passed:
            iteration["regate_failures"] = g2.failures
            state["flagged"] = "gate-broke-after-edit"
            _log(f"{family.name} GATE BROKE after edits: {g2.failures} — revert needed")
            break
        # refresh alignment for next iteration (instruction may have changed)
        alignment = align.extract(family.tiers)

    report.write_skeletons(family)
    rp = report.write_report(family, state, alignment)
    report.save_state(family, state)
    status = "CONVERGED" if not state.get("flagged") else f"FLAGGED: {state['flagged']}"
    _log(f"{family.name} done — {status} — report {rp}")
    return state
