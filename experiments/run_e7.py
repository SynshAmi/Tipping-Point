"""Run E7/E7b: real-HTTP OpenAI SDK clients through gateway v0 against mock provider."""

import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from typing import Any

import httpx2
import numpy as np

from realhttp.run import _free_port, _run_against_server
from tippingpoint.config import Config
from tippingpoint.metrics import save_result

SEEDS = [1, 2, 3]


def _wait_ready(url: str, timeout_s: float = 15.0) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            r = httpx2.get(url, timeout=1.0)
            if r.status_code == 200:
                return
        except Exception:
            pass
        time.sleep(0.1)
    raise RuntimeError(f"Server at {url} did not become ready in {timeout_s}s")


class _SubprocessMockServer:
    """Run realhttp.mock in a dedicated uvicorn process (no GIL contention)."""

    def __init__(self, config: Config) -> None:
        self.port = _free_port()
        self.base_url = f"http://127.0.0.1:{self.port}/v1"
        self.admin_url = f"http://127.0.0.1:{self.port}"
        self._config = config
        self._proc: subprocess.Popen[bytes] | None = None

    def __enter__(self) -> "_SubprocessMockServer":
        self._proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "realhttp.mock:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(self.port),
                "--workers",
                "1",
                "--timeout-keep-alive",
                "60",
                "--no-access-log",
                "--log-level",
                "warning",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        _wait_ready(f"{self.admin_url}/admin/stats")
        httpx2.post(
            f"{self.admin_url}/admin/config",
            json={
                "failed_costs_quota": self._config.failed_costs_quota,
                "failed_costs_tokens": self._config.failed_costs_tokens,
                "context_inflation": self._config.context_inflation,
                "key_cooldown": self._config.key_cooldown,
                "rpm_limit": self._config.rpm_limit,
                "tpm_limit": self._config.tpm_limit,
                "seed": self._config.seed,
                "reset": True,
            },
            timeout=5.0,
        ).raise_for_status()
        return self

    def __exit__(self, *args: Any) -> None:
        if self._proc is not None:
            self._proc.terminate()
            try:
                self._proc.wait(timeout=5.0)
            except subprocess.TimeoutExpired:
                self._proc.kill()


class _SubprocessGatewayServer:
    """Run gateway.app in a dedicated single-worker uvicorn process."""

    def __init__(
        self,
        upstream_admin_url: str,
        policy_name: str = "passthrough",
        retry_after_jitter_s: float = 0.0,
    ) -> None:
        self.port = _free_port()
        self.base_url = f"http://127.0.0.1:{self.port}/v1"
        self.admin_url = f"http://127.0.0.1:{self.port}"
        self._upstream = upstream_admin_url
        self._policy = policy_name
        self._jitter = retry_after_jitter_s
        self._proc: subprocess.Popen[bytes] | None = None

    def __enter__(self) -> "_SubprocessGatewayServer":
        env = os.environ.copy()
        env["GATEWAY_UPSTREAM_URL"] = self._upstream
        self._proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "gateway.app:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(self.port),
                "--workers",
                "1",
                "--timeout-keep-alive",
                "60",
                "--no-access-log",
                "--log-level",
                "warning",
            ],
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        _wait_ready(f"{self.admin_url}/admin/stats")
        httpx2.post(
            f"{self.admin_url}/admin/policy",
            json={"name": self._policy, "retry_after_jitter_s": self._jitter},
            timeout=5.0,
        ).raise_for_status()
        return self

    def __exit__(self, *args: Any) -> None:
        if self._proc is not None:
            self._proc.terminate()
            try:
                self._proc.wait(timeout=5.0)
            except subprocess.TimeoutExpired:
                self._proc.kill()


async def _run_with_gateway(
    cfg: Config,
    policy_name: str,
    retry_after_jitter_s: float = 0.0,
    switch_at_s: float | None = None,
    switch_to: str = "retry_budget",
) -> dict[str, Any]:
    with _SubprocessMockServer(cfg) as mock:
        with _SubprocessGatewayServer(
            mock.admin_url,
            policy_name=policy_name,
            retry_after_jitter_s=retry_after_jitter_s,
        ) as gw:
            switch_task: asyncio.Task[None] | None = None
            if switch_at_s is not None:
                async def _switch() -> None:
                    await asyncio.sleep(switch_at_s)
                    async with httpx2.AsyncClient(timeout=10.0) as adm:
                        await adm.post(
                            f"{gw.admin_url}/admin/policy",
                            json={"name": switch_to},
                        )

                switch_task = asyncio.create_task(_switch())

            res = await _run_against_server(cfg, gw.base_url, mock.admin_url)
            if switch_task is not None:
                await asyncio.gather(switch_task, return_exceptions=True)

            async with httpx2.AsyncClient(timeout=30.0) as adm:
                gw_stats = (await adm.get(f"{gw.admin_url}/admin/stats")).json()
            res["gateway_stats"] = gw_stats
            return res


def _run_direct(cfg: Config) -> dict[str, Any]:
    with _SubprocessMockServer(cfg) as mock:
        return asyncio.run(_run_against_server(cfg, mock.base_url, mock.admin_url))


