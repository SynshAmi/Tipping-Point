"""Parallel parameter sweep runner saving per-run JSONs and combined CSV."""

import csv
import itertools
import multiprocessing
from pathlib import Path
from typing import Any

from tippingpoint.config import Config
from tippingpoint.engine import run_simulation
from tippingpoint.metrics import save_result


def _run_one(
    task: tuple[str, dict[str, Any], dict[str, Any], str],
) -> dict[str, Any]:
    run_id, grid_params, all_params, out_json = task
    cfg = Config(**all_params)
    res = run_simulation(cfg)
    save_result(res, out_json)
    return {"run_id": run_id, **grid_params, **res["summary"]}


def run_sweep(
    grid: dict[str, list[Any]],
    out_dir: str | Path,
    overrides: dict[str, Any] | None = None,
    workers: int | None = None,
) -> list[dict[str, Any]]:
    """Run all grid combinations in parallel, saving per-run JSONs and summary.csv."""
    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    fixed = dict(overrides or {})

    keys = list(grid.keys())
    combos = list(itertools.product(*(grid[k] for k in keys))) if keys else [()]

    tasks: list[tuple[str, dict[str, Any], dict[str, Any], str]] = []
    for idx, values in enumerate(combos):
        grid_params = dict(zip(keys, values))
        all_params = {**fixed, **grid_params}
        run_id = f"run_{idx:04d}"
        json_file = str(out_path / f"{run_id}.json")
        tasks.append((run_id, grid_params, all_params, json_file))

    if workers == 1 or len(tasks) <= 1:
        rows = [_run_one(t) for t in tasks]
    else:
        with multiprocessing.Pool(processes=workers) as pool:
            rows = pool.map(_run_one, tasks)

    if rows:
        csv_path = out_path / "summary.csv"
        fieldnames = list(rows[0].keys())
        with csv_path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)

    return rows
