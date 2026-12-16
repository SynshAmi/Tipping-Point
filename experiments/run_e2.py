"""Run E2 tipping-point heatmap sweeps and generate plots."""

from pathlib import Path
import shutil
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from tippingpoint.sweep import run_sweep

FRACTIONS = [0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8]
DURATIONS = [2.0, 5.0, 10.0, 15.0, 20.0, 30.0, 45.0, 60.0]
SEEDS = [1, 2, 3]

CONFIGS: list[tuple[str, dict[str, Any]]] = [
    ("fcq", dict(failed_costs_quota=True)),
    ("cooldown", dict(key_cooldown=True)),
    (
        "all_on",
        dict(failed_costs_quota=True, context_inflation=True, key_cooldown=True),
    ),
]


def _plot_heatmap(
    name: str, rows: list[dict[str, Any]], out_png: Path
) -> list[list[float]]:
    stuck_grid = np.zeros((len(FRACTIONS), len(DURATIONS)), dtype=float)
    labels: list[list[str]] = [[""] * len(DURATIONS) for _ in FRACTIONS]

    for i, frac in enumerate(FRACTIONS):
        for j, dur in enumerate(DURATIONS):
            cell = [
                r
                for r in rows
                if r["burst_capacity_fraction"] == frac
                and r["burst_duration_s"] == dur
            ]
            meta_frac = sum(1 for r in cell if r["metastable"]) / len(cell)
            stuck_grid[i, j] = meta_frac
            rec_times = [
                float(r["recovery_time_s"])
                for r in cell
                if not r["metastable"] and r["recovery_time_s"] is not None
            ]
            if meta_frac >= 0.5 or not rec_times:
                labels[i][j] = "stuck"
            else:
                labels[i][j] = f"{float(np.median(rec_times)):.0f}s"

    fig, ax = plt.subplots(figsize=(9, 6))
    im = ax.imshow(
        stuck_grid,
        origin="lower",
        aspect="auto",
        cmap="RdYlGn_r",
        vmin=0.0,
        vmax=1.0,
    )
    ax.set_xticks(range(len(DURATIONS)))
    ax.set_xticklabels([f"{int(d)}s" for d in DURATIONS])
    ax.set_yticks(range(len(FRACTIONS)))
    ax.set_yticklabels([f"{f:.1f}" for f in FRACTIONS])
    ax.set_xlabel("Burst duration (s)")
    ax.set_ylabel("Burst capacity fraction")
    ax.set_title(f"E2 Tipping Point — {name} (sdk_default, seeds 1..3)")

    for i in range(len(FRACTIONS)):
        for j in range(len(DURATIONS)):
            color = "white" if stuck_grid[i, j] >= 0.6 else "black"
            ax.text(
                j,
                i,
                labels[i][j],
                ha="center",
                va="center",
                color=color,
                fontsize=8,
            )

    cbar = fig.colorbar(im, ax=ax)
    cbar.set_label("Fraction metastable")
    fig.tight_layout()
    out_png.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_png, dpi=150)
    plt.close(fig)
    return stuck_grid.tolist()


def main() -> None:
    grid = {
        "burst_capacity_fraction": FRACTIONS,
        "burst_duration_s": DURATIONS,
        "seed": SEEDS,
    }
    for name, toggles in CONFIGS:
        sweep_dir = Path(f"results/E2_{name}")
        overrides = {"policy": "sdk_default", **toggles}
        rows = run_sweep(grid, out_dir=sweep_dir, overrides=overrides)
        csv_target = Path(f"results/E2_{name}.csv")
        shutil.copyfile(sweep_dir / "summary.csv", csv_target)
        stuck_grid = _plot_heatmap(name, rows, Path(f"results/E2_{name}.png"))

        print(f"\n=== E2_{name} (fraction metastable) ===")
        header = ["frac \\ dur"] + [f"{int(d)}s" for d in DURATIONS]
        print(" | ".join(header))
        print(" | ".join(["---"] * len(header)))
        for i, frac in enumerate(FRACTIONS):
            vals = [f"{stuck_grid[i][j]:.2f}" for j in range(len(DURATIONS))]
            print(" | ".join([f"{frac:.1f}"] + vals))


if __name__ == "__main__":
    main()
