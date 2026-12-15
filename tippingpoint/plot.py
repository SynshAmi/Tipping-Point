"""CLI entry point to plot goodput and request rate from a result JSON."""

import argparse
import json
from pathlib import Path
from typing import Sequence

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt


def plot_result(json_path: Path, out_path: Path | None = None) -> Path:
    """Render two-panel timeline plot from a simulation JSON file."""
    data = json.loads(json_path.read_text(encoding="utf-8"))
    cfg = data["config"]
    summary = data["summary"]
    series = data["series"]

    t = series["t_s"]
    rolling = series["rolling_goodput"]
    sent = series["requests_sent"]
    accepted = series["requests_succeeded"]

    burst_enabled = cfg.get("burst_enabled", True)
    b_start = cfg["burst_start_s"]
    b_end = b_start + cfg["burst_duration_s"]
    baseline = summary["baseline_goodput"]

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(10, 6), sharex=True)

    ax1.plot(t, rolling, label="Rolling 10s goodput")
    ax1.axhline(baseline, color="green", linestyle="--", label="Baseline")
    ax1.axhline(
        cfg["recovered_threshold"] * baseline,
        color="orange",
        linestyle=":",
        label="Recovery threshold",
    )
    if burst_enabled:
        ax1.axvspan(b_start, b_end, color="red", alpha=0.15, label="Burst")
    ax1.set_ylabel("Tasks / s")
    ax1.set_title(
        f"Policy: {cfg['policy']} | Metastable: {summary['metastable']}"
    )
    ax1.legend(loc="best")

    ax2.plot(t, sent, label="Requests sent", alpha=0.85)
    ax2.plot(t, accepted, label="Requests accepted", alpha=0.85)
    if burst_enabled:
        ax2.axvspan(b_start, b_end, color="red", alpha=0.15)
    ax2.set_xlabel("Time (s)")
    ax2.set_ylabel("Requests / s")
    ax2.legend(loc="best")

    fig.tight_layout()
    target = out_path if out_path is not None else json_path.with_suffix(".png")
    target.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(target, dpi=150)
    plt.close(fig)
    return target


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Plot a Tipping Point result JSON.")
    parser.add_argument("json_path", type=Path)
    args = parser.parse_args(argv)
    out = plot_result(args.json_path)
    print(f"Saved {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
