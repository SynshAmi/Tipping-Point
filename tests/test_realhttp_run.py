"""End-to-end smoke tests for realhttp.run load generator with the real OpenAI SDK."""

import asyncio

from realhttp.run import run_real_http
from tippingpoint.config import Config


def test_real_http_sdk_default_and_retry_budget() -> None:
    for policy in ("sdk_default", "retry_budget"):
        cfg = Config(
            policy=policy,
            seed=1,
            rpm_limit=600,
            tpm_limit=700_000,
            latency_base_s=0.02,
            latency_per_token_s=0.0,
            reject_latency_s=0.01,
            warmup_s=1.0,
            baseline_window_s=2.0,
            burst_enabled=True,
            burst_capacity_fraction=0.2,
            burst_duration_s=1.0,
            metastable_timeout_s=2.0,
            total_duration_s=6.0,
        )
        res = asyncio.run(run_real_http(cfg))
        s = res["summary"]
        assert s["tasks_arrived"] > 0
        assert s["requests_sent"] >= s["tasks_completed"]
        assert len(res["series"]["tasks_completed"]) == 6
