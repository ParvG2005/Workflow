"""Command-line entrypoint: ``python -m calibrate``.

Examples:
  python -m calibrate family-c9f548ee                # dry-run (no spend): static + plan
  python -m calibrate family-c9f548ee --run          # spend: gate + auto-loop to band
  python -m calibrate --all --run --max-iter 3 --cost-cap 15
  python -m calibrate family-c9f548ee --tier hard --run
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import config
from .discover import find
from .loop import Options, calibrate_family


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="calibrate", description="Harbor family calibration harness")
    p.add_argument("families", nargs="*", help="family dir names (default: --all)")
    p.add_argument("--all", action="store_true", help="process every family-* in the repo")
    p.add_argument("--run", action="store_true",
                   help="actually spend on Harbor + editor (default: dry-run, no spend)")
    p.add_argument("--tier", default=",".join(config.TIERS),
                   help="comma list of tiers to edit (default: all)")
    p.add_argument("--agent", default=config.DEFAULT_AGENT)
    p.add_argument("--model", default=config.DEFAULT_MODEL)
    p.add_argument("--max-iter", type=int, default=config.DEFAULT_MAX_ITER)
    p.add_argument("--cost-cap", type=float, default=config.DEFAULT_COST_CAP_USD)
    p.add_argument("--trials", type=int, default=config.DEFAULT_TRIALS)
    p.add_argument("--repo", default=str(config.REPO_ROOT), help="repo root (families + jobs live here)")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    repo_root = Path(args.repo).resolve()

    names = args.families or None
    if not names and not args.all:
        print("calibrate: specify family names or --all", file=sys.stderr)
        return 2

    families = find(names, repo_root=repo_root)
    if not families:
        print("calibrate: no families found", file=sys.stderr)
        return 1

    tiers = tuple(t.strip() for t in args.tier.split(",") if t.strip())
    opts = Options(
        agent=args.agent, model=args.model, max_iter=args.max_iter,
        cost_cap=args.cost_cap, trials=args.trials, repo_root=repo_root,
        run=args.run, tiers=tiers,
    )

    if opts.dry_run:
        print("[calibrate] DRY-RUN (no spend). Re-run with --run to gate + calibrate.\n")

    flagged: list[str] = []
    for fam in families:
        state = calibrate_family(fam, opts)
        if state.get("flagged"):
            flagged.append(f"{fam.name}: {state['flagged']} (cost ${state.get('cumulative_cost_usd', 0):.2f})")

    print("\n=== summary ===")
    print(f"families processed: {len(families)}")
    if flagged:
        print("FLAGGED:")
        for f in flagged:
            print(f"  - {f}")
    else:
        print("all families converged (or dry-run only).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
