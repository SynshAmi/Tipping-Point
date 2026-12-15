"""Tests for the parallel sweep runner."""

import csv
from pathlib import Path

from tippingpoint.sweep import run_sweep


def test_sweep_tiny_grid_creates_jsons_and_csv(tmp_path: Path) -> None:
    grid = {
        "policy": ["no_retry", "sdk_default"],
        "seed": [1, 2],
    }
    overrides = {
        "warmup_s": 5.0,
        "baseline_window_s": 5.0,
        "burst_duration_s": 5.0,
        "metastable_timeout_s": 10.0,
        "total_duration_s": 30.0,
    }
    rows = run_sweep(grid, out_dir=tmp_path, overrides=overrides, workers=2)

    assert len(rows) == 4
    for idx in range(4):
        assert (tmp_path / f"run_{idx:04d}.json").exists()

    csv_path = tmp_path / "summary.csv"
    assert csv_path.exists()
    with csv_path.open(encoding="utf-8") as f:
        csv_rows = list(csv.DictReader(f))
    assert len(csv_rows) == 4
    assert {r["policy"] for r in csv_rows} == {"no_retry", "sdk_default"}
    assert {r["seed"] for r in csv_rows} == {"1", "2"}
