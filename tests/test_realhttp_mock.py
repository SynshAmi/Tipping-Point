"""Tests for the FastAPI HTTP mock provider."""

from fastapi.testclient import TestClient

from realhttp.mock import create_app
from tippingpoint.config import Config


def _payload(chars: int = 400) -> dict:
    return {
        "model": "gpt-4o-mini",
        "messages": [{"role": "user", "content": "x" * chars}],
    }


def test_rate_limit_enforced_and_429_has_retry_after() -> None:
    now = [0.0]
    cfg = Config(
        rpm_limit=120,  # 2 req/s, 1 s bucket -> capacity 2 requests
        tpm_limit=1_000_000,
        latency_base_s=0.0,
        latency_per_token_s=0.0,
        reject_latency_s=0.0,
        retry_after_s=5.0,
        burst_enabled=False,
    )
    client = TestClient(create_app(cfg, clock=lambda: now[0]))

    r1 = client.post("/v1/chat/completions", json=_payload(400))
    r2 = client.post("/v1/chat/completions", json=_payload(400))
    r3 = client.post("/v1/chat/completions", json=_payload(400))

    assert r1.status_code == 200
    assert r1.json()["usage"]["prompt_tokens"] == 100
    assert r2.status_code == 200
    assert r3.status_code == 429
    assert r3.headers["Retry-After"] == "5"
    assert r3.json()["error"]["type"] == "rate_limit_error"

    stats = client.get("/admin/stats").json()
    assert stats["requests_total"] == 3
    assert stats["requests_accepted"] == 2
    assert stats["requests_rejected"] == 1


def test_burst_reduces_capacity() -> None:
    now = [0.0]
    cfg = Config(
        rpm_limit=600,  # 10 req/s, 1 s bucket -> capacity 10
        tpm_limit=1_000_000,
        latency_base_s=0.0,
        latency_per_token_s=0.0,
        reject_latency_s=0.0,
        burst_enabled=False,
    )
    client = TestClient(create_app(cfg, clock=lambda: now[0]))

    # Drain bucket completely at t=0.
    for _ in range(10):
        assert client.post("/v1/chat/completions", json=_payload(40)).status_code == 200
    assert client.post("/v1/chat/completions", json=_payload(40)).status_code == 429

    # Inject 20% capacity burst for 10 s, then advance 1 s -> only 2 requests refilled.
    b = client.post("/admin/burst", json={"fraction": 0.2, "duration": 10.0})
    assert b.status_code == 200
    now[0] = 1.0

    assert client.post("/v1/chat/completions", json=_payload(40)).status_code == 200
    assert client.post("/v1/chat/completions", json=_payload(40)).status_code == 200
    assert client.post("/v1/chat/completions", json=_payload(40)).status_code == 429


def test_admin_config_updates_toggles() -> None:
    now = [0.0]
    cfg = Config(
        rpm_limit=60,
        tpm_limit=1_000_000,
        latency_base_s=0.0,
        latency_per_token_s=0.0,
        reject_latency_s=0.0,
        burst_enabled=False,
    )
    client = TestClient(create_app(cfg, clock=lambda: now[0]))
    res = client.post("/admin/config", json={"failed_costs_quota": True, "key_cooldown": True})
    assert res.status_code == 200
    data = res.json()
    assert data["failed_costs_quota"] is True
    assert data["key_cooldown"] is True
