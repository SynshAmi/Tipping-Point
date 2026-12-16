"""Numbers for the Findings page: saved results per cell, each with a config to replay.

A cell counts how many of its `runs` got `stuck`. Its `replay` holds the Config fields
that reproduce one of those runs, so the page itself knows no experiment settings.
Each finding also has the `replay` of the cell that shows it best.
"""

import csv
import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

from experiments import run_e3, run_e4, run_e4b
from experiments.isolation_diagnostics import TOGGLE_SETS
from tippingpoint.config import Config
from tippingpoint.engine import TOGGLES
from tippingpoint.fluid import predict_stuck

RESULTS_DIR = Path(__file__).parents[2] / "results"

Cell = dict[str, Any]


def read_csv(path: Path) -> list[dict[str, Any]]:
    """Return the rows with numbers, booleans and empty cells (None) parsed."""
    with path.open(newline="", encoding="utf-8") as f:
        return [
            {key: _parse_cell(cell) for key, cell in row.items()}
            for row in csv.DictReader(f)
        ]


def _parse_cell(cell: str) -> str | float | bool | None:
    if cell == "":
        return None
    if cell in ("True", "False"):
        return cell == "True"
    try:
        return float(cell)
    except ValueError:
        return cell


def _replay_of(cells: list[Cell], **position: Any) -> dict[str, Any]:
    return next(c["replay"] for c in cells if position.items() <= c.items())


def findings() -> dict[str, Any]:
    """Return the four findings; `config` is what every run used unless varied."""
    return {
        "config": asdict(Config()),
        "isolation": _isolation(),
        "tipping": _tipping(),
        "boundary": _boundary(),
        "policies": _policies(),
    }


def _isolation() -> dict[str, Any]:
    """E3, with the variants of one effect counted together, and E1 without any."""
    toggles = dict(TOGGLE_SETS)
    groups: dict[tuple[str, str], Cell] = {}
    for row in read_csv(RESULTS_DIR / "E3.csv"):
        config = toggles[row["toggles"]]
        active = [name for name in TOGGLES if config.get(name)]
        effect = active[0] if len(active) == 1 else "all"
        cell = groups.setdefault(
            (effect, row["policy"]),
            {
                "effect": effect,
                "policy": row["policy"],
                "runs": 0,
                "stuck": 0,
                "replay": {
                    "seed": run_e3.SEEDS[0],
                    "policy": row["policy"],
                    **dict.fromkeys(active, True),
                },
            },
        )
        cell["runs"] += len(run_e3.SEEDS)
        cell["stuck"] += round(row["fraction_metastable"] * len(run_e3.SEEDS))

    plain = json.loads((RESULTS_DIR / "E1_recover.json").read_text(encoding="utf-8"))
    policy, seed = plain["config"]["policy"], plain["config"]["seed"]
    cells = [
        {
            "effect": "none",
            "policy": policy,
            "runs": 1,
            "stuck": int(plain["summary"]["metastable"]),
            "replay": {"seed": seed, "policy": policy},
        },
        *groups.values(),
    ]
    return {
        "seeds": run_e3.SEEDS,
        "cells": cells,
        "replay": _replay_of(cells, effect="failed_costs_quota", policy="sdk_default"),
    }


def _sweep(
    result_id: str, axes: tuple[str, str], config: dict[str, Any]
) -> dict[str, Any]:
    """Count the runs per cell of a two-axis sweep over seeds."""
    rows = read_csv(RESULTS_DIR / f"{result_id}.csv")
    groups: dict[tuple[float, ...], list[dict[str, Any]]] = {}
    for row in rows:
        groups.setdefault(tuple(row[axis] for axis in axes), []).append(row)

    cells = []
    for key, runs in groups.items():
        position = dict(zip(axes, key))
        stuck = [run for run in runs if run["metastable"]]
        # Replay a run that did what most runs of the cell did.
        typical = 2 * len(stuck) > len(runs)
        seed = next(run["seed"] for run in runs if run["metastable"] is typical)
        replay = {"seed": int(seed), **config, **position}
        cells.append(
            {**position, "runs": len(runs), "stuck": len(stuck), "replay": replay}
        )
    return {"seeds": sorted({int(row["seed"]) for row in rows}), "cells": cells}


def _tipping() -> dict[str, Any]:
    """E2 with only failed_costs_quota on."""
    result = _sweep(
        "E2_fcq",
        ("burst_capacity_fraction", "burst_duration_s"),
        {"policy": "sdk_default", "failed_costs_quota": True},
    )
    result["replay"] = _replay_of(
        result["cells"], burst_capacity_fraction=0.1, burst_duration_s=2.0
    )
    return result


def _boundary() -> dict[str, Any]:
    """E2b, with what both models predict for each cell."""
    result = _sweep(
        "E2b",
        ("baseline_utilization", "max_retries"),
        {"policy": "sdk_default", "failed_costs_quota": True},
    )
    for cell in result["cells"]:
        utilization, retries = cell["baseline_utilization"], cell["max_retries"]
        cell["simple_formula"] = utilization * (1 + retries) > 1
        cell["fluid_model"] = predict_stuck(utilization, int(retries))
    # Between the two boundaries: only the simple formula expects this run to get stuck.
    result["replay"] = _replay_of(
        result["cells"], baseline_utilization=0.7, max_retries=2.0
    )
    return result


def _policies() -> dict[str, Any]:
    """E4 (policy in place from the start) next to E4b (switched to while stuck)."""
    all_on = dict.fromkeys(TOGGLES, True)
    prevent = [
        {
            "test": "prevent",
            "policy": row["policy"],
            "runs": len(run_e4.SEEDS),
            "stuck": round(row["fraction_metastable"] * len(run_e4.SEEDS)),
            "replay": {"seed": run_e4.SEEDS[0], "policy": row["policy"], **all_on},
        }
        for row in read_csv(RESULTS_DIR / "E4.csv")
    ]

    config = Config()
    burst_end_s = int(config.burst_start_s + config.burst_duration_s)
    switch_s = burst_end_s + run_e4b.SWITCH_AFTER_BURST_END_S
    rescue_runs = read_csv(RESULTS_DIR / "E4b.csv")
    rescue = [
        {
            "test": "rescue",
            "policy": policy,
            "runs": len(run_e4b.SEEDS),
            "stuck": sum(
                run["policy"] == policy and not run["recovered"] for run in rescue_runs
            ),
            "replay": {
                "seed": run_e4b.SEEDS[0],
                "policy": "sdk_default",
                "failed_costs_quota": True,
                "policy_switch_at": [switch_s, policy],
            },
        }
        for policy in run_e4b.POLICIES
    ]
    cells = prevent + rescue
    return {
        "prevent_seeds": run_e4.SEEDS,
        "rescue_seeds": run_e4b.SEEDS,
        "switch_after_burst_end_s": run_e4b.SWITCH_AFTER_BURST_END_S,
        "rescue_window_s": run_e4b.RESCUE_WINDOW_S,
        "cells": cells,
        "replay": _replay_of(cells, test="rescue", policy="retry_budget"),
    }
