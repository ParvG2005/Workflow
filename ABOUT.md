# CLAUDE.md — Task improve

This repository has a **persistent knowledge graph + Obsidian vault** built by `graphify`.
They are the source of truth for understanding architecture, file relationships, and
dependencies here. **Consult them FIRST — before reading files or grepping — to save
tokens and time.**

> See [`MODEL_FAILURES.md`](MODEL_FAILURES.md) for a catalog of genuine opus-4.7 (terminus-2)
> failure patterns mined from the `jobs/` runs (environment/our-side bugs excluded).

---

## 🎯 MODEL_FAILURES.md workflow — IMPORTANT

[`MODEL_FAILURES.md`](MODEL_FAILURES.md) is the catalog of **genuine opus-4.7 (terminus-2)
failure patterns** (the model's own code/strategy losing test cases — environment and
our-side bugs excluded). Two triggers govern it:

### Trigger A — "make the task harder" / "add more test cases" / "increase difficulty"
When the user asks to make any task/tier harder, add edge cases, add test cases, raise
difficulty, or tighten the verifier — **read `@MODEL_FAILURES.md` FIRST**, before editing
instructions, tests, or the verifier. Use its failure patterns as the menu of *what actually
trips opus-4.7*, and bias the new difficulty toward those proven-hard contract traps, e.g.:
- exact return **type / object identity** (new object vs mutate; `'true'` string vs `True` bool;
  literal `'page'`/`'ticket'`/`'none'` vs an object) — pattern #1
- the one **exclusion / filtering / boundary** rule + exact-float comparisons — pattern #2
- **signature / API shape** the tests call (varargs, package location) — pattern #3
- **format / canonicalization** contracts and `bytes`-vs-`str` input coverage — pattern #4
- **error-branch / fallback** paths (response is an error, not data) — pattern #5
- **wrong-target / mental-model** traps (sandbox repo ≠ system under test) — pattern #6
- edge cases a smoke test misses, to punish **premature `task_complete`** — pattern #7

Pick the patterns relevant to that task's type and add test cases / instruction tweaks that
exploit them. Say which pattern(s) you're drawing from. Do **not** introduce environment or
our-side breakage (those are explicitly the *non*-failures listed at the bottom of the doc).

### Trigger B — "update @MODEL_FAILURES.md" (incremental, from the last update)
When the user asks to update the failures doc:
1. Read the `<!-- COVERAGE-WATERMARK: ... -->` marker near the top of `MODEL_FAILURES.md`.
2. Mine **only** `jobs/` directories **newer** than that watermark (skip everything already
   covered). For each new `terminus-2` / `claude-opus-4-7` trial that scored 0 or low, read
   its `verifier/test-stdout.txt` and the agent's last `agent/episode-N/response.txt`.
3. Keep only **true model failures**; exclude environment errors (protobuf/Docker/`RuntimeError`)
   and our-side bugs (broken oracle, `CancelledError`/timeouts, semgrep skipping `tests/`).
4. Fold new evidence into the existing patterns (or add a new pattern only if genuinely novel),
   update the per-family table, then **bump the watermark and the "Coverage:" line** to the
   newest job dir processed.
Do this **only when explicitly asked** — never regenerate the doc proactively.

---

## Repo at a glance

This is a **Terminal-Bench / Harbor-style LLM coding-agent evaluation task family**.

```
Task improve/
├── family-0476c5ba/            # the eval task, authored at 3 difficulty tiers
│   ├── easy/  medium/  hard/    # each tier has the SAME structure:
│   │   ├── instruction.md       #   agent-facing task prompt
│   │   ├── RUN.md               #   how to run / pass-fail criteria
│   │   ├── metadata.json        #   task metadata, policies, scoring
│   │   ├── task.toml            #   task definition
│   │   ├── environment/         #   Dockerfile, setup.sh, masked_repo.zip
│   │   ├── solution/            #   reference_solution.diff, solve.sh (oracle)
│   │   ├── adversarials/        #   adversarial diffs (incomplete/edge-blind/etc.)
│   │   └── tests/               #   test.sh, verifier.json, _verifier conformance suite
├── jobs/                        # records of eval runs (config/lock/result JSON)
│   └── 2026-06-06__*/           #   easy/medium/hard run on terminus-2 (claude-opus-4-7)
├── graphify-out/                # the knowledge graph (see below)
└── obsidian-vault/              # the Obsidian vault (see below)
```

