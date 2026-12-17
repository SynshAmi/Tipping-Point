"""Run E8: gateway metastability detector and auto_protect over real HTTP."""

import asyncio
from pathlib import Path
from typing import Any

import httpx2
import numpy as np

from experiments.run_e7 import SEEDS, _SubprocessGatewayServer, _SubprocessMockServer
from realhttp.run import _run_against_server
from tippingpoint.config import Config
from tippingpoint.metrics import save_result


async def _run_e8_one(
    seed: int, *, burst_enabled: bool, auto_protect: bool
) -> dict[str, Any]:
    cfg = Config(
        policy="sdk_default",
        seed=seed,
        failed_costs_quota=True,
        burst_enabled=burst_enabled,
        burst_capacity_fraction=0.2,
        burst_duration_s=10.0,
        warmup_s=60.0,
        baseline_window_s=60.0,
        total_duration_s=430.0,
    )
    with _SubprocessMockServer(cfg) as mock:
        with _SubprocessGatewayServer(
            mock.admin_url, policy_name="passthrough"
        ) as gw:
            if auto_protect:
                httpx2.post(
                    f"{gw.admin_url}/admin/policy",
                    json={"name": "passthrough", "auto_protect": True},
                    timeout=5.0,
                ).raise_for_status()
            res = await _run_against_server(cfg, gw.base_url, mock.admin_url)
            async with httpx2.AsyncClient(timeout=30.0) as adm:
                metrics = (await adm.get(f"{gw.admin_url}/metrics")).json()
                gw_stats = (await adm.get(f"{gw.admin_url}/admin/stats")).json()
            res["detector_metrics"] = metrics
            res["gateway_stats"] = gw_stats
            return res


def main() -> None:
    out_dir = Path("results/real")
    out_dir.mkdir(parents=True, exist_ok=True)
    burst_end_s = 130.0

    # (a) passthrough + burst
    det_times: list[float] = []
    for seed in SEEDS:
        res = asyncio.run(_run_e8_one(seed, burst_enabled=True, auto_protect=False))
        save_result(res, out_dir / f"e8_a_detect_s{seed}.json")
        changes = res["detector_metrics"]["state_changes"]
        meta_t = next((c["t_s"] for c in changes if c["to"] == "metastable"), None)
        since_burst = round(meta_t - burst_end_s, 2) if meta_t is not None else None
        if since_burst is not None:
            det_times.append(since_burst)
        print(
            f"e8_a seed={seed}: metastable={res['summary']['metastable']} "
            f"det_t={meta_t} since_burst={since_burst}s",
            flush=True,
        )

    # (b) passthrough + no burst (false alarms)
    false_alarms = 0
    for seed in SEEDS:
        res = asyncio.run(_run_e8_one(seed, burst_enabled=False, auto_protect=False))
        save_result(res, out_dir / f"e8_b_noburst_s{seed}.json")
        changes = res["detector_metrics"]["state_changes"]
        alarm = any(c["to"] == "metastable" for c in changes)
        false_alarms += int(alarm)
        print(
            f"e8_b seed={seed}: state={res['detector_metrics']['state']} "
            f"changes={changes}",
            flush=True,
        )

    # (c) passthrough + auto_protect + burst
    stuck = 0
    recs: list[float] = []
    for seed in SEEDS:
        res = asyncio.run(_run_e8_one(seed, burst_enabled=True, auto_protect=True))
        save_result(res, out_dir / f"e8_c_autoprotect_s{seed}.json")
        s = res["summary"]
        stuck += int(s["metastable"])
        if not s["metastable"] and s["recovery_time_s"] is not None:
            recs.append(float(s["recovery_time_s"]))
        print(
            f"e8_c seed={seed}: metastable={s['metastable']} rec={s['recovery_time_s']} "
            f"final={s['final_goodput_ratio']:.4f} "
            f"auto_events={res['detector_metrics']['auto_protect_events']}",
            flush=True,
        )

    print(
        f"SUMMARY E8: a_med_detect={np.median(det_times) if det_times else None}s, "
        f"b_false_alarms={false_alarms}/3, c_stuck={stuck}/3, "
        f"c_med_rec={np.median(recs) if recs else None}s",
        flush=True,
    )


if __name__ == "__main__":
    main()
