"""Numbers for the Findings page: saved results per cell, each with a config to replay.

A cell counts how many of its `runs` got `stuck`. Its `replay` holds the Config fields
that reproduce one of those runs, so the page itself knows no experiment settings.
Each finding also has the `replay` of the cell that shows it best.
"""

import csv
from dataclasses import asdict
import json
from pathlib import Path
from typing import Any

from experiments import run_e3, run_e4b, run_e4f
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
    """Return the four findings plus E9-E11 validation; `config` is what every run used unless varied."""
    return {
        "config": asdict(Config()),
        "isolation": _isolation(),
        "tipping": _tipping(),
        "boundary": _boundary(),
        "policies": _policies(),
        "validation": _validation(),
    }


def _isolation() -> dict[str, Any]:
    """E3, with the variants of one effect counted together."""
    toggles = dict(TOGGLE_SETS)
    groups: dict[tuple[str, str], Cell] = {}
    for row in read_csv(RESULTS_DIR / "E3.csv"):
        config = toggles[row["toggles"]]
        active = [name for name in TOGGLES if config.get(name)]
        effect = "none" if not active else active[0] if len(active) == 1 else "all"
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

    cells = list(groups.values())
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
    """E4f (policy in place from the start) next to E4b (switched to while stuck)."""
    fcq_only = {"failed_costs_quota": True}
    prevent = [
        {
            "test": "prevent",
            "policy": row["policy"],
            "runs": len(run_e4f.SEEDS),
            "stuck": round(row["fraction_metastable"] * len(run_e4f.SEEDS)),
            "replay": {"seed": run_e4f.SEEDS[0], "policy": row["policy"], **fcq_only},
        }
        for row in read_csv(RESULTS_DIR / "E4f.csv")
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
                **fcq_only,
                "policy_switch_at": [switch_s, policy],
            },
        }
        for policy in run_e4b.POLICIES
    ]
    cells = prevent + rescue
    return {
        "prevent_seeds": run_e4f.SEEDS,
        "rescue_seeds": run_e4b.SEEDS,
        "switch_after_burst_end_s": run_e4b.SWITCH_AFTER_BURST_END_S,
        "rescue_window_s": run_e4b.RESCUE_WINDOW_S,
        "cells": cells,
        "replay": _replay_of(cells, test="rescue", policy="retry_budget"),
    }


def _validation() -> dict[str, Any]:
    """E9-E11 accounting sensitivity, real free-tier probes, and chaos proxy comparison."""
    e9_rows = read_csv(RESULTS_DIR / "e9_main.csv")
    e9_drain = read_csv(RESULTS_DIR / "e9_drain_release.csv")
    e10_groq = read_csv(RESULTS_DIR / "e10_groq.csv")
    e10_gemini = read_csv(RESULTS_DIR / "e10_gemini.csv")
    e11_sum = read_csv(RESULTS_DIR / "e11_summary.csv")
    e11_sc = read_csv(RESULTS_DIR / "e11_spend_cap.csv")
    e12_rows = read_csv(RESULTS_DIR / "e12_detector_fa.csv")
    e13_rows = read_csv(RESULTS_DIR / "e13_retry_after.csv")
    e2b_rows = read_csv(RESULTS_DIR / "E2b.csv")

    def _e9_tipped(mode: str, dur: float | None = None) -> tuple[int, int]:
        sub = [
            r for r in e9_rows
            if r["mode"] == mode and (dur is None or r["burst_duration_s"] == dur)
        ]
        return sum(1 for r in sub if r["tipped"]), len(sub)

    dr25 = [r for r in e9_drain if r["cap"] == 0.25]
    oai_e11 = {
        r["setup"]: {
            "completed": int(r["med_completed_jobs"]),
            "verdict": r["verdict"],
        }
        for r in e11_sum
        if r["preset"] == "openai-documented"
    }
    sc_map = {r["setup"]: int(r["retries_wasted_on_non_retryable_429s"]) for r in e11_sc}

    def _e13_tipped(var: str, dur: float | None = None) -> tuple[int, int]:
        sub = [r for r in e13_rows if r["variant"] == var and (dur is None or r["burst_duration_s"] == dur)]
        return sum(1 for r in sub if r["metastable"]), len(sub)

    # E8 detection + post-switch recovery split
    e8_det: list[float] = []
    e8_post: list[float] = []
    for s in (1, 2, 3):
        d = json.loads((RESULTS_DIR / "real" / f"e8_c_autoprotect_s{s}.json").read_text(encoding="utf-8"))
        rec = float(d["summary"]["recovery_time_s"])
        ev = d["detector_metrics"]["auto_protect_events"][0]["t_s"] - 130.0
        e8_det.append(ev)
        e8_post.append(rec - ev)
    e8_det.sort()
    e8_post.sort()

    # E2b/E2c boundary miss direction
    by_cell: dict[tuple[float, int], list[bool]] = {}
    for r in e2b_rows:
        by_cell.setdefault((float(r["baseline_utilization"]), int(r["max_retries"])), []).append(bool(r["metastable"]))
    simple_fp = simple_fn = fluid_fp = fluid_fn = 0
    for (u, mr), vals in by_cell.items():
        actual = sum(vals) >= 3
        simp = u * (1 + mr) > 1.0
        fl = predict_stuck(u, mr, calls_per_task=5, rpm_limit=6000)
        simple_fp += int(simp and not actual)
        simple_fn += int(not simp and actual)
        fluid_fp += int(fl and not actual)
        fluid_fn += int(not fl and actual)

    return {
        "e9": {
            "floor60_2s_tipped": list(_e9_tipped("bucket_debit_floor60", 2.0)),
            "floor0_2s_tipped": list(_e9_tipped("bucket_debit_floor0", 2.0)),
            "floor0_10s_tipped": list(_e9_tipped("bucket_debit_floor0", 10.0)),
            "free_all_tipped": list(_e9_tipped("bucket_free")),
            "sliding60_all_tipped": list(_e9_tipped("sliding_60s_debit")),
            "drain_release_25_rescued": [sum(1 for r in dr25 if r["rescued"]), len(dr25)],
        },
        "e10": {
            "groq_reqs": len(e10_groq),
            "gemini_reqs": len(e10_gemini),
        },
        "e11": {
            "openai_documented": oai_e11,
            "spend_cap_wasted": sc_map,
        },
        "e12": {
            "hours": round(sum(float(r["duration_s"]) for r in e12_rows) / 3600.0),
            "false_alarms": sum(int(r["false_alarms"]) for r in e12_rows),
        },
        "e13": {
            "fixed_all_tipped": list(_e13_tipped("fixed_5s")),
            "random_2s_tipped": list(_e13_tipped("random_1_10s", 2.0)),
            "missing_all_tipped": list(_e13_tipped("missing")),
        },
        "e8_split": {
            "detect_s": round(e8_det[1]),
            "recover_s": round(e8_post[1]),
        },
        "bracket_misses": {
            "simple_fp": simple_fp,
            "simple_fn": simple_fn,
            "fluid_fp": fluid_fp,
            "fluid_fn": fluid_fn,
        },
    }
