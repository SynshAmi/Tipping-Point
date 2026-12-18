"""Run E11 client comparison on the tippingpoint chaos proxy (plus Stage E spend-cap check)."""

import asyncio
import csv
import multiprocessing
from pathlib import Path
import socket
import threading
import time
from typing import Any

import httpx2 as httpx
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from openai import AsyncOpenAI, RateLimitError
from tenacity import AsyncRetrying, retry_if_exception_type, stop_after_attempt, wait_exponential
import uvicorn

from gateway.app import create_app as create_gateway_app
from tippingpoint.chaos import FaultSpec, build_chaos_config, create_chaos_app

SEEDS = [1, 2, 3]
DURATION_S = 180.0
CALLS_PER_JOB = 5
JOB_DEADLINE_S = 60.0
UTILIZATION = 0.8

PRESET_SETTINGS: dict[str, dict[str, Any]] = {
    "openai-documented": dict(rpm=600, tpm=700_000),
}

SETUPS = ["sdk_default", "sdk_tenacity", "paced_queue", "litellm_router", "gateway"]
OUT_RUNS = Path("results/e11_runs.csv")
OUT_SUMMARY = Path("results/e11_summary.csv")
OUT_SPEND_CAP = Path("results/e11_spend_cap.csv")
OUT_PNG = Path("results/e11.png")


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class _LocalServer:
    def __init__(self, app: Any) -> None:
        self.port = _free_port()
        self.base_url = f"http://127.0.0.1:{self.port}/v1"
        self.root_url = f"http://127.0.0.1:{self.port}"
        self._srv = uvicorn.Server(
            uvicorn.Config(app, host="127.0.0.1", port=self.port, log_level="error", access_log=False)
        )
        self._thread = threading.Thread(target=self._srv.run, daemon=True)

    def __enter__(self) -> "_LocalServer":
        self._thread.start()
        deadline = time.monotonic() + 10.0
        while not self._srv.started and time.monotonic() < deadline:
            time.sleep(0.05)
        return self

    def __exit__(self, *_: Any) -> None:
        self._srv.should_exit = True
        self._thread.join(timeout=5.0)


class _AsyncTokenBucket:
    """Simple asyncio token-bucket pacer at 80% of limit (OpenAI-cookbook style)."""

    def __init__(self, rate_rps: float) -> None:
        self.rate = rate_rps
        self.cap = max(1.0, rate_rps)
        self.tokens = self.cap
        self.last = time.monotonic()
        self._lock = asyncio.Lock()

    async def acquire(self) -> None:
        while True:
            async with self._lock:
                now = time.monotonic()
                self.tokens = min(self.cap, self.tokens + (now - self.last) * self.rate)
                self.last = now
                if self.tokens >= 1.0:
                    self.tokens -= 1.0
                    return
                wait_s = (1.0 - self.tokens) / self.rate
            await asyncio.sleep(wait_s)


async def _run_job(
    setup: str,
    job_id: str,
    client_obj: Any,
    pacer: _AsyncTokenBucket | None,
    deadline: float,
) -> tuple[bool, float]:
    t0 = time.monotonic()
    for _ in range(CALLS_PER_JOB):
        if time.monotonic() > deadline:
            return False, time.monotonic() - t0
        try:
            if setup == "sdk_default" or setup == "gateway":
                await client_obj.chat.completions.create(
                    model="m",
                    messages=[{"role": "user", "content": "hi"}],
                    max_tokens=4,
                    extra_headers={"x-tp-job-id": job_id},
                )
            elif setup == "sdk_tenacity":
                async for attempt in AsyncRetrying(
                    stop=stop_after_attempt(3),
                    wait=wait_exponential(min=1, max=8),
                    retry=retry_if_exception_type(RateLimitError),
                    reraise=True,
                ):
                    with attempt:
                        await client_obj.chat.completions.create(
                            model="m",
                            messages=[{"role": "user", "content": "hi"}],
                            max_tokens=4,
                            extra_headers={"x-tp-job-id": job_id},
                        )
            elif setup == "paced_queue":
                assert pacer is not None
                await pacer.acquire()
                await client_obj.chat.completions.create(
                    model="m",
                    messages=[{"role": "user", "content": "hi"}],
                    max_tokens=4,
                    extra_headers={"x-tp-job-id": job_id},
                )
            elif setup == "litellm_router":
                await client_obj.acompletion(
                    model="m",
                    messages=[{"role": "user", "content": "hi"}],
                    max_tokens=4,
                    extra_headers={"x-tp-job-id": job_id},
                )
        except Exception:
            return False, time.monotonic() - t0
    return True, time.monotonic() - t0


