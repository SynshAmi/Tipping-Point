"""FastAPI OpenAI-compatible gateway reusing tippingpoint.policies."""

from contextlib import asynccontextmanager
import json
import os
import time
from typing import Any, Callable

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
import httpx2 as httpx
import numpy as np
from pydantic import BaseModel
from starlette.requests import ClientDisconnect

from gateway.detector import MetastabilityDetector
from tippingpoint.policies import RetryBudget


# Retries always allowed per 10 s budget window. Below about 3 requests/s this is
# more than the 10% share; above that it has no effect.
MIN_RETRIES_PER_WINDOW = 3

NON_RETRYABLE_CODES = frozenset({
    "insufficient_quota",
    "billing_hard_limit_reached",
    "spend_limit_exceeded",
    "quota_exceeded",
})


def _new_budget() -> RetryBudget:
    return RetryBudget(min_retries=MIN_RETRIES_PER_WINDOW)


def _is_non_retryable_429(content: bytes) -> bool:
    try:
        data = json.loads(content)
    except (ValueError, TypeError):
        return False
    err = data.get("error") if isinstance(data, dict) else None
    if not isinstance(err, dict):
        return False
    code = str(err.get("code") or "").lower()
    err_type = str(err.get("type") or "").lower()
    if code in NON_RETRYABLE_CODES or err_type in NON_RETRYABLE_CODES:
        return True
    msg = str(err.get("message") or "").lower()
    return "spend" in msg and "cap" in msg or "billing" in msg and "limit" in msg


class PolicyUpdate(BaseModel):
    """Payload for POST /admin/policy."""

    name: str
    retry_after_jitter_s: float | None = None
    auto_protect: bool | None = None


