"""Local OpenAI-compatible chaos proxy reusing tippingpoint.provider.Provider."""

import asyncio
from collections import Counter, defaultdict
from dataclasses import dataclass
import json
import signal
import time
from typing import Any, Callable
import uuid

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
import uvicorn

from realhttp.mock import estimate_tokens
from tippingpoint.config import Config, make_rng_streams
from tippingpoint.provider import Provider

PRESETS: dict[str, dict[str, Any]] = {
    # Stage B (E10): Groq qwen/qwen3.8-27b (~10-req bucket, 1 tok/6s, 429s free, Retry-After: 6)
    "groq-measured": dict(
        limiter="bucket",
        bucket_capacity_s=60.0,
        reject_cost="free",
        failed_costs_quota=False,
        debt_floor_s=0.0,
        retry_after_s=6.0,
        rpm_limit=10,
        tpm_limit=8000,
    ),
    # Stage B (E10): Gemini gemini-3.5-flash-lite (~60s sliding, no Retry-After; 429s assumed free, E10b inconclusive)
    "gemini-measured": dict(
        limiter="sliding",
        window_s=60.0,
        reject_cost="free",
        failed_costs_quota=False,
        debt_floor_s=0.0,
        retry_after_s=0.0,
        rpm_limit=15,
        tpm_limit=32000,
    ),
    # OpenAI documented behavior (D22, D29): 1s bucket, -60s floor, 429s debit quota
    "openai-documented": dict(
        limiter="bucket",
        bucket_capacity_s=1.0,
        reject_cost="debit",
        failed_costs_quota=True,
        debt_floor_s=-60.0,
        retry_after_s=5.0,
        rpm_limit=6000,
        tpm_limit=7_000_000,
    ),
    # E9 modes
    "bucket_debit_floor60": dict(limiter="bucket", reject_cost="debit", failed_costs_quota=True, debt_floor_s=-60.0),
    "bucket_debit_floor0": dict(limiter="bucket", reject_cost="debit", failed_costs_quota=True, debt_floor_s=0.0),
    "bucket_free": dict(limiter="bucket", reject_cost="free", failed_costs_quota=False, debt_floor_s=0.0),
    "sliding_1s_debit": dict(limiter="sliding", window_s=1.0, reject_cost="debit", failed_costs_quota=True),
    "sliding_10s_debit": dict(limiter="sliding", window_s=10.0, reject_cost="debit", failed_costs_quota=True),
    "sliding_60s_debit": dict(limiter="sliding", window_s=60.0, reject_cost="debit", failed_costs_quota=True),
}


@dataclass
class FaultSpec:
    """Fault injection schedule for the chaos proxy."""

    fault: str = "burst"  # burst | missing-retry-after | random-retry-after | spend-cap | none
    at_s: float = 60.0
    duration_s: float = 10.0
    depth: float = 0.1
    jitter_s: float = 5.0


def build_chaos_config(
    mode: str = "openai-documented",
    rpm: int | None = None,
    tpm: int | None = None,
    fault: FaultSpec | None = None,
) -> Config:
    """Build a Config from a preset or E9 mode name."""
    if mode not in PRESETS:
        raise ValueError(f"Unknown mode/preset {mode!r}. Valid: {sorted(PRESETS)}")
    kw = dict(PRESETS[mode])
    if rpm is not None:
        kw["rpm_limit"] = rpm
    if tpm is not None:
        kw["tpm_limit"] = tpm
    if fault and fault.fault == "random-retry-after":
        kw["retry_after_jitter_s"] = fault.jitter_s
    kw.setdefault("burst_enabled", False)
    if fault and fault.fault == "burst":
        kw["burst_enabled"] = True
        kw["warmup_s"] = 0.0
        kw["baseline_window_s"] = fault.at_s
        kw["burst_capacity_fraction"] = fault.depth
        kw["burst_duration_s"] = fault.duration_s
        kw["total_duration_s"] = max(600.0, fault.at_s + fault.duration_s + 300.0)
    else:
        kw["burst_enabled"] = False
    return Config(**kw)


