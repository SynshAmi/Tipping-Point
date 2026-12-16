"""Run E2b predicted tipping condition sweep and plot heatmap with u*(1+r)=1 curve."""

from pathlib import Path
import shutil
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from tippingpoint.sweep import run_sweep

UTILIZATIONS = [0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9]
MAX_RETRIES = [0, 1, 2, 3, 4]
SEEDS = [1, 2, 3, 4, 5]


def _plot_e2b(rows: list[dict[str, Any]], out_png: Path) -> list[list[float]]:
    stuck_grid = np.zeros((len(UTILIZATIONS), len(MAX_RETRIES)), dtype=float)
    labels: list[list[str]] = [[""] * len(MAX_RETRIES) for _ in UTILIZATIONS]

    for i, u in enumerate(UTILIZATIONS):
        for j, r in enumerate(MAX_RETRIES):
            cell = [
                row
                for row in rows
                if row["baseline_utilization"] == u and row["max_retries"] == r
            ]
            meta_frac = sum(1 for row in cell if row["metastable"]) / len(cell)
            stuck_grid[i, j] = meta_frac
            pred = "*" if u * (1 + r) > 1.0 else ""
            labels[i][j] = f"{meta_frac:.2f}{pred}"

    fig, ax = plt.subplots(figsize=(8, 6))
    im = ax.imshow(
        stuck_grid,
        origin="lower",
        aspect="auto",
        cmap="RdYlGn_r",
        vmin=0.0,
        vmax=1.0,
    )
    ax.set_xticks(range(len(MAX_RETRIES)))
    ax.set_xticklabels([str(r) for r in MAX_RETRIES])
    ax.set_yticks(range(len(UTILIZATIONS)))
    ax.set_yticklabels([f"{u:.1f}" for u in UTILIZATIONS])
    ax.set_xlabel("max_retries (r)")
    ax.set_ylabel("baseline_utilization (u)")
    ax.set_title("E2b Tipping Condition — sdk_default + failed_costs_quota (* = pred stuck)")

    # Draw u * (1 + r) = 1 curve in index coordinates
    r_curve = np.linspace(-0.4, 4.4, 200)
    u_curve = 1.0 / (1.0 + r_curve)
    y_curve = (u_curve - 0.2) / 0.1
    mask = (y_curve >= -0.5) & (y_curve <= len(UTILIZATIONS) - 0.5)
    ax.plot(
        r_curve[mask],
        y_curve[mask],
        color="blue",
        linewidth=2.0,
        linestyle="--",
        label="u * (1 + r) = 1",
    )
    ax.legend(loc="upper right")

    for i in range(len(UTILIZATIONS)):
        for j in range(len(MAX_RETRIES)):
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
        "baseline_utilization": UTILIZATIONS,
        "max_retries": MAX_RETRIES,
        "seed": SEEDS,
    }
    sweep_dir = Path("results/E2b")
    rows = run_sweep(
        grid,
        out_dir=sweep_dir,
        overrides={"policy": "sdk_default", "failed_costs_quota": True},
    )
    shutil.copyfile(sweep_dir / "summary.csv", Path("results/E2b.csv"))
    stuck_grid = _plot_e2b(rows, Path("results/E2b.png"))

    matches_strict = 0
    total_non_boundary = 0
    header = ["u \\ r"] + [str(r) for r in MAX_RETRIES]
    print(" | ".join(header))
    print(" | ".join(["---"] * len(header)))
    for i, u in enumerate(UTILIZATIONS):
        cells = []
        for j, r in enumerate(MAX_RETRIES):
            frac = stuck_grid[i][j]
            prod = u * (1 + r)
            mark = "*" if prod > 1.0 else ("=" if abs(prod - 1.0) < 1e-9 else "")
            cells.append(f"{frac:.2f}{mark}")
            if abs(prod - 1.0) > 1e-9:
                total_non_boundary += 1
                pred_stuck = prod > 1.0
                obs_stuck = frac >= 0.5
                if pred_stuck == obs_stuck:
                    matches_strict += 1
        print(" | ".join([f"{u:.1f}"] + cells))

    print(
        f"\nPrediction matches (non-boundary u*(1+r) != 1): "
        f"{matches_strict}/{total_non_boundary} "
        f"(boundary (0.5, 1) has u*(1+r)=1.0, observed={stuck_grid[3][1]:.2f})"
    )


if __name__ == "__main__":
    main()
