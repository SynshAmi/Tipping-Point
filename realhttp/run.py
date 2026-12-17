"""Asyncio load generator using the official OpenAI Python SDK against realhttp.mock."""

import argparse
import asyncio
import contextvars
from dataclasses import replace
import json
from pathlib import Path
import socket
import threading
import time
from typing import Any

import httpx2
import openai
from openai import AsyncOpenAI, RateLimitError
import uvicorn

from realhttp.mock import create_app
from tippingpoint.config import Config, make_rng_streams
from tippingpoint.metrics import MetricsCollector, save_result
from tippingpoint.policies import make_policy

_TASK_CTX: contextvars.ContextVar[dict[str, Any] | None] = contextvars.ContextVar(
    "realhttp_task_ctx", default=None
)


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class _LocalMockServer:
    """Run realhttp.mock in a background thread on a free localhost port."""

    def __init__(self, config: Config) -> None:
        self.port = _free_port()
        self.base_url = f"http://127.0.0.1:{self.port}/v1"
        self.admin_url = f"http://127.0.0.1:{self.port}"
        mock_cfg = replace(config, burst_enabled=False)
        self.app = create_app(mock_cfg)
        uv_cfg = uvicorn.Config(
            self.app,
            host="127.0.0.1",
            port=self.port,
            log_level="warning",
            access_log=False,
        )
        self._server = uvicorn.Server(uv_cfg)
        self._thread = threading.Thread(target=self._server.run, daemon=True)

    def __enter__(self) -> "_LocalMockServer":
        self._thread.start()
        deadline = time.monotonic() + 10.0
        while not self._server.started and time.monotonic() < deadline:
            time.sleep(0.05)
        if not self._server.started:
            raise RuntimeError("Mock server failed to start")
        return self

    def __exit__(self, *args: Any) -> None:
        self._server.should_exit = True
        self._thread.join(timeout=5.0)


def _prompt_for_tokens(n_tokens: int) -> str:
    """Return a prompt string whose chars // 4 equals n_tokens."""
    return "a" * (n_tokens * 4)