The task itself: implement `mdspy/health.py` exposing `validate_client_config`,
`validate_fetch_all_request`, and `evaluate_readiness`. Scoring uses a core/edge
weighted reward with a baseline gate, validated by a held-out conformance suite.

---

## 🛠 `calibrate/` — automated calibration harness

`calibrate/` is a Python package that turns [`workflow.txt`](workflow.txt) into a
re-runnable, **agentic** calibration pipeline for family tiers. Deterministic
mechanics (discover → run → parse → gate → classify → count → align → report)
wrap an **LLM-in-the-loop editor** (`claude -p`) that rewrites instructions and
authors verifier test cases, looping each family toward its target score bands.

> **📊 `calibrate/` is in the knowledge graph + Obsidian vault.** For ANY question
> about how the calibration harness works — a module's role, the Stage 1→5 pipeline,
> which module calls/feeds which, the gate/bands/classify/editor flow — **query the
> graph/vault FIRST** (see the Query protocol below) before opening `calibrate/*.py`.
> Its 11 communities are named `Calibrate — …` (e.g. *Stage 5 Loop Orchestration*,
> *Harbor Runner & Oracle/Nop Gate*, *Result Parse & Failure Classify*, *Score Bands
> & Ordering*, *LLM-in-the-loop Editor*, *Config / Band Policy*). Only read raw
> `calibrate/` source when the graph/vault genuinely lack the needed detail.

### Run it
```bash
# DRY-RUN (no spend): Stage 1 static + Stage 3.5 alignment + Stage 4b counts,
# prints the exact harbor commands it would run, writes report + state.
python -m calibrate family-c9f548ee

# RUN (spends on Harbor + editor): Stage 2 gate, then the auto-loop.
python -m calibrate family-c9f548ee --run --max-iter 3 --cost-cap 15
python -m calibrate --all --run                       # every family-* in repo

python -m pytest calibrate/tests                       # core unit tests, no spend
```
**Dry-run by default; `--run` is required to spend.** Defaults: agent
`terminus-2`, model `claude-opus-4-7`, max-iter 3 (hard cap 5), cost cap
**$15/family**.

### Score bands (soft ±0.15; ordering is STRICT)
Bands are **soft targets** — a score within **±0.15** of an edge is accepted.
Only `easy > medium > hard` is enforced strictly. Convergence = all three tiers
in their soft band AND strictly ordered.

| tier   | band      | accepted (±0.15) |
| --------| -----------| ------------------|
| easy   | 0.7 – 0.9 | 0.55 – 1.00      |
| medium | 0.5 – 0.7 | 0.35 – 0.85      |
| hard   | 0.0 – 0.5 | 0.00 – 0.65      |

### Harbor invocation (one run = all tiers)
The runner passes the **family dir** to `-p`, so a single run covers all three
tiers (results split back by the `easy__/medium__/hard__` trial prefixes; one
combined `cost_usd` per run):
```
harbor run -p <family> -a oracle                       # gate: expect 1.0
harbor run -p <family> -a nop                          # gate: expect 0.0
harbor run -p <family> -a terminus-2 -m claude-opus-4-7  # model scoring
```

### The pipeline (mirrors workflow.txt Stages 1–5)
- **Stage 1 static** (`staticcheck`) — validate Harbor TaskPaths: required files
  present + non-empty, `task.toml`/`metadata.json` parse. Missing/unparseable →
  family flagged `static-unfixable`.
- **Stage 2 oracle/nop gate** (`gate`) — HARD GATE: oracle=1.0 AND nop=0.0 on
  every tier, re-checked after every edit. Gate red → flag `gate-red`, no
  calibration.