def create_chaos_app(
    config: Config,
    fault: FaultSpec | None = None,
    clock: Callable[[], float] | None = None,
) -> FastAPI:
    """Create the chaos proxy FastAPI app."""
    clock_fn = clock or time.monotonic
    spec = fault or FaultSpec(fault="none")
    rng = make_rng_streams(config)["provider_jitter"]
    provider = Provider(config, rng=rng)
    start_t = clock_fn()

    state: dict[str, Any] = {
        "wire_attempts": 0,
        "successes": 0,
        "num_429s": 0,
        "retry_counts": Counter(),
        "wasted_non_retryable": 0,
        "success_times": [],
        "jobs": defaultdict(lambda: {"attempts": 0, "successes": 0, "non_retryable": 0}),
    }

    def _now() -> float:
        return clock_fn() - start_t

    def _in_fault_window(now: float) -> bool:
        if now < spec.at_s:
            return False
        if spec.duration_s <= 0:
            return True
        return now < (spec.at_s + spec.duration_s)

    def build_report() -> dict[str, Any]:
        now = _now()
        attempts = state["wire_attempts"]
        succ = state["successes"]
        succ_times: list[float] = state["success_times"]

        # Goodput in requests/s (or successes/s) before fault vs after fault
        pre_end = min(now, spec.at_s) if spec.fault != "none" else now
        baseline_gp = (
            sum(1 for t in succ_times if t < pre_end) / pre_end
            if pre_end > 0
            else 0.0
        )

        fault_end = spec.at_s + spec.duration_s if spec.fault != "none" else 0.0
        post_window_start = max(0.0, now - 30.0)
        post_gp = (
            sum(1 for t in succ_times if t >= post_window_start) / min(30.0, now)
            if now > 0
            else 0.0
        )
        ratio = post_gp / baseline_gp if baseline_gp > 0 else (1.0 if succ > 0 else 0.0)

        # Sustained recovery (D21/D23): only recovered if final 30 s stays >= 0.9 * baseline.
        time_to_recover: float | None = None
        if spec.fault != "none" and now >= fault_end + 10.0 and baseline_gp > 0 and ratio >= 0.9:
            for sec in range(int(fault_end) + 10, int(now) + 1):
                win_gp = sum(1 for t in succ_times if sec - 10 <= t < sec) / 10.0
                if win_gp >= 0.9 * baseline_gp:
                    time_to_recover = round(sec - fault_end, 2)
                    break

        if ratio >= 0.9 or now < spec.at_s or (state["num_429s"] == 0 and ratio >= 0.5):
            verdict = "HEALTHY"
        elif ratio < 0.5 and (spec.fault == "none" or now >= fault_end + 30.0):
            verdict = "STUCK"
        else:
            verdict = "DEGRADED"

        report: dict[str, Any] = {
            "elapsed_s": round(now, 2),
            "wire_attempts": attempts,
            "successes": succ,
            "attempts_per_success": round(attempts / succ, 3) if succ > 0 else None,
            "x_stainless_retry_count": dict(sorted(state["retry_counts"].items())),
            "retries_wasted_on_non_retryable_429s": state["wasted_non_retryable"],
            "baseline_goodput_rps": round(baseline_gp, 3),
            "after_fault_goodput_rps": round(post_gp, 3),
            "time_to_recover_s": time_to_recover,
            "verdict": verdict,
        }
        if state["jobs"]:
            jobs = state["jobs"]
            report["jobs"] = {
                "total": len(jobs),
                "succeeded": sum(1 for j in jobs.values() if j["successes"] > 0),
                "failed_non_retryable": sum(1 for j in jobs.values() if j["non_retryable"] > 0),
                "attempts_per_job": round(
                    sum(j["attempts"] for j in jobs.values()) / len(jobs), 3
                ),
            }
        return report

    app = FastAPI(title="Tipping Point Chaos Proxy")
    app.state.build_report = build_report

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/report")
    async def report() -> dict[str, Any]:
        return build_report()

    @app.post("/v1/chat/completions")
    async def chat_completions(request: Request) -> JSONResponse:
        body = await request.json()
        now = _now()
        state["wire_attempts"] += 1

        raw_rc = request.headers.get("x-stainless-retry-count", "0")
        try:
            rc = int(raw_rc)
        except ValueError:
            rc = 0
        state["retry_counts"][str(rc)] += 1

        job_id = request.headers.get("x-tp-job-id")
        if job_id:
            state["jobs"][job_id]["attempts"] += 1

        # Spend-cap / insufficient_quota non-retryable 429 fault
        if spec.fault == "spend-cap" and _in_fault_window(now):
            state["num_429s"] += 1
            if rc > 0:
                state["wasted_non_retryable"] += 1
            if job_id:
                state["jobs"][job_id]["non_retryable"] += 1
            await asyncio.sleep(config.reject_latency_s)
            return JSONResponse(
                status_code=429,
                content={
                    "error": {
                        "message": "You exceeded your current quota, please check your plan and billing details.",
                        "type": "insufficient_quota",
                        "param": None,
                        "code": "insufficient_quota",
                    }
                },
            )

        # TPM: reserve prompt tokens + max_tokens up front
        messages = body.get("messages") or []
        max_toks = int(body.get("max_tokens") or body.get("max_completion_tokens") or 16)
        n_tokens = estimate_tokens(messages) + max(0, max_toks)

        resp = provider.try_acquire(now, n_tokens)
        if not resp.accepted:
            state["num_429s"] += 1
            await asyncio.sleep(resp.latency_s)
            headers: dict[str, str] = {}
            omit_ra = (
                spec.fault == "missing-retry-after" and _in_fault_window(now)
            ) or (config.retry_after_s <= 0.0 and config.retry_after_jitter_s <= 0.0)
            if not omit_ra and resp.retry_after_s is not None:
                headers["Retry-After"] = f"{resp.retry_after_s:g}"
            return JSONResponse(
                status_code=429,
                headers=headers,
                content={
                    "error": {
                        "message": "Rate limit reached for requests",
                        "type": "rate_limit_error",
                        "param": None,
                        "code": "rate_limit_exceeded",
                    }
                },
            )

        await asyncio.sleep(resp.latency_s)
        state["successes"] += 1
        state["success_times"].append(_now())
        if job_id:
            state["jobs"][job_id]["successes"] += 1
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
                    "prompt_tokens": estimate_tokens(messages),
                    "completion_tokens": min(1, max_toks),
                    "total_tokens": estimate_tokens(messages) + min(1, max_toks),
                },
            },
        )

    return app


def serve_chaos(
    mode: str,
    rpm: int | None,
    tpm: int | None,
    port: int,
    fault: FaultSpec,
) -> int:
    """Run the chaos proxy until Ctrl+C and print the final report."""
    cfg = build_chaos_config(mode=mode, rpm=rpm, tpm=tpm, fault=fault)
    app = create_chaos_app(cfg, fault=fault)
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    )

    def _on_sig(*_: Any) -> None:
        server.should_exit = True

    signal.signal(signal.SIGINT, _on_sig)
    try:
        server.run()
    finally:
        print("\n=== Chaos Proxy Report ===")
        print(json.dumps(app.state.build_report(), indent=2))
    return 0