async def _run_task(
    client: AsyncOpenAI,
    config: Config,
    policy_name: str,
    policy: Any,
    metrics: MetricsCollector,
    start_wall: float,
    end_wall: float,
) -> None:
    def now() -> float:
        return time.monotonic() - start_wall

    start_s = now()
    if start_s >= config.total_duration_s:
        return
    deadline_s = start_s + config.task_deadline_s
    metrics.on_task_arrived(start_s)

    if policy is not None and not policy.admit(start_s):
        metrics.on_task_shed(start_s)
        return

    ctx: dict[str, Any] = {
        "retries_in_task": 0,
        "task_tokens": 0,
        "task_accepted": 0,
        "attempt_in_step": 0,
        "current_tokens": 0,
    }
    token = _TASK_CTX.set(ctx)
    try:
        for step in range(1, config.calls_per_task + 1):
            attempt = 0
            while True:
                t_now = now()
                if t_now >= deadline_s or time.monotonic() >= end_wall:
                    metrics.on_task_failed(
                        min(t_now, config.total_duration_s - 1e-6),
                        ctx["task_tokens"],
                        ctx["task_accepted"],
                    )
                    return

                n_tokens = (
                    config.base_context_tokens
                    + config.context_tokens_per_step * (step - 1)
                )
                if config.context_inflation:
                    n_tokens += config.error_context_tokens * ctx["retries_in_task"]

                ctx["attempt_in_step"] = attempt
                ctx["current_tokens"] = n_tokens
                remaining = max(0.05, min(deadline_s - t_now, end_wall - time.monotonic()))

                if policy_name == "sdk_default":
                    try:
                        await client.chat.completions.create(
                            model="gpt-4o-mini",
                            messages=[{"role": "user", "content": _prompt_for_tokens(n_tokens)}],
                            timeout=remaining,
                        )
                        break
                    except RateLimitError:
                        metrics.on_task_failed(
                            min(now(), config.total_duration_s - 1e-6),
                            ctx["task_tokens"],
                            ctx["task_accepted"],
                        )
                        return
                    except Exception:
                        metrics.on_task_failed(
                            min(now(), config.total_duration_s - 1e-6),
                            ctx["task_tokens"],
                            ctx["task_accepted"],
                        )
                        return
                else:
                    try:
                        await client.chat.completions.create(
                            model="gpt-4o-mini",
                            messages=[{"role": "user", "content": _prompt_for_tokens(n_tokens)}],
                            timeout=remaining,
                        )
                        policy.on_result(True, now())
                        break
                    except RateLimitError as exc:
                        t_after = now()
                        policy.on_result(False, t_after)
                        retry_after = None
                        if exc.response is not None:
                            ra_hdr = exc.response.headers.get("Retry-After")
                            if ra_hdr is not None:
                                try:
                                    retry_after = float(ra_hdr)
                                except ValueError:
                                    retry_after = None
                        attempt += 1
                        delay = policy.next_delay(attempt, t_after, retry_after)
                        if delay is None or t_after + delay >= deadline_s:
                            metrics.on_task_failed(
                                min(t_after, config.total_duration_s - 1e-6),
                                ctx["task_tokens"],
                                ctx["task_accepted"],
                            )
                            return
                        ctx["retries_in_task"] += 1
                        await asyncio.sleep(delay)
                    except Exception:
                        metrics.on_task_failed(
                            min(now(), config.total_duration_s - 1e-6),
                            ctx["task_tokens"],
                            ctx["task_accepted"],
                        )
                        return

        finish_s = now()
        if finish_s > deadline_s:
            metrics.on_task_failed(
                min(finish_s, config.total_duration_s - 1e-6),
                ctx["task_tokens"],
                ctx["task_accepted"],
            )
            return
        metrics.on_task_completed(
            min(finish_s, config.total_duration_s - 1e-6), finish_s - start_s
        )
    finally:
        _TASK_CTX.reset(token)


async def run_real_http(
    config: Config,
    base_url: str | None = None,
    admin_url: str | None = None,
) -> dict[str, Any]:
    """Execute one real-HTTP run and return the standard Tipping Point result dict."""
    if base_url is None:
        with _LocalMockServer(config) as srv:
            return await _run_against_server(config, srv.base_url, srv.admin_url)
    return await _run_against_server(config, base_url, admin_url)


