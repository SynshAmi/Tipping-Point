"""Tests for Stage E: gateway non-retryable 429 detection and x-should-retry: false."""

import asyncio
import httpx2 as httpx
from openai import AsyncOpenAI, RateLimitError
import pytest

from gateway.app import create_app as create_gateway_app
from tippingpoint.chaos import FaultSpec, build_chaos_config, create_chaos_app


def test_gateway_marks_non_retryable_429_with_x_should_retry_false() -> None:
    async def _run() -> None:
        fault = FaultSpec(fault="spend-cap", at_s=0.0, duration_s=60.0)
        cfg = build_chaos_config("openai-documented", rpm=6000, tpm=6_000_000, fault=fault)
        cfg.reject_latency_s = 0.0
        chaos_app = create_chaos_app(cfg, fault=fault)
        gw_app = create_gateway_app(
            upstream_url="http://chaos",
            policy_name="passthrough",
            transport=httpx.ASGITransport(app=chaos_app),
        )
        gw_client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=gw_app),
            base_url="http://gateway/v1",
        )
        sdk = AsyncOpenAI(
            api_key="test",
            base_url="http://gateway/v1",
            max_retries=2,
            http_client=gw_client,
        )
        with pytest.raises(RateLimitError):
            await sdk.chat.completions.create(
                model="m",
                messages=[{"role": "user", "content": "hi"}],
                max_tokens=1,
            )
        await gw_client.aclose()

        # Verify SDK did NOT retry: exactly 1 wire attempt on chaos, 0 wasted retries.
        rep = chaos_app.state.build_report()
        assert rep["wire_attempts"] == 1
        assert rep["retries_wasted_on_non_retryable_429s"] == 0

    asyncio.run(_run())
