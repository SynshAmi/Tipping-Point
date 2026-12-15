"""CLI entry point to run a single simulation and write JSON results."""

import argparse
from pathlib import Path
from typing import Sequence

from tippingpoint.config import Config
from tippingpoint.engine import run_simulation
from tippingpoint.metrics import save_result


def build_parser() -> argparse.ArgumentParser:
    defaults = Config()
    parser = argparse.ArgumentParser(description="Run a Tipping Point simulation.")
    parser.add_argument("--policy", default=defaults.policy)
    parser.add_argument(
        "--burst-fraction", type=float, default=defaults.burst_capacity_fraction
    )
    parser.add_argument(
        "--burst-duration", type=float, default=defaults.burst_duration_s
    )
    parser.add_argument("--seed", type=int, default=defaults.seed)
    parser.add_argument("--failed-costs-quota", action="store_true")
    parser.add_argument("--context-inflation", action="store_true")
    parser.add_argument("--key-cooldown", action="store_true")
    parser.add_argument("--no-burst", action="store_true")
    parser.add_argument("--out", required=True, type=Path)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    cfg = Config(
        policy=args.policy,
        burst_capacity_fraction=args.burst_fraction,
        burst_duration_s=args.burst_duration,
        seed=args.seed,
        failed_costs_quota=args.failed_costs_quota,
        context_inflation=args.context_inflation,
        key_cooldown=args.key_cooldown,
        burst_enabled=not args.no_burst,
    )
    result = run_simulation(cfg)
    out_path = save_result(result, args.out)
    print(f"Saved {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
