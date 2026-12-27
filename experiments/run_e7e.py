"""Run E7e and E8b: E7d's gateway runs and E8's auto-protect runs on the current gateway."""

import argparse
import asyncio

from experiments.run_e7 import SEEDS, _run_with_gateway
from experiments.run_e7d import OUT_DIR
from experiments.run_e8 import _run_e8_one
from tippingpoint.config import Config
from tippingpoint.metrics import save_result


def run_e7e(load: str) -> None:
    for seed in SEEDS:
        cfg = Config(
            policy="sdk_default",
            seed=seed,
            failed_costs_quota=True,
            burst_enabled=load == "burst",
            burst_capacity_fraction=0.2,
            burst_duration_s=10.0,
            total_duration_s=430.0,
        )
        res = asyncio.run(_run_with_gateway(cfg, "retry_budget"))
        save_result(res, OUT_DIR / f"e7e_{load}_budget_s{seed}.json")
        print("e7e", load, seed, "stuck", res["summary"]["metastable"], flush=True)


def run_e8b() -> None:
    for seed in SEEDS:
        res = asyncio.run(_run_e8_one(seed, burst_enabled=True, auto_protect=True))
        save_result(res, OUT_DIR / f"e8b_autoprotect_s{seed}.json")
        print("e8b", seed, "stuck", res["summary"]["metastable"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("part", choices=["noburst", "burst", "e8b"])
    part = parser.parse_args().part
    run_e8b() if part == "e8b" else run_e7e(part)
