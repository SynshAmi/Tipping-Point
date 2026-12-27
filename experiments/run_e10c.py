"""Run E10c: send at a steady 2x the RPM limit and count successes per minute.

Decision rule, written before any Gemini run (L = RPM limit). Minute 1 is ignored.
- Free: at least 70% of L succeed in minute 2 and in minute 3.
- Counted: at most 20% of L succeed in minute 2 and in minute 3, and one request
  after RECOVERY_S of silence succeeds (so it was not a daily limit).
- Inconclusive: everything else. Also when fewer than 95% of the planned requests
  got a 200 or a 429, or when minute 2 or 3 has fewer than 5 rejections (the
  limit was not really exceeded).
Two runs must agree, otherwise the overall answer is inconclusive.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import time

from realhttp.probe import LimiterProber, ProbeRecord, _load_dotenv, save_records
from realhttp.run import _LocalMockServer
from tippingpoint.config import Config

RPM = 15
MINUTES = 3
OVERLOAD = 2.0
RECOVERY_S = 90.0
MAX_REQUESTS = 100
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/openai"
GEMINI_MODEL = "gemini-3.5-flash-lite"


def count_per_minute(records: list[ProbeRecord], status: int) -> list[int]:
    """Count one status per minute, by send time."""
    start = min(r.t_s for r in records)
    counts = [0] * MINUTES
    for r in records:
        if r.status == status:
            counts[min(MINUTES - 1, int((r.t_s - start) // 60))] += 1
    return counts


def verdict(records: list[ProbeRecord], recovered: bool) -> str:
    """Apply the decision rule above to one run."""
    ok, rejected = count_per_minute(records, 200), count_per_minute(records, 429)
    if sum(ok) + sum(rejected) < 0.95 * RPM * OVERLOAD * MINUTES or min(rejected[1:]) < 5:
        return "inconclusive"
    if min(ok[1:]) >= 0.7 * RPM:
        return "free"
    if max(ok[1:]) <= 0.2 * RPM and recovered:
        return "counted"
    return "inconclusive"


def run(prober: LimiterProber) -> str:
    """Send on a fixed schedule from several threads, so slow replies don't slow it down."""
    interval_s = 60.0 / (RPM * OVERLOAD)
    n = int(RPM * OVERLOAD * MINUTES)
    start = time.monotonic()
    with ThreadPoolExecutor(max_workers=10) as pool:
        futures = []
        for i in range(n):
            time.sleep(max(0.0, start + i * interval_s - time.monotonic()))
            futures.append(pool.submit(prober.send_one, "steady"))
            for f in futures:
                if f.done():
                    f.result()  # raises SafetyStop, which ends the run
        for f in futures:
            f.result()
    steady = list(prober.records)
    time.sleep(RECOVERY_S)
    recovered = prober.send_one("recovery").status == 200
    print("200s per minute:", count_per_minute(steady, 200), flush=True)
    print("429s per minute:", count_per_minute(steady, 429), flush=True)
    print("200 after silence:", recovered, "| requests:", len(prober.records), flush=True)
    return verdict(steady, recovered)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("target", choices=["mock-free", "mock-debit", "gemini"])
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    if args.target == "gemini":
        _load_dotenv()
        prober = LimiterProber(
            GEMINI_URL, os.environ["GEMINI_API_KEY"], GEMINI_MODEL, max_requests=MAX_REQUESTS
        )
        _run_and_save(args.target, prober, args.out)
        return
    cfg = Config(
        rpm_limit=RPM,
        limiter="sliding",
        window_s=60.0,
        reject_cost=args.target.removeprefix("mock-"),
        failed_costs_quota=True,
        burst_enabled=False,
    )
    with _LocalMockServer(cfg) as srv:
        _run_and_save(args.target, LimiterProber(srv.base_url, "k", "m"), args.out)


def _run_and_save(target: str, prober: LimiterProber, out: Path) -> None:
    try:
        print(target, "verdict:", run(prober), flush=True)
    finally:
        if prober.records:
            save_records(prober.records, out)
        prober.close()


if __name__ == "__main__":
    main()
