"""Tests for gateway v0."""

import gzip
import json

from fastapi.testclient import TestClient
import httpx2 as httpx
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

        # Low traffic: the minimum allowance lets 3 retries through per window.
        for _ in range(3):
            client.post("/v1/chat/completions", json=_payload(), headers={"X-Stainless-Retry-Count": "1"})
        assert upstream_calls == 4

        # The 4th is over both the allowance and 10% -> shed without an upstream call.
        r2 = client.post("/v1/chat/completions", json=_payload(), headers={"X-Stainless-Retry-Count": "1"})
        assert r2.status_code == 429
        assert r2.headers["Retry-After"] == "5"
        assert r2.headers["x-should-retry"] == "false"
        assert upstream_calls == 4

        stats = client.get("/admin/stats").json()
        assert stats["forwarded"] == 4
        assert stats["shed_retries"] == 1
        assert stats["upstream_429s"] == 4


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

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal gw_calls
        gw_calls += 1
        return httpx.Response(
            429,
            json={"error": {"message": "shed", "type": "rate_limit_error"}},
            headers={"Retry-After": "0.01", "x-should-retry": "false"},
        )

    client = OpenAI(
        api_key="mock",
        base_url="http://gw.local/v1",
        max_retries=2,
        http_client=openai.DefaultHttpxClient(transport=httpx.MockTransport(handler)),
    )
    with pytest.raises(RateLimitError):
        client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[{"role": "user", "content": "hi"}],
        )
    assert gw_calls == 1


def test_detector_metrics_and_auto_protect() -> None:
    now = [0.0]
    upstream_status = [200]

    def handler(_request: httpx.Request) -> httpx.Response:
        if upstream_status[0] == 429:
            return httpx.Response(429, json={"error": {"code": "rate_limit_exceeded"}}, headers={"Retry-After": "5"})
        return httpx.Response(200, json={"id": "ok"})

    gw = create_app(
        upstream_url="http://mock.local",
        policy_name="passthrough",
        auto_protect=True,
        clock=lambda: now[0],
        transport=httpx.MockTransport(handler),
    )
    with TestClient(gw) as client:
        # Healthy baseline for 12 s
        for t in range(12):
            now[0] = float(t)
            r = client.post("/v1/chat/completions", json=_payload(), headers={"X-Stainless-Retry-Count": "0"})
            assert r.status_code == 200
        m = client.get("/metrics").json()
        assert m["state"] == "healthy"
        assert m["policy"] == "passthrough"

        # Persistent 429s + retries -> at_risk -> metastable after >30 s -> auto_protect switches
        upstream_status[0] = 429
        for t in range(12, 46):
            now[0] = float(t)
            client.post("/v1/chat/completions", json=_payload(), headers={"X-Stainless-Retry-Count": "1"})

        m2 = client.get("/metrics").json()
        assert m2["state"] == "metastable"
        assert m2["policy"] == "retry_budget"
        assert len(m2["auto_protect_events"]) == 1
        assert [c["to"] for c in m2["state_changes"]] == ["at_risk", "metastable"]


def test_gzip_upstream_reply_decodes_on_the_client() -> None:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers["accept-encoding"])
        return httpx.Response(
            200,
            content=gzip.compress(json.dumps({"id": "zipped"}).encode()),
            headers={"Content-Encoding": "gzip", "Content-Type": "application/json"},
        )

    gw = create_app(upstream_url="http://mock.local", transport=httpx.MockTransport(handler))
    with TestClient(gw) as client:
        r = client.post(
            "/v1/chat/completions",
            json=_payload(),
            headers={"Accept-Encoding": "gzip, made-up-encoding"},
        )
    assert r.json() == {"id": "zipped"}
    assert "content-encoding" not in r.headers
    # The client's list is not forwarded: it may name encodings the gateway cannot decode.
    assert "gzip" in seen[0] and "made-up-encoding" not in seen[0]