def create_app(
    upstream_url: str | None = None,
    policy_name: str = "passthrough",
    retry_after_jitter_s: float = 0.0,
    auto_protect: bool = False,
    clock: Callable[[], float] | None = None,
    seed: int = 42,
    transport: httpx.AsyncBaseTransport | None = None,
) -> FastAPI:
    """Create the gateway FastAPI app forwarding /v1/chat/completions to upstream_url."""
    target = (upstream_url or os.environ.get("GATEWAY_UPSTREAM_URL", "http://127.0.0.1:8001")).rstrip("/")
    clock_fn = clock or time.monotonic
    rng = np.random.default_rng(seed)

    if policy_name not in ("passthrough", "retry_budget"):
        raise ValueError(f"Unsupported gateway policy: {policy_name!r}")

    state: dict[str, Any] = {
        "policy": policy_name,
        "budget": _new_budget() if policy_name == "retry_budget" else None,
        "retry_after_jitter_s": float(retry_after_jitter_s),
        "auto_protect": auto_protect or os.environ.get("GATEWAY_AUTO_PROTECT") == "1",
        "auto_protect_events": [],
        "detector": MetastabilityDetector(),
        "start": clock_fn(),
        "forwarded": 0,
        "shed_retries": 0,
        "upstream_429s": 0,
        "non_retryable_429s": 0,
        "client": None,
    }

    def _now() -> float:
        return clock_fn() - state["start"]

    def _make_client() -> httpx.AsyncClient:
        kwargs: dict[str, Any] = {
            "base_url": target,
            "limits": httpx.Limits(
                max_connections=1000,
                max_keepalive_connections=500,
                keepalive_expiry=30.0,
            ),
            "timeout": httpx.Timeout(connect=10.0, read=65.0, write=10.0, pool=10.0),
        }
        if transport is not None:
            kwargs["transport"] = transport
        return httpx.AsyncClient(**kwargs)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        state["client"] = _make_client()
        try:
            yield
        finally:
            await state["client"].aclose()
            state["client"] = None

    app = FastAPI(title="Tipping Point Gateway v0", lifespan=lifespan)

    def _jittered_retry_after(base_header: str | None) -> str | None:
        jitter = state["retry_after_jitter_s"]
        if jitter <= 0.0:
            return base_header
        try:
            base_val = float(base_header) if base_header is not None else 5.0
        except ValueError:
            return base_header
        return f"{base_val + float(rng.uniform(0.0, jitter)):.3f}"

    @app.post("/v1/chat/completions")
    async def chat_completions(request: Request) -> Response:
        try:
            body = await request.body()
        except ClientDisconnect:
            return Response(status_code=499)
        raw_retry = request.headers.get("x-stainless-retry-count", "0")
        try:
            retry_count = int(raw_retry)
        except ValueError:
            retry_count = 0

        now = _now()
        detector: MetastabilityDetector = state["detector"]
        budget: RetryBudget | None = state["budget"]
        if state["policy"] == "retry_budget" and budget is not None and retry_count > 0:
            if budget.next_delay(retry_count, now, None) is None:
                state["shed_retries"] += 1
                detector.record(now, is_retry=True, forwarded=False, is_429=False)
                ra = _jittered_retry_after("5") or "5"
                return JSONResponse(
                    status_code=429,
                    headers={"Retry-After": ra, "x-should-retry": "false"},
                    content={
                        "error": {
                            "message": "Retry budget exceeded at gateway",
                            "type": "rate_limit_error",
                            "param": None,
                            "code": "rate_limit_exceeded",
                        }
                    },
                )

        if state["client"] is None:
            state["client"] = _make_client()
        client: httpx.AsyncClient = state["client"]

        # Without accept-encoding here, httpx asks only for encodings it can decode.
        forward_headers = {
            k: v
            for k, v in request.headers.items()
            if k.lower() not in ("host", "content-length", "accept-encoding")
        }
        state["forwarded"] += 1
        try:
            upstream_resp = await client.post(
                "/v1/chat/completions",
                content=body,
                headers=forward_headers,
            )
        except httpx.RequestError as exc:
            return JSONResponse(
                status_code=502,
                content={"error": {"message": str(exc), "type": "upstream_error"}},
            )
        t_resp = _now()

        is_up_429 = upstream_resp.status_code == 429
        non_retryable = is_up_429 and _is_non_retryable_429(upstream_resp.content)
        if is_up_429:
            state["upstream_429s"] += 1
        if non_retryable:
            state["non_retryable_429s"] += 1
        if state["policy"] == "retry_budget" and budget is not None:
            budget.on_result(upstream_resp.status_code < 400, t_resp)

        prev_det_state = detector.state
        detector.record(
            t_resp, is_retry=retry_count > 0, forwarded=True, is_429=is_up_429
        )
        if (
            state["auto_protect"]
            and state["policy"] == "passthrough"
            and prev_det_state != "metastable"
            and detector.state == "metastable"
        ):
            state["policy"] = "retry_budget"
            state["budget"] = _new_budget()
            state["auto_protect_events"].append(
                {"t_s": round(t_resp, 3), "from": "passthrough", "to": "retry_budget"}
            )

        # upstream_resp.content is already decoded, so content-encoding no longer applies.
        resp_headers = {
            k: v
            for k, v in upstream_resp.headers.items()
            if k.lower()
            not in ("content-length", "content-encoding", "transfer-encoding", "connection")
        }
        if non_retryable:
            resp_headers = {
                k: v for k, v in resp_headers.items() if k.lower() != "x-should-retry"
            }
            resp_headers["x-should-retry"] = "false"
        if upstream_resp.status_code == 429 and state["retry_after_jitter_s"] > 0.0:
            ra = _jittered_retry_after(upstream_resp.headers.get("retry-after"))
            if ra is not None:
                resp_headers = {
                    k: v for k, v in resp_headers.items() if k.lower() != "retry-after"
                }
                resp_headers["Retry-After"] = ra

        return Response(
            content=upstream_resp.content,
            status_code=upstream_resp.status_code,
            headers=resp_headers,
            media_type=upstream_resp.headers.get("content-type", "application/json"),
        )

    @app.post("/admin/policy")
    async def set_policy(req: PolicyUpdate) -> dict[str, Any]:
        if req.name not in ("passthrough", "retry_budget"):
            raise HTTPException(status_code=400, detail=f"Unknown policy: {req.name!r}")
        if req.name != state["policy"]:
            state["policy"] = req.name
            state["budget"] = _new_budget() if req.name == "retry_budget" else None
        if req.retry_after_jitter_s is not None:
            state["retry_after_jitter_s"] = float(req.retry_after_jitter_s)
        if req.auto_protect is not None:
            state["auto_protect"] = bool(req.auto_protect)
        return {
            "ok": True,
            "policy": state["policy"],
            "retry_after_jitter_s": state["retry_after_jitter_s"],
            "auto_protect": state["auto_protect"],
        }

    @app.get("/metrics")
    async def get_metrics() -> dict[str, Any]:
        snap = state["detector"].snapshot(_now())
        snap["policy"] = state["policy"]
        snap["auto_protect"] = state["auto_protect"]
        snap["auto_protect_events"] = list(state["auto_protect_events"])
        return snap

    @app.get("/admin/stats")
    async def get_stats() -> dict[str, Any]:
        return {
            "policy": state["policy"],
            "retry_after_jitter_s": state["retry_after_jitter_s"],
            "forwarded": state["forwarded"],
            "shed_retries": state["shed_retries"],
            "upstream_429s": state["upstream_429s"],
        }

    return app


app = create_app()