def main() -> None:
    out_dir = Path("results/real")
    out_dir.mkdir(parents=True, exist_ok=True)

    c1_runs = [json.loads((out_dir / f"c1_sdk_fcq_s{s}.json").read_text()) for s in SEEDS]
    print(
        f"SUMMARY e7b_c1_direct: stuck={sum(r['summary']['metastable'] for r in c1_runs)}/3",
        flush=True,
    )

    burst_configs = [
        ("e7b_c2_passthrough", "passthrough", 0.0, None),
        ("e7b_c3_budget", "retry_budget", 0.0, None),
        ("e7b_c4_budget_jitter2", "retry_budget", 2.0, None),
        ("e7b_c5_rescue", "passthrough", 0.0, 60.0 + 60.0 + 10.0 + 60.0),
    ]

    for label, gw_policy, jitter, switch_at in burst_configs:
        stuck = 0
        recs: list[float] = []
        for seed in SEEDS:
            cfg = Config(
                policy="sdk_default",
                seed=seed,
                failed_costs_quota=True,
                burst_enabled=True,
                burst_capacity_fraction=0.2,
                burst_duration_s=10.0,
                warmup_s=60.0,
                baseline_window_s=60.0,
                total_duration_s=430.0,
            )
            res = asyncio.run(
                _run_with_gateway(
                    cfg,
                    policy_name=gw_policy,
                    retry_after_jitter_s=jitter,
                    switch_at_s=switch_at,
                )
            )
            save_result(res, out_dir / f"{label}_s{seed}.json")
            s = res["summary"]
            stuck += int(s["metastable"])
            if not s["metastable"] and s["recovery_time_s"] is not None:
                recs.append(float(s["recovery_time_s"]))
            print(
                f"{label} seed={seed}: metastable={s['metastable']} "
                f"rec={s['recovery_time_s']} final_ratio={s['final_goodput_ratio']:.4f} "
                f"gw={res.get('gateway_stats')}",
                flush=True,
            )
        med_rec = float(np.median(recs)) if recs else None
        print(f"SUMMARY {label}: stuck={stuck}/3 med_rec={med_rec}", flush=True)

    # Overhead: no burst, 1 (direct), 2 (passthrough), 3 (retry_budget), seeds 1..3.
    direct_gp, direct_p95 = [], []
    pt_gp, pt_p95 = [], []
    gw_gp, gw_p95 = [], []
    for seed in SEEDS:
        cfg = Config(
            policy="sdk_default",
            seed=seed,
            failed_costs_quota=True,
            burst_enabled=False,
            burst_duration_s=10.0,
            warmup_s=60.0,
            baseline_window_s=60.0,
            total_duration_s=430.0,
        )
        r_dir = _run_direct(cfg)
        save_result(r_dir, out_dir / f"e7b_noburst_direct_s{seed}.json")
        gp_dir = sum(r_dir["series"]["tasks_completed"][60:]) / (430.0 - 60.0)
        direct_gp.append(gp_dir)
        direct_p95.append(r_dir["summary"]["p95_task_latency_s"])
        print(f"e7b_noburst_direct s={seed}: gp={gp_dir:.4f} p95={r_dir['summary']['p95_task_latency_s']:.4f}", flush=True)

        r_pt = asyncio.run(_run_with_gateway(cfg, policy_name="passthrough"))
        save_result(r_pt, out_dir / f"e7b_noburst_passthrough_s{seed}.json")
        gp_pt = sum(r_pt["series"]["tasks_completed"][60:]) / (430.0 - 60.0)
        pt_gp.append(gp_pt)
        pt_p95.append(r_pt["summary"]["p95_task_latency_s"])
        print(f"e7b_noburst_passthrough s={seed}: gp={gp_pt:.4f} p95={r_pt['summary']['p95_task_latency_s']:.4f}", flush=True)

        r_gw = asyncio.run(_run_with_gateway(cfg, policy_name="retry_budget"))
        save_result(r_gw, out_dir / f"e7b_noburst_budget_s{seed}.json")
        gp_gw = sum(r_gw["series"]["tasks_completed"][60:]) / (430.0 - 60.0)
        gw_gp.append(gp_gw)
        gw_p95.append(r_gw["summary"]["p95_task_latency_s"])
        print(f"e7b_noburst_budget s={seed}: gp={gp_gw:.4f} p95={r_gw['summary']['p95_task_latency_s']:.4f}", flush=True)

    pt_pct = 100.0 * float(np.mean(pt_gp)) / float(np.mean(direct_gp))
    pt_p95_diff = float(np.mean(pt_p95)) - float(np.mean(direct_p95))
    gw_pct = 100.0 * float(np.mean(gw_gp)) / float(np.mean(direct_gp))
    gw_p95_diff = float(np.mean(gw_p95)) - float(np.mean(direct_p95))
    print(f"OVERHEAD passthrough vs direct: {pt_pct:.2f}% added_p95_s={pt_p95_diff:.4f}", flush=True)
    print(f"OVERHEAD retry_budget vs direct: {gw_pct:.2f}% added_p95_s={gw_p95_diff:.4f}", flush=True)


if __name__ == "__main__":
    main()
