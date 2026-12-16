"""FastAPI mock OpenAI Chat Completions server backed by tippingpoint.provider.Provider.

Token approximation: prompt token count is estimated as ``max(1, total_chars // 4)``
where ``total_chars`` is the sum of ``len(message["content"])`` across all messages.
"""

import asyncio
import time
import uuid
from typing import Any, Callable

from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from tippingpoint.config import Config, make_rng_streams
from tippingpoint.provider import Provider


class BurstRequest(BaseModel):
    """Payload for POST /admin/burst."""

    fraction: float
    duration: float


class ConfigUpdate(BaseModel):
    """Payload for POST /admin/config."""

    failed_costs_quota: bool | None = None
    failed_costs_tokens: bool | None = None
    context_inflation: bool | None = None
    key_cooldown: bool | None = None
    rpm_limit: int | None = None
    tpm_limit: int | None = None
    retry_after_s: float | None = None
    retry_after_jitter_s: float | None = None
    seed: int | None = None
    reset: bool = False


def estimate_tokens(messages: list[dict[str, Any]]) -> int:
    """Estimate token count from message character length (total_chars // 4)."""
    total_chars = sum(len(str(m.get("content", ""))) for m in messages)
    return max(1, total_chars // 4)


def create_app(
    config: Config | None = None,
    clock: Callable[[], float] | None = None,
) -> FastAPI:
    """Create the mock provider FastAPI app driven by wall-clock (or custom) time."""
    clock_fn = clock or time.monotonic
    base_cfg = config or Config(burst_enabled=False)
    state: dict[str, Any] = {}

    def _init_provider(cfg: Config) -> None:
        rng = make_rng_streams(cfg)["provider_jitter"]
        state["config"] = cfg
        state["start"] = clock_fn()
        state["provider"] = Provider(cfg, rng=rng)
        state["total"] = 0
        state["accepted"] = 0
        state["rejected"] = 0

    _init_provider(base_cfg)

    def _now() -> float:
        return clock_fn() - state["start"]

    app = FastAPI(title="Tipping Point Mock Provider")

    @app.post("/v1/chat/completions")
    async def chat_completions(body: dict[str, Any]) -> JSONResponse:
        messages = body.get("messages") or []
        n_tokens = estimate_tokens(messages)
        provider: Provider = state["provider"]
        now = _now()
        resp = provider.try_acquire(now, n_tokens)
        state["total"] += 1

        if not resp.accepted:
            state["rejected"] += 1
            await asyncio.sleep(resp.latency_s)
            retry_after = (
                f"{resp.retry_after_s:g}" if resp.retry_after_s is not None else "5"
            )
            return JSONResponse(
                status_code=429,
                headers={"Retry-After": retry_after},
                content={
                    "error": {
                        "message": "Rate limit reached for requests",
                        "type": "rate_limit_error",
                        "param": None,
                        "code": "rate_limit_exceeded",
                    }
                },
            )

        state["accepted"] += 1
        await asyncio.sleep(resp.latency_s)
        return JSONResponse(
            status_code=200,
            content={
                "id": f"chatcmpl-{uuid.uuid4().hex[:12]}",
                "object": "chat.completion",
                "created": int(time.time()),
                "model": body.get("model", "gpt-4o-mini"),
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": "ok"},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {
                    "prompt_tokens": n_tokens,
                    "completion_tokens": 1,
                    "total_tokens": n_tokens + 1,
                },
            },
        )

    @app.post("/admin/burst")
    async def inject_burst(req: BurstRequest) -> dict[str, Any]:
        provider: Provider = state["provider"]
        now = _now()
        try:
            provider.start_burst(now, req.fraction, req.duration)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return {"ok": True, "start_s": now, "fraction": req.fraction, "duration": req.duration}

    @app.post("/admin/config")
    async def update_config(req: ConfigUpdate) -> dict[str, Any]:
        cfg: Config = state["config"]
        needs_reset = req.reset or req.rpm_limit is not None or req.tpm_limit is not None or req.seed is not None
        for field in (
            "failed_costs_quota",
            "failed_costs_tokens",
            "context_inflation",
            "key_cooldown",
            "rpm_limit",
            "tpm_limit",
            "retry_after_s",
            "retry_after_jitter_s",
            "seed",
        ):
            val = getattr(req, field)
            if val is not None:
                setattr(cfg, field, val)
        if needs_reset:
            _init_provider(cfg)
        return {
            "ok": True,
            "reset": needs_reset,
            "failed_costs_quota": cfg.failed_costs_quota,
            "failed_costs_tokens": cfg.failed_costs_tokens,
            "context_inflation": cfg.context_inflation,
            "key_cooldown": cfg.key_cooldown,
            "rpm_limit": cfg.rpm_limit,
            "tpm_limit": cfg.tpm_limit,
        }

    @app.get("/admin/stats")
    async def get_stats() -> dict[str, Any]:
        provider: Provider = state["provider"]
        cfg: Config = state["config"]
        now = _now()
        return {
            "now_s": now,
            "req_tokens": provider.req_tokens,
            "tok_tokens": provider.tok_tokens,
            "requests_total": state["total"],
            "requests_accepted": state["accepted"],
            "requests_rejected": state["rejected"],
            "cooldown_active": cfg.key_cooldown and now < provider.cooldown_until_s,
            "cooldown_triggers": provider.cooldown_triggers,
            "cooldown_time_s": provider.cooldown_time_s,
            "config": {
                "rpm_limit": cfg.rpm_limit,
                "tpm_limit": cfg.tpm_limit,
                "failed_costs_quota": cfg.failed_costs_quota,
                "failed_costs_tokens": cfg.failed_costs_tokens,
                "context_inflation": cfg.context_inflation,
                "key_cooldown": cfg.key_cooldown,
            },
        }

    return app


app = create_app()