- **Stage 3 classify** (`classify`) — bucket every failure. **Genuine model
  failure** = trial completed, no exception, score < soft band lo. **Env/our-side**
  = any named infra exception (`AgentTimeoutError`, `VerifierTimeoutError`,
  `CancelledError`, `RewardFile*`, `AgentNotFound`, …) or a `job.log` infra hit
  (protobuf/Docker/RuntimeError/semgrep-skip). Env/our-side errors are
  **blocking** and **excluded** from the failures catalog — never miscounted as
  model failures; they halt the family (`env-error`).
- **Stage 3.5 alignment** (`align`) — deterministically extracts instruction
  deliverables + the verifier test inventory into an **unfilled worksheet**
  (test → instruction item). Mapping is judgment, never invented.
- **Stage 4** — verifier-count floor (`verifiercount`, AST + parametrize
  expansion) + the **editor** (`editor`/`prompts`). Two count gates:
  the legacy Stage-4b floor (**>6**, ≥9 target) and a **pre-run floor** checked
  *before every model-scoring run* — each tier must have **>9** effective cases
  (aim **>20**); a tier at/below it gets hard, task/deliverable-aligned cases
  added by the editor (`build_test_augment_prompt`, tests-only, **never** leaked
  into `instruction.md`), then re-gate. The score-driven editor then applies
  **CASE A** (below band → add minimal hints grounded in this family's observed
  failure evidence; missed edge cases go into the verifier, not the instruction),
  **CASE B** (above band → trim `instruction.md` *aggressively each iteration*,
  leaving only WHAT the task + deliverable are — no description/why/how/steps —
  and add hard edge-case tests), or **CASE C** (mixed). All biased to
  `MODEL_FAILURES.md` patterns, then **re-gate** (flag `gate-broke-after-edit`
  if the invariant breaks).
- **Stage 5 loop** (`loop`) — each iteration: pre-run verifier floor → score →
  classify → **update per-family `MODEL_FAILURES_<fam>.md` + `HINTS_<fam>.md`
  from that run's mined evidence** (`resultparse.extract_evidence`: failing
  verifier lines + agent final output → failures file; missed-contract *themes*
  from test names → hints file, no answer leak) → band verdict → edit → re-gate.
  Iterate until **converged** / **cost > cap** / **max-iter**. On convergence the
  loop **auto-appends a one-line per-family summary to this `CLAUDE.md`** (managed
  *Auto-calibration convergence log* section, idempotent per family) and stops.
  On cost>cap / max-iter (or broken gate / env error) the family is **FLAGGED**
  with full metadata.

### Outputs (per family, at the family root)
- `calibration_report_<fam>.md` — score history per iteration, verifier counts,
  error classification, TODO checklist (cited patterns), alignment worksheet.
- `calibration_state.json` — machine state read back on re-runs (resume): every
  run's per-tier scores, cost split (Harbor + editor), stages/steps, edits, and
  the flag + reason.
- `MODEL_FAILURES_<fam>.md` / `HINTS_<fam>.md` — **auto-appended every iteration**
  with mined evidence (failures: failing tests + agent output; hints:
  missed-contract themes, no leak); seeded as skeletons on first run.

### Guardrails (enforced by the harness + the editor prompt)
- **Zero** solution/test-answer leak in any `.md` or anywhere.
- **Alignment invariant:** every verifier test maps to an instruction-stated item;
  if a needed test lacks an instruction basis, add the contract to
  `instruction.md` FIRST (no leak), then add the test.
- oracle=1.0 / nop=0.0 re-checked after every edit (including pre-run verifier
  augmentation); `easy>medium>hard` preserved.
- **Above band → trim, below band → add hints.** CASE B strips `instruction.md`
  to a bare task+deliverable statement (harder each iteration); CASE A adds only
  non-leaking hints derived from the family's observed model-failure evidence.
  Edge cases that punish failures live in the verifier, **never** the instruction.
- Reads `MODEL_FAILURES.md` patterns to bias hardening (Trigger A); never
  rebuilds the graph/vault; never edits `jobs/`. The loop may append a one-line
  convergence summary to this `CLAUDE.md` (managed section only).
- Editor may only touch the tier's `instruction.md` and `tests/_verifier/*.py`.