async def _run_workload(
    setup: str,
    target_url: str,
    rpm: int,
    duration_s: float,
    seed: int,
) -> tuple[int, float]:
    rng = np.random.default_rng(seed)
    job_rate = UTILIZATION * (rpm / 60.0) / CALLS_PER_JOB
    http_client = httpx.AsyncClient(
        limits=httpx.Limits(max_connections=500, max_keepalive_connections=200),
        timeout=httpx.Timeout(connect=10.0, read=65.0, write=10.0, pool=10.0),
    )
    pacer = _AsyncTokenBucket(UTILIZATION * (rpm / 60.0)) if setup == "paced_queue" else None

    if setup == "litellm_router":
        from litellm import Router

        client_obj: Any = Router(
            model_list=[
                {
                    "model_name": "m",
                    "litellm_params": {
                        "model": "openai/m",
                        "api_base": target_url,
                        "api_key": "k",
                    },
                }
            ],
            num_retries=2,
        )
    else:
        max_ret = 0 if setup == "paced_queue" else 2
        client_obj = AsyncOpenAI(
            api_key="k",
            base_url=target_url,
            max_retries=max_ret,
            http_client=http_client,
        )

    tasks: list[asyncio.Task[tuple[bool, float]]] = []
    start = time.monotonic()
    end = start + duration_s
    idx = 0
    while True:
        now = time.monotonic()
        if now >= end:
            break
        tasks.append(
            asyncio.create_task(
                _run_job(setup, f"j-{idx}", client_obj, pacer, min(end, now + JOB_DEADLINE_S))
            )
        )
        idx += 1
        dt = float(rng.exponential(1.0 / job_rate))
        await asyncio.sleep(min(dt, max(0.0, end - time.monotonic())))

    results = await asyncio.gather(*tasks)
    await http_client.aclose()
    completed = sum(1 for ok, _ in results if ok)
    latencies = [lat for ok, lat in results if ok]
    p95 = float(np.percentile(latencies, 95)) if latencies else 0.0
    return completed, p95


def _run_one(preset: str, setup: str, seed: int) -> dict[str, Any]:
    ps = PRESET_SETTINGS[preset]
    fault = FaultSpec(fault="burst", at_s=60.0, duration_s=10.0, depth=0.1)
    cfg = build_chaos_config(preset, rpm=ps["rpm"], tpm=ps["tpm"], fault=fault)
    cfg.latency_base_s = 0.05
    cfg.latency_per_token_s = 0.0
    chaos_app = create_chaos_app(cfg, fault=fault)

    with _LocalServer(chaos_app) as chaos_srv:
        if setup == "gateway":
            gw_app = create_gateway_app(upstream_url=chaos_srv.root_url, policy_name="retry_budget")
            with _LocalServer(gw_app) as gw_srv:
                completed, p95 = asyncio.run(
                    _run_workload(setup, gw_srv.base_url, ps["rpm"], DURATION_S, seed)
                )
        else:
            completed, p95 = asyncio.run(
                _run_workload(setup, chaos_srv.base_url, ps["rpm"], DURATION_S, seed)
            )
        rep = chaos_app.state.build_report()

    jobs = rep.get("jobs", {})
    total_jobs = int(jobs.get("total", completed))
    succ = int(rep["successes"])
    wire = int(rep["wire_attempts"])
    return {
        "preset": preset,
        "setup": setup,
        "seed": seed,
        "total_jobs": total_jobs,
        "completed_jobs": completed,
        "abandoned_jobs": max(0, total_jobs - completed),
        "attempts_per_job": jobs.get("attempts_per_job"),
        "attempts_per_call": round(wire / succ, 3) if succ > 0 else None,
        "recovery_time_s": rep["time_to_recover_s"],
        "p95_latency_s": round(p95, 3),
        "verdict": rep["verdict"],
        "wire_attempts": wire,
        "successes": succ,
    }


