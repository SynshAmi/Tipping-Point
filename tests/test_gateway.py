"""Tests for gateway v0."""

from fastapi.testclient import TestClient
import httpx
import httpx2
import openai
from openai import OpenAI, RateLimitError
import pytest

from gateway.app import create_app


def _payload() -> dict:
    return {"model": "gpt-4o-mini", "messages": [{"role": "user", "content": "hello"}]}


def test_passthrough_returns_upstream_unchanged() -> None:
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if len(calls) == 1:
            return httpx.Response(200, json={"id": "ok-1"}, headers={"X-Custom": "yes"})
        return httpx.Response(
            429,
            json={"error": {"code": "rate_limit_exceeded"}},
            headers={"Retry-After": "5"},
        )

    gw = create_app(
        upstream_url="http://mock.local",
        policy_name="passthrough",
        transport=httpx.MockTransport(handler),
    )
    with TestClient(gw) as client:
        r1 = client.post("/v1/chat/completions", json=_payload(), headers={"X-Stainless-Retry-Count": "0"})
        r2 = client.post("/v1/chat/completions", json=_payload(), headers={"X-Stainless-Retry-Count": "1"})
        assert r1.status_code == 200
        assert r1.json() == {"id": "ok-1"}
        assert r1.headers["X-Custom"] == "yes"
        assert r2.status_code == 429
        assert r2.json() == {"error": {"code": "rate_limit_exceeded"}}
        assert r2.headers["Retry-After"] == "5"
        stats = client.get("/admin/stats").json()
        assert stats["forwarded"] == 2
        assert stats["shed_retries"] == 0
        assert stats["upstream_429s"] == 1


def test_retry_budget_rejects_excess_retries_without_upstream_call() -> None:
    upstream_calls = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal upstream_calls
        upstream_calls += 1
        return httpx.Response(429, json={"error": {"code": "rate_limit_exceeded"}}, headers={"Retry-After": "5"})

    gw = create_app(
        upstream_url="http://mock.local",
        policy_name="retry_budget",
        clock=lambda: 1.0,
        transport=httpx.MockTransport(handler),
    )
    with TestClient(gw) as client:
        # First attempt is always forwarded (records 1 request in budget window).
        r1 = client.post("/v1/chat/completions", json=_payload(), headers={"X-Stainless-Retry-Count": "0"})
        assert r1.status_code == 429
        assert upstream_calls == 1

        # 1 retry out of 1 request = 100% > 10% budget -> shed at gateway without upstream call.
        r2 = client.post("/v1/chat/completions", json=_payload(), headers={"X-Stainless-Retry-Count": "1"})
        assert r2.status_code == 429
        assert r2.headers["Retry-After"] == "5"
        assert r2.headers["x-should-retry"] == "false"
        assert upstream_calls == 1

        stats = client.get("/admin/stats").json()
        assert stats["forwarded"] == 1
        assert stats["shed_retries"] == 1
        assert stats["upstream_429s"] == 1


def test_retry_after_jitter_widens_within_bounds() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"error": {"code": "rate_limit_exceeded"}}, headers={"Retry-After": "5"})

    gw = create_app(
        upstream_url="http://mock.local",
        policy_name="passthrough",
        retry_after_jitter_s=2.0,
        seed=7,
        transport=httpx.MockTransport(handler),
    )
    with TestClient(gw) as client:
        vals = []
        for _ in range(10):
            r = client.post("/v1/chat/completions", json=_payload())
            assert r.status_code == 429
            ra = float(r.headers["Retry-After"])
            assert 5.0 <= ra <= 7.0
            vals.append(ra)
        assert len(set(vals)) > 1


def test_sdk_client_stops_retrying_on_x_should_retry_false() -> None:
    gw_calls = 0

    def handler(request: httpx2.Request) -> httpx2.Response:
        nonlocal gw_calls
        gw_calls += 1
        return httpx2.Response(
            429,
            json={"error": {"message": "shed", "type": "rate_limit_error"}},
            headers={"Retry-After": "0.01", "x-should-retry": "false"},
        )

    client = OpenAI(
        api_key="mock",
        base_url="http://gw.local/v1",
        max_retries=2,
        http_client=openai.DefaultHttpxClient(transport=httpx2.MockTransport(handler)),
    )
    with pytest.raises(RateLimitError):
        client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[{"role": "user", "content": "hi"}],
        )
    assert gw_calls == 1