### Modules
`config` (bands/caps/failure-classes) · `discover` (unzip + find tiers) ·
`harborrun` (drive `harbor run`, locate new `jobs/<TS>/`) · `resultparse`
(scores/cost/exceptions) · `gate` · `classify` · `staticcheck` ·
`verifiercount` · `align` · `prompts` · `editor` (`claude -p --output-format
json`) · `report` · `bands` · `loop` · `cli`. See
[`calibrate/README.md`](calibrate/README.md).

> **Not built (by design):** deterministic knob-manifest auto-tuner (documented
> extension point only). The editor is the sole writer of task edits.

---

## ⚡ Query protocol — DO THIS FIRST for any repo question

When asked **anything** about this repo's architecture, file relationships, what
connects to what, how a tier/verifier/job works, **how the `calibrate/` harness or
its Stage 1→5 pipeline works**, or "where is X" — **query the graph
before opening files**:

1. **Broad context** ("what is X connected to?"):
   ```
   /graphify query "<question>"
   ```
2. **Trace a path** ("how does X reach Y?"):
   ```
   /graphify query "<question>" --dfs
   ```
3. **Shortest link between two concepts**:
   ```
   /graphify path "<ConceptA>" "<ConceptB>"
   ```
4. **Explain a single node** and its neighbors:
   ```
   /graphify explain "<NodeName>"
   ```

If a quick, token-cheap answer already lives in the vault or report, read that instead
of crawling the source tree. Only fall back to reading raw files when the graph/vault
genuinely lack the detail needed — and say so when you do.

### Where things live
- `graphify-out/graph.json` — the graph data (nodes, edges, communities). Backs all queries.
- `graphify-out/GRAPH_REPORT.md` — human-readable audit: god nodes, communities,
  surprising connections, knowledge gaps, suggested questions. **Read this for orientation.**
- `graphify-out/graph.html` — interactive graph (open in a browser).
- `obsidian-vault/` — open as a vault in Obsidian. One note per node, `_COMMUNITY_*`
  hub notes per cluster, `graph.canvas` for a structured layout. Good for browsing
  and for grepping node-level summaries cheaply.

### Key entry points in the graph
- **God nodes** (most connected): `environment`, `mdspy.health Target Module`, `stats`.
- **Bridge node**: `mdspy.health Target Module` links *Verifier & Reward Mechanism* ↔
  *Task Prompts & Job Runs* — the conceptual center of the eval.
- **Communities** group by role: Task Metadata & Policies, Verifier & Reward Mechanism,
  Health Conformance Tests, Environment Build Config, Job Result Stats, etc.
  (tiers easy/medium/hard produce parallel copies of most communities).
- **`calibrate/` communities** (the harness itself): `Calibrate — Stage 5 Loop
  Orchestration`, `… Family Discovery & CLI`, `… Harbor Runner & Oracle/Nop Gate`,
  `… Result Parse & Failure Classify`, `… Static Structure Check`, `… Verifier Count`
  (in *Report, Align & Verifier Count*), `… Score Bands & Ordering`, `… Config / Band
  Policy`, `… LLM-in-the-loop Editor`, `… Core Unit Tests`.

---

## 🔒 Update policy — IMPORTANT

**Do NOT rebuild or update the graph or vault automatically.** They are only refreshed
**when the user explicitly asks** (e.g. "update the graph", "rebuild the vault",
"regraphify"). Do not regenerate them after editing files, between tasks, or proactively.

When the user *does* ask to update:
- Incremental (only changed/new files, cheaper):
  ```
  /graphify . --update --obsidian --obsidian-dir obsidian-vault
  ```
- Full rebuild from scratch:
  ```
  /graphify . --obsidian --obsidian-dir obsidian-vault
  ```

Until then, treat `graphify-out/` and `obsidian-vault/` as a stable snapshot and read
from them — do not modify their contents by hand.

---

## 🤖 Auto-calibration convergence log (managed by calibrate/)

_Appended automatically when a family's tiers land in their score bands. One line per family; do not hand-edit._

- **family-c9f548ee** converged after 3 iter (cost $5.14): easy=1.000 medium=0.686 hard=0.000; verifier cases easy/med/hard = 23/59/48 (pre-run floor >9); bands easy 0.7-0.9, medium 0.5-0.7, hard 0.0-0.5; ordering easy>medium>hard preserved.