def _run_spend_cap_pair() -> list[dict[str, Any]]:
    rows = []
    fault = FaultSpec(fault="spend-cap", at_s=20.0, duration_s=30.0)
    for setup in ("sdk_default", "gateway"):
        cfg = build_chaos_config("openai-documented", rpm=600, tpm=700_000, fault=fault)
        cfg.latency_base_s = 0.05
        cfg.latency_per_token_s = 0.0
        chaos_app = create_chaos_app(cfg, fault=fault)
        with _LocalServer(chaos_app) as chaos_srv:
            if setup == "gateway":
                gw_app = create_gateway_app(upstream_url=chaos_srv.root_url, policy_name="retry_budget")
                with _LocalServer(gw_app) as gw_srv:
                    completed, p95 = asyncio.run(_run_workload(setup, gw_srv.base_url, 600, 60.0, 1))
            else:
                completed, p95 = asyncio.run(_run_workload(setup, chaos_srv.base_url, 600, 60.0, 1))
            rep = chaos_app.state.build_report()
        rows.append(
            {
                "setup": setup,
                "completed_jobs": completed,
                "wire_attempts": rep["wire_attempts"],
                "retries_wasted_on_non_retryable_429s": rep["retries_wasted_on_non_retryable_429s"],
                "attempts_per_job": rep.get("jobs", {}).get("attempts_per_job"),
                "verdict": rep["verdict"],
            }
        )
    return rows


def _summarize_and_plot(rows: list[dict[str, Any]]) -> None:
    summary_rows = []
    for preset in PRESET_SETTINGS:
        for setup in SETUPS:
            sub = [r for r in rows if r["preset"] == preset and r["setup"] == setup]
            recs = [float(r["recovery_time_s"]) for r in sub if r["recovery_time_s"] is not None]
            order = {"HEALTHY": 0, "DEGRADED": 1, "STUCK": 2}
            verdicts = sorted((r["verdict"] for r in sub), key=lambda v: order.get(v, 1))
            med_verdict = verdicts[len(verdicts) // 2]
            summary_rows.append(
                {
                    "preset": preset,
                    "setup": setup,
                    "med_completed_jobs": round(float(np.median([r["completed_jobs"] for r in sub])), 1),
                    "med_abandoned_jobs": round(float(np.median([r["abandoned_jobs"] for r in sub])), 1),
                    "med_attempts_per_job": round(float(np.median([r["attempts_per_job"] for r in sub])), 2),
                    "med_attempts_per_call": round(float(np.median([r["attempts_per_call"] for r in sub])), 3),
                    "med_recovery_s": round(float(np.median(recs)), 1) if (med_verdict == "HEALTHY" and recs) else None,
                    "med_p95_s": round(float(np.median([r["p95_latency_s"] for r in sub])), 2),
                    "verdict": med_verdict,
                }
            )
    with OUT_SUMMARY.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(summary_rows[0].keys()))
        w.writeheader()
        w.writerows(summary_rows)

    fig, axes = plt.subplots(1, len(PRESET_SETTINGS), figsize=(6.5 * len(PRESET_SETTINGS), 4.2), squeeze=False)
    for ax, preset in zip(axes[0], PRESET_SETTINGS):
        sub = [r for r in summary_rows if r["preset"] == preset]
        x = np.arange(len(SETUPS))
        vals = [r["med_completed_jobs"] for r in sub]
        colors = ["#0C1B48" if r["verdict"] == "HEALTHY" else "#F2EA1E" for r in sub]
        ax.bar(x, vals, color=colors, edgecolor="#0C1B48")
        ax.set_xticks(x)
        ax.set_xticklabels(SETUPS, rotation=20, ha="right", fontsize=8)
        ax.set_ylabel("Median completed jobs (3 min)")
        ax.set_title(f"E11 — {preset}")
    fig.tight_layout()
    OUT_PNG.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT_PNG, dpi=150)
    plt.close(fig)


def main() -> None:
    tasks = [(p, st, s) for p in PRESET_SETTINGS for st in SETUPS for s in SEEDS]
    with multiprocessing.Pool(processes=15) as pool:
        rows = pool.starmap(_run_one, tasks)

    OUT_RUNS.parent.mkdir(parents=True, exist_ok=True)
    with OUT_RUNS.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    _summarize_and_plot(rows)

    spend_rows = _run_spend_cap_pair()
    with OUT_SPEND_CAP.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(spend_rows[0].keys()))
        w.writeheader()
        w.writerows(spend_rows)

    print(f"E11 done: {len(rows)} runs + {len(spend_rows)} spend-cap runs.")


if __name__ == "__main__":
    main()
