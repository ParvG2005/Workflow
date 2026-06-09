# calibrate — agentic Harbor family calibration harness

Turns `workflow.txt` into a re-runnable pipeline. Deterministic mechanics
(discover → run → parse → gate → classify → count → align → report) wrap an
**LLM-in-the-loop editor** that rewrites instructions and authors verifier test
cases, looping each family toward its target score bands while preserving the
invariants.

## Target bands (soft ±0.15; ordering `easy > medium > hard` is strict)
Bands are **soft targets**: a score within **±0.15** of a band edge is accepted.
Only the ordering is enforced strictly.

| tier   | band      | accepted (soft ±0.15) |
| --------| -----------| -----------------------|
| easy   | 0.7 – 0.9 | 0.55 – 1.00           |
| medium | 0.5 – 0.7 | 0.35 – 0.85           |
| hard   | 0.0 – 0.5 | 0.00 – 0.65           |

## Usage
```bash
# DRY-RUN (no spend): Stage 1 static + Stage 3.5 alignment + Stage 4b counts,
# and prints the exact Harbor commands it would run. Writes the report + state.
python -m calibrate family-c9f548ee

# RUN (spends on Harbor + the editor): Stage 2 gate, then the auto-loop.
python -m calibrate family-c9f548ee --run --max-iter 3 --cost-cap 15

python -m calibrate --all --run            # every family-* in the repo
python -m calibrate family-c9f548ee --tier hard --run
```
Defaults: agent `terminus-2`, model `claude-opus-4-7`, max-iter 3 (hard cap 5),
cost cap **$15/family**. The harness is **dry-run by default**; `--run` is
required to spend.

## The loop (Stage 5)
Per family, per iteration:
1. **Stage 3** score run (Harbor) → parse scores + `cost_usd` → **classify** every
   failure. Env/our-side errors (timeouts, `CancelledError`, protobuf/Docker,
   broken gate) are **blocking** and halt the family — never miscounted as model
   failures. A completed-but-low trial is the genuine model failure.
2. **Stage 3.5 / 4b** extract the alignment worksheet + count verifier cases
   (floor **>6**, target ≥9).
3. Band + ordering verdict. **Converged** → stop.
4. **Stage 4** editor (`claude -p … --output-format json`) applies CASE A/B/C
   edits, biased to `MODEL_FAILURES.md` patterns, bound by hard guardrails →
   **re-gate oracle/nop** (flag `gate-broke-after-edit` if the invariant breaks).
5. Stop on **converged** / **cost > cap** / **max-iter** → on the latter two (or a
   broken gate / env error) the family is **FLAGGED** with full metadata.

## Outputs (per family, at the family root)
- `calibration_report_<fam>.md` — score history, verifier counts, error
  classification, the TODO checklist (cited patterns), and the alignment
  worksheet.
- `calibration_state.json` — machine state (every run's scores, cost split,
  stages/steps, edits, flag + reason). Read back on re-runs (resume).
- `MODEL_FAILURES_<fam>.md` / `HINTS_<fam>.md` — skeletons to fill (Stage 4a).

## Guardrails (enforced)
Zero solution/test-answer leak; every verifier test maps to an instruction-stated
item (add the contract to `instruction.md` first if missing); oracle=1.0 / nop=0.0
re-checked after every edit; `easy>medium>hard` preserved; never rebuilds the
graph/vault or touches `jobs/` `MODEL_FAILURES.md`.

## Modules
`config` (bands/caps/classes) · `discover` · `harborrun` · `resultparse` · `gate`
· `classify` · `staticcheck` · `verifiercount` · `align` · `prompts` · `editor`
· `report` · `bands` · `loop` · `cli`.

## Tests
```bash
python -m pytest calibrate/tests      # parse/classify/band/count vs real jobs/ fixtures, no spend
```

## Not built (by design)
Deterministic knob-manifest auto-tuner (documented extension point); no graph
rebuild. The editor is the only thing that writes task edits.
```
