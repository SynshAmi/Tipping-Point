"""Unit tests for metrics collection and JSON export."""

import json
from pathlib import Path

from tippingpoint.config import Config
from tippingpoint.engine import run_simulation
from tippingpoint.metrics import save_result


def test_metrics_series_and_json_export(tmp_path: Path) -> None:
    cfg = Config()
    result = run_simulation(cfg)

    out_file = save_result(result, tmp_path / "run.json")
    loaded = json.loads(out_file.read_text(encoding="utf-8"))

    assert "config" in loaded
    assert "summary" in loaded
    assert "series" in loaded

    n = int(cfg.total_duration_s)
    series = loaded["series"]
    for key in (
        "t_s",
        "tasks_arrived",
        "tasks_completed",
        "tasks_failed",
        "requests_sent",
        "requests_succeeded",
        "requests_rejected",
        "tokens_used",
        "wasted_tokens",
        "in_flight_tasks",
        "in_flight_requests",
        "rolling_goodput",
    ):
        assert len(series[key]) == n

    summary = loaded["summary"]
    for key in (
        "baseline_goodput",
        "recovered",
        "recovery_time_s",
        "metastable",
        "final_goodput_ratio",
        "relapsed",
        "retry_amplification",
        "rate_429",
        "wasted_request_share",
        "wasted_token_share",
        "p95_task_latency_s",
    ):
        assert key in summary
    assert 0.0 <= summary["wasted_request_share"] <= 1.0
