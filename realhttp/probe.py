"""Probe a real OpenAI-compatible provider (or mock) to infer rate-limiter behavior."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
from dataclasses import dataclass
import os
from pathlib import Path
import time
from typing import Any

import httpx2

from realhttp.run import _LocalMockServer
from tippingpoint.config import Config


def _load_dotenv(path: Path = Path(".env")) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


@dataclass
class ProbeRecord:
    phase: str
    arm: str
    rep: int
    t_s: float
    status: int
    latency_s: float
    retry_after: str
    rl_headers: dict[str, str]


class SafetyStop(RuntimeError):
    """Raised on non-rate-limit auth/billing errors or 5xx streaks."""


class LimiterProber:
    """Sends tiny chat-completion requests and logs status + rate-limit headers."""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        timeout_s: float = 15.0,
    ) -> None:
        self.url = base_url.rstrip("/") + "/chat/completions"
        self.model = model
        self.client = httpx2.Client(
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            timeout=timeout_s,
        )
        self.records: list[ProbeRecord] = []
        self._t0 = time.monotonic()
        self._streak_5xx = 0

    def close(self) -> None:
        self.client.close()

    def send_one(self, phase: str, arm: str = "", rep: int = 0) -> ProbeRecord:
        t_req = time.monotonic() - self._t0
        resp = self.client.post(
            self.url,
            json={
                "model": self.model,
                "messages": [{"role": "user", "content": "hi"}],
                "max_tokens": 1,
            },
        )
        latency = (time.monotonic() - self._t0) - t_req
        status = resp.status_code

        if status in (401, 402, 403, 404):
            raise SafetyStop(f"Stopping on HTTP {status}: {resp.text[:200]}")
        if status == 429 and "limit: 0" in resp.text:
            raise SafetyStop(f"Stopping on 429 limit: 0: {resp.text[:200]}")
        if status >= 500:
            self._streak_5xx += 1
            if self._streak_5xx >= 3:
                raise SafetyStop(f"Stopping on {self._streak_5xx} consecutive 5xx responses")
        else:
            self._streak_5xx = 0

        rl_headers = {
            k.lower(): v
            for k, v in resp.headers.items()
            if k.lower().startswith("x-ratelimit") or k.lower() == "retry-after"
        }
        rec = ProbeRecord(
            phase=phase,
            arm=arm,
            rep=rep,
            t_s=round(t_req, 4),
            status=status,
            latency_s=round(latency, 4),
            retry_after=rl_headers.get("retry-after", ""),
            rl_headers=rl_headers,
        )
        self.records.append(rec)
        return rec


def run_p1_window(
    prober: LimiterProber, rpm_limit: float, duration_s: float
) -> dict[str, Any]:
    """Send at 1.25x RPM limit for duration_s to observe when 429s start/stop."""
    rate_s = (rpm_limit / 60.0) * 1.25
    interval = 1.0 / rate_s
    start = time.monotonic()
    n_sent = 0
    first_429_at: float | None = None
    reqs_before_429 = 0

    while (time.monotonic() - start) < duration_s:
        target = start + n_sent * interval
        now = time.monotonic()
        if target > now:
            time.sleep(target - now)
        rec = prober.send_one("P1")
        n_sent += 1
        if rec.status == 429 and first_429_at is None:
            first_429_at = time.monotonic() - start
            reqs_before_429 = n_sent - 1
        elif rec.status == 200 and first_429_at is None:
            reqs_before_429 = n_sent

    return {
        "n_sent": n_sent,
        "reqs_before_429": reqs_before_429,
        "first_429_at_s": round(first_429_at, 2) if first_429_at is not None else None,
        "n_429": sum(1 for r in prober.records if r.phase == "P1" and r.status == 429),
    }


def _exhaust_limit(prober: LimiterProber, rpm_limit: float, phase: str, arm: str, rep: int) -> None:
    """Send rapidly until a 429 is observed (capped at 2 * rpm_limit)."""
    max_reqs = max(10, int(rpm_limit * 1.5))
    for _ in range(max_reqs):
        rec = prober.send_one(phase, arm=arm, rep=rep)
        if rec.status == 429:
            return


def _poll_until_200(
    prober: LimiterProber,
    poll_interval_s: float,
    max_wait_s: float,
    phase: str,
    arm: str,
    rep: int,
) -> float | None:
    start = time.monotonic()
    while (time.monotonic() - start) < max_wait_s:
        time.sleep(poll_interval_s)
        rec = prober.send_one(phase, arm=arm, rep=rep)
        if rec.status == 200:
            return round(time.monotonic() - start, 2)
    return None


def run_p2_debit(
    prober: LimiterProber,
    rpm_limit: float,
    hammer_s: float = 5.0,
    reps: int = 3,
    gap_s: float = 2.0,
    max_wait_s: float = 70.0,
    poll_interval_s: float | None = None,
) -> dict[str, Any]:
    """Compare idle vs 2x-rate hammer while throttled, repeated `reps` times."""
    rate_s = rpm_limit / 60.0
    if poll_interval_s is None:
        poll_interval_s = max(0.5, 1.0 / rate_s)
    hammer_interval_s = 1.0 / (2.0 * rate_s)

    idle_times: list[float] = []
    hammer_times: list[float] = []
    hammer_200_counts: list[int] = []

    for rep in range(1, reps + 1):
        _exhaust_limit(prober, rpm_limit, "P2", "idle", rep)
        t_idle = _poll_until_200(prober, poll_interval_s, max_wait_s, "P2", "idle", rep)
        if t_idle is not None:
            idle_times.append(t_idle)
        time.sleep(gap_s)

        _exhaust_limit(prober, rpm_limit, "P2", "hammer", rep)
        h_start = time.monotonic()
        h_200 = 0
        h_n = 0
        while (time.monotonic() - h_start) < hammer_s:
            target = h_start + h_n * hammer_interval_s
            now = time.monotonic()
            if target > now:
                time.sleep(target - now)
            rec = prober.send_one("P2", arm="hammer", rep=rep)
            h_n += 1
            if rec.status == 200:
                h_200 += 1
        hammer_200_counts.append(h_200)
        t_ham = _poll_until_200(prober, poll_interval_s, max_wait_s, "P2", "hammer", rep)
        if t_ham is not None:
            hammer_times.append(t_ham)
        time.sleep(gap_s)

    return {
        "idle_times_s": idle_times,
        "hammer_times_s": hammer_times,
        "hammer_200s": hammer_200_counts,
    }


def classify_mode(p1: dict[str, Any], p2: dict[str, Any], rpm_limit: float) -> str:
    """Infer closest E9 mode from P1 and P2 signatures."""
    rate_s = rpm_limit / 60.0
    reqs_before = p1["reqs_before_429"]
    med_ham_200 = sorted(p2["hammer_200s"])[len(p2["hammer_200s"]) // 2] if p2["hammer_200s"] else 0
    med_ham_t = sorted(p2["hammer_times_s"])[len(p2["hammer_times_s"]) // 2] if p2["hammer_times_s"] else 999.0

    if reqs_before >= rate_s * 25.0:
        return "sliding_60s_debit"
    if reqs_before >= rate_s * 4.0:
        return "sliding_10s_debit"
    if med_ham_200 >= 2:
        return "bucket_free"
    if med_ham_t > max(4.0, 3.0 / rate_s):
        return "bucket_debit_floor60"
    return "bucket_debit_floor0"


def save_records(records: list[ProbeRecord], out_csv: Path) -> None:
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    header_keys = sorted({k for r in records for k in r.rl_headers})
    fieldnames = ["phase", "arm", "rep", "t_s", "status", "latency_s", "retry_after", *header_keys]
    with out_csv.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        for r in records:
            row: dict[str, Any] = {
                "phase": r.phase,
                "arm": r.arm,
                "rep": r.rep,
                "t_s": r.t_s,
                "status": r.status,
                "latency_s": r.latency_s,
                "retry_after": r.retry_after,
            }
            for k in header_keys:
                row[k] = r.rl_headers.get(k, "")
            w.writerow(row)


def _validate_one_mode(name: str, kw: dict[str, Any]) -> dict[str, Any]:
    rpm = 60
    cfg = Config(
        rpm_limit=rpm,
        tpm_limit=10_000_000,
        latency_base_s=0.01,
        latency_per_token_s=0.0,
        reject_latency_s=0.01,
        failed_costs_quota=True,
        burst_enabled=False,
        **kw,
    )
    with _LocalMockServer(cfg) as srv:
        prober = LimiterProber(srv.base_url, "mock-key", "mock-model")
        try:
            p1 = run_p1_window(prober, rpm_limit=rpm, duration_s=55.0)
            time.sleep(2.0 if "sliding" not in name else (10.5 if "10s" in name else 60.5))
            p2 = run_p2_debit(
                prober,
                rpm_limit=rpm,
                hammer_s=5.0,
                reps=2,
                gap_s=1.0,
                max_wait_s=70.0,
            )
            inferred = classify_mode(p1, p2, rpm_limit=rpm)
        finally:
            prober.close()
    print(
        f"mock={name:22s} -> inferred={inferred:22s} | p1_reqs={p1['reqs_before_429']} | ham200={p2['hammer_200s']} | ham_t={p2['hammer_times_s']}",
        flush=True,
    )
    return {"true": name, "inferred": inferred, "p1": p1, "p2": p2}


def validate_mock() -> list[dict[str, Any]]:
    """Run P1+P2 against realhttp.mock configured as each of the 5 E9 modes."""
    modes: list[tuple[str, dict[str, Any]]] = [
        ("bucket_debit_floor60", dict(limiter="bucket", reject_cost="debit", debt_floor_s=-60.0)),
        ("bucket_debit_floor0", dict(limiter="bucket", reject_cost="debit", debt_floor_s=0.0)),
        ("bucket_free", dict(limiter="bucket", reject_cost="free", debt_floor_s=-60.0)),
        ("sliding_10s_debit", dict(limiter="sliding", window_s=10.0, reject_cost="debit")),
        ("sliding_60s_debit", dict(limiter="sliding", window_s=60.0, reject_cost="debit")),
    ]
    with ThreadPoolExecutor(max_workers=len(modes)) as ex:
        return list(ex.map(lambda m: _validate_one_mode(m[0], m[1]), modes))


def main() -> None:
    _load_dotenv()
    parser = argparse.ArgumentParser(description="Probe real or mock rate limiter.")
    parser.add_argument("--validate-mock", action="store_true")
    parser.add_argument("--base-url", default="https://api.groq.com/openai/v1")
    parser.add_argument("--model", default="llama-3.1-8b-instant")
    parser.add_argument("--rpm", type=float, default=30.0)
    parser.add_argument("--p1-s", type=float, default=120.0)
    parser.add_argument("--reps", type=int, default=3)
    parser.add_argument("--api-key-env", default="GROQ_API_KEY")
    parser.add_argument("--out", type=Path, default=Path("results/e10_probe.csv"))
    args = parser.parse_args()

    if args.validate_mock:
        validate_mock()
        return

    api_key = os.environ.get(args.api_key_env, "")
    if not api_key:
        raise SystemExit(f"Missing {args.api_key_env} in environment or .env")

    prober = LimiterProber(args.base_url, api_key, args.model)
    try:
        p1 = run_p1_window(prober, rpm_limit=args.rpm, duration_s=args.p1_s)
        print("P1:", p1, flush=True)
        time.sleep(65.0)
        p2 = run_p2_debit(
            prober,
            rpm_limit=args.rpm,
            hammer_s=6.0,
            reps=args.reps,
            gap_s=65.0,
            max_wait_s=65.0,
            poll_interval_s=3.0,
        )
        print("P2:", p2, "total_reqs:", len(prober.records), flush=True)
        inferred = classify_mode(p1, p2, rpm_limit=args.rpm)
        print("Inferred closest E9 mode:", inferred, flush=True)
    finally:
        save_records(prober.records, args.out)
        prober.close()


if __name__ == "__main__":
    main()
