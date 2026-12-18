"""Tests for tippingpoint.chaos (presets, modes, faults, TPM reservation, /report)."""

from fastapi.testclient import TestClient

from tippingpoint.chaos import FaultSpec, build_chaos_config, create_chaos_app


class _FakeClock:
    def __init__(self, t: float = 0.0) -> None:
        self.t = t

    def __call__(self) -> float:
        return self.t


def test_presets_build_expected_configs() -> None:
    groq = build_chaos_config("groq-measured")
    assert groq.rpm_limit == 10
    assert groq.reject_cost == "free"
    assert groq.retry_after_s == 6.0

    gemini = build_chaos_config("gemini-measured")
    assert gemini.limiter == "sliding"
    assert gemini.window_s == 60.0
    assert gemini.reject_cost == "free"

    oai = build_chaos_config("openai-documented")
    assert oai.limiter == "bucket"
    assert oai.reject_cost == "debit"
    assert oai.debt_floor_s == -60.0


def test_chaos_tpm_reserves_prompt_plus_max_tokens() -> None:
    clock = _FakeClock()
    cfg = build_chaos_config("openai-documented", rpm=6000, tpm=6000)
    # 1s bucket -> 100 tok capacity; request with max_tokens=150 exceeds 100 tok capacity.
    cfg.latency_base_s = 0.0
    cfg.latency_per_token_s = 0.0
    cfg.reject_latency_s = 0.0
    app = create_chaos_app(cfg, clock=clock)
    client = TestClient(app)
    r = client.post(
        "/v1/chat/completions",
        json={"model": "m", "messages": [{"role": "user", "content": "hi"}], "max_tokens": 150},
    )
    assert r.status_code == 429


def test_chaos_fault_spend_cap_and_report() -> None:
    clock = _FakeClock(0.0)
    fault = FaultSpec(fault="spend-cap", at_s=10.0, duration_s=5.0)
    cfg = build_chaos_config("openai-documented", rpm=6000, tpm=6_000_000, fault=fault)
    cfg.latency_base_s = 0.0
    cfg.latency_per_token_s = 0.0
    cfg.reject_latency_s = 0.0
    app = create_chaos_app(cfg, fault=fault, clock=clock)
    client = TestClient(app)

    # Pre-fault success
    clock.t = 1.0
    r1 = client.post(
        "/v1/chat/completions",
        headers={"X-Stainless-Retry-Count": "0", "x-tp-job-id": "job-1"},
        json={"model": "m", "messages": [{"role": "user", "content": "hi"}], "max_tokens": 1},
    )
    assert r1.status_code == 200

    # During spend-cap fault: insufficient_quota + retry wasted
    clock.t = 11.0
    r2 = client.post(
        "/v1/chat/completions",
        headers={"X-Stainless-Retry-Count": "1", "x-tp-job-id": "job-2"},
        json={"model": "m", "messages": [{"role": "user", "content": "hi"}], "max_tokens": 1},
    )
    assert r2.status_code == 429
    assert r2.json()["error"]["code"] == "insufficient_quota"
    assert "retry-after" not in {k.lower() for k in r2.headers}

    rep = client.get("/report").json()
    assert rep["wire_attempts"] == 2
    assert rep["successes"] == 1
    assert rep["retries_wasted_on_non_retryable_429s"] == 1
    assert rep["x_stainless_retry_count"] == {"0": 1, "1": 1}
    assert rep["jobs"]["total"] == 2
    assert rep["jobs"]["failed_non_retryable"] == 1


def test_chaos_missing_retry_after_fault() -> None:
    clock = _FakeClock(0.0)
    fault = FaultSpec(fault="missing-retry-after", at_s=0.0, duration_s=10.0)
    cfg = build_chaos_config("openai-documented", rpm=60, tpm=600_000, fault=fault)
    cfg.latency_base_s = 0.0
    cfg.latency_per_token_s = 0.0
    cfg.reject_latency_s = 0.0
    app = create_chaos_app(cfg, fault=fault, clock=clock)
    client = TestClient(app)

    # First request uses the 1-req/s bucket; second immediately gets 429 without Retry-After
    assert client.post("/v1/chat/completions", json={"messages": [{"role": "user", "content": "a"}], "max_tokens": 1}).status_code == 200
    r429 = client.post("/v1/chat/completions", json={"messages": [{"role": "user", "content": "a"}], "max_tokens": 1})
    assert r429.status_code == 429
    assert "retry-after" not in {k.lower() for k in r429.headers}