async def _run_against_server(
    config: Config,
    base_url: str,
    admin_url: str | None,
) -> dict[str, Any]:
    streams = make_rng_streams(config)
    arrival_rng = streams["arrivals"]
    policy = (
        None
        if config.policy == "sdk_default"
        else make_policy(config.policy, streams.get(config.policy, streams["arrivals"]), config.max_retries)
    )
    metrics = MetricsCollector(config)
    start_wall = time.monotonic()
    end_wall = start_wall + config.total_duration_s

    def now() -> float:
        return time.monotonic() - start_wall

    async def on_request(request: httpx2.Request) -> None:
        if "/v1/chat/completions" not in str(request.url):
            return
        ctx = _TASK_CTX.get()
        if ctx is None:
            return
        is_retry = ctx["attempt_in_step"] > 0
        ctx["attempt_in_step"] += 1
        metrics.on_request_sent(now(), is_retry=is_retry)

    async def on_response(response: httpx2.Response) -> None:
        if "/v1/chat/completions" not in str(response.request.url):
            return
        ctx = _TASK_CTX.get()
        if ctx is None:
            return
        accepted = response.status_code == 200
        n_tokens = ctx["current_tokens"]
        t_now = now()
        metrics.on_request_finished(t_now, accepted=accepted, tokens_used=n_tokens)
        if accepted:
            ctx["task_tokens"] += n_tokens
            ctx["task_accepted"] += 1
        elif config.policy == "sdk_default":
            ctx["retries_in_task"] += 1

    http_client = openai.DefaultAsyncHttpxClient(
        limits=httpx2.Limits(max_connections=500, max_keepalive_connections=200),
        event_hooks={"request": [on_request], "response": [on_response]},
    )
    max_retries = config.max_retries if config.policy == "sdk_default" else 0
    client = AsyncOpenAI(
        api_key="mock-key",
        base_url=base_url,
        max_retries=max_retries,
        http_client=http_client,
    )

    burst_task: asyncio.Task[None] | None = None
    if config.burst_enabled and admin_url is not None:
        async def _trigger_burst() -> None:
            delay = max(0.0, config.burst_start_s - now())
            await asyncio.sleep(delay)
            async with httpx2.AsyncClient() as adm:
                await adm.post(
                    f"{admin_url}/admin/burst",
                    json={
                        "fraction": config.burst_capacity_fraction,
                        "duration": config.burst_duration_s,
                    },
                )

        burst_task = asyncio.create_task(_trigger_burst())

    tasks: list[asyncio.Task[None]] = []
    try:
        next_arrival = start_wall
        while True:
            ia = float(arrival_rng.exponential(1.0 / config.task_arrival_rate))
            next_arrival += ia
            if next_arrival >= end_wall:
                break
            sleep_for = next_arrival - time.monotonic()
            if sleep_for > 0:
                await asyncio.sleep(sleep_for)
            if time.monotonic() >= end_wall:
                break
            tasks.append(
                asyncio.create_task(
                    _run_task(
                        client,
                        config,
                        config.policy,
                        policy,
                        metrics,
                        start_wall,
                        end_wall,
                    )
                )
            )

        remaining = end_wall - time.monotonic()
        if remaining > 0:
            await asyncio.sleep(remaining)

        for t in tasks:
            if not t.done():
                t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if burst_task is not None:
            await asyncio.gather(burst_task, return_exceptions=True)

        cooldown_time_s = 0.0
        if admin_url is not None:
            async with httpx2.AsyncClient() as adm:
                st = (await adm.get(f"{admin_url}/admin/stats")).json()
                cooldown_time_s = float(st.get("cooldown_time_s", 0.0))

        return metrics.build_result(cooldown_time_s=cooldown_time_s)
    finally:
        await client.close()


def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Run real-HTTP load generator against mock provider.")
    p.add_argument("--policy", required=True)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--failed-costs-quota", action="store_true")
    p.add_argument("--context-inflation", action="store_true")
    p.add_argument("--key-cooldown", action="store_true")
    p.add_argument("--burst", nargs=2, type=float, metavar=("FRACTION", "DURATION"), default=[0.2, 10.0])
    p.add_argument("--no-burst", action="store_true")
    p.add_argument("--rpm-limit", type=int, default=6000)
    p.add_argument("--tpm-limit", type=int, default=7_000_000)
    p.add_argument("--warmup", type=float, default=60.0)
    p.add_argument("--baseline", type=float, default=60.0)
    p.add_argument("--post-burst", type=float, default=300.0)
    p.add_argument("--out", required=True)
    return p.parse_args()


def main() -> None:
    args = _parse_args()
    burst_frac, burst_dur = args.burst
    total_duration = args.warmup + args.baseline + burst_dur + args.post_burst
    cfg = Config(
        policy=args.policy,
        seed=args.seed,
        failed_costs_quota=args.failed_costs_quota,
        context_inflation=args.context_inflation,
        key_cooldown=args.key_cooldown,
        burst_enabled=not args.no_burst,
        burst_capacity_fraction=burst_frac,
        burst_duration_s=burst_dur,
        rpm_limit=args.rpm_limit,
        tpm_limit=args.tpm_limit,
        warmup_s=args.warmup,
        baseline_window_s=args.baseline,
        total_duration_s=total_duration,
    )
    res = asyncio.run(run_real_http(cfg))
    out_path = Path(args.out)
    save_result(res, out_path)
    print(json.dumps(res["summary"], indent=2))


if __name__ == "__main__":
    main()
