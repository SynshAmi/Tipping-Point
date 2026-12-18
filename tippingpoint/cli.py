"""Unified CLI: `tippingpoint chaos`, `tippingpoint probe`, `tippingpoint analyze`, `tippingpoint run`."""

import argparse
import sys
from typing import Sequence

from tippingpoint.chaos import FaultSpec, PRESETS, serve_chaos


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="tippingpoint")
    sub = parser.add_subparsers(dest="command", required=True)

    p_chaos = sub.add_parser("chaos", help="Run local OpenAI-compatible chaos proxy.")
    p_chaos.add_argument("--mode", default="openai-documented", choices=sorted(PRESETS))
    p_chaos.add_argument("--rpm", type=int, default=None)
    p_chaos.add_argument("--tpm", type=int, default=None)
    p_chaos.add_argument("--port", type=int, default=8080)
    p_chaos.add_argument(
        "--fault",
        default="burst",
        choices=["burst", "missing-retry-after", "random-retry-after", "spend-cap", "none"],
    )
    p_chaos.add_argument("--at", type=float, default=60.0)
    p_chaos.add_argument("--duration", type=float, default=10.0)
    p_chaos.add_argument("--depth", type=float, default=0.1)
    p_chaos.add_argument("--jitter", type=float, default=5.0)

    p_probe = sub.add_parser("probe", help="Probe a real OpenAI-compatible provider.")
    p_probe.add_argument("--base-url", default="https://api.groq.com/openai/v1")
    p_probe.add_argument("--model", default="qwen/qwen3.8-27b")
    p_probe.add_argument("--key-env", default="GROQ_API_KEY")
    p_probe.add_argument("--rpm", type=float, default=30.0)
    p_probe.add_argument("--p1-s", type=float, default=65.0)
    p_probe.add_argument("--reps", type=int, default=3)
    p_probe.add_argument("--out", default="results/probe.csv")

    p_analyze = sub.add_parser("analyze", help="Analyze a setup YAML (prediction CLI).")
    p_analyze.add_argument("rest", nargs=argparse.REMAINDER)

    p_run = sub.add_parser("run", help="Run a single simulation.")
    p_run.add_argument("rest", nargs=argparse.REMAINDER)

    args = parser.parse_args(argv)
    if args.command == "chaos":
        fault = FaultSpec(
            fault=args.fault,
            at_s=args.at,
            duration_s=args.duration,
            depth=args.depth,
            jitter_s=args.jitter,
        )
        return serve_chaos(args.mode, args.rpm, args.tpm, args.port, fault)

    if args.command == "probe":
        from realhttp.probe import main as probe_main

        sys.argv = [
            "tippingpoint probe",
            "--base-url", args.base_url,
            "--model", args.model,
            "--api-key-env", args.key_env,
            "--rpm", str(args.rpm),
            "--p1-s", str(args.p1_s),
            "--reps", str(args.reps),
            "--out", args.out,
        ]
        probe_main()
        return 0

    if args.command == "analyze":
        from tippingpoint.analyze import main as analyze_main

        sys.argv = ["tippingpoint analyze", *args.rest]
        analyze_main()
        return 0

    if args.command == "run":
        from tippingpoint.run import main as run_main

        return run_main(args.rest)

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
