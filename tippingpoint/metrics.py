"""Simulation metrics collection, summary computation, and JSON export."""

from dataclasses import asdict
import json
from pathlib import Path
from typing import Any

import numpy as np

from tippingpoint.config import Config


class MetricsCollector:
    """Collects per-second time series and summary statistics."""

    def __init__(self, config: Config) -> None:
        self.config = config
        self.n_buckets = int(config.total_duration_s)

        self.tasks_arrived = [0] * self.n_buckets
        self.tasks_completed = [0] * self.n_buckets
        self.tasks_failed = [0] * self.n_buckets
        self.tasks_shed = [0] * self.n_buckets

        self.requests_sent = [0] * self.n_buckets
        self.requests_succeeded = [0] * self.n_buckets
        self.requests_rejected = [0] * self.n_buckets

        self.tokens_used = [0] * self.n_buckets
        self.wasted_tokens = [0] * self.n_buckets

        self.unique_calls = 0
        self.failed_task_accepted_requests = 0
        self.completed_latencies: list[float] = []

    def _bucket(self, now: float) -> int:
        idx = int(now)
        if idx < 0:
            return 0
        if idx >= self.n_buckets:
            return self.n_buckets - 1
        return idx

    def on_task_arrived(self, now: float) -> None:
        self.tasks_arrived[self._bucket(now)] += 1

    def on_task_shed(self, now: float) -> None:
        self.tasks_shed[self._bucket(now)] += 1

    def on_task_completed(self, now: float, latency_s: float) -> None:
        self.tasks_completed[self._bucket(now)] += 1
        self.completed_latencies.append(latency_s)

    def on_task_failed(
        self, now: float, wasted_tokens: int, accepted_requests: int = 0
    ) -> None:
        idx = self._bucket(now)
        self.tasks_failed[idx] += 1
        self.wasted_tokens[idx] += wasted_tokens
        self.failed_task_accepted_requests += accepted_requests

    def on_request_sent(self, now: float, is_retry: bool) -> None:
        self.requests_sent[self._bucket(now)] += 1
        if not is_retry:
            self.unique_calls += 1

    def on_request_finished(
        self, now: float, accepted: bool, tokens_used: int
    ) -> None:
        idx = self._bucket(now)
        if accepted:
            self.requests_succeeded[idx] += 1
        else:
            self.requests_rejected[idx] += 1
        self.tokens_used[idx] += tokens_used

    def build_result(self, cooldown_time_s: float = 0.0) -> dict[str, Any]:
        """Compute per-second series and summary metrics."""
        in_flight_tasks: list[int] = []
        in_flight_requests: list[int] = []
        cum_t_arr = cum_t_comp = cum_t_fail = cum_t_shed = 0
        cum_r_sent = cum_r_succ = cum_r_rej = 0

        for i in range(self.n_buckets):
            cum_t_arr += self.tasks_arrived[i]
            cum_t_comp += self.tasks_completed[i]
            cum_t_fail += self.tasks_failed[i]
            cum_t_shed += self.tasks_shed[i]
            in_flight_tasks.append(
                cum_t_arr - cum_t_comp - cum_t_fail - cum_t_shed
            )

            cum_r_sent += self.requests_sent[i]
            cum_r_succ += self.requests_succeeded[i]
            cum_r_rej += self.requests_rejected[i]
            in_flight_requests.append(cum_r_sent - cum_r_succ - cum_r_rej)

        b_start_idx = int(self.config.warmup_s)
        b_end_idx = int(self.config.burst_start_s)
        baseline_goodput = (
            sum(self.tasks_completed[b_start_idx:b_end_idx])
            / self.config.baseline_window_s
        )

        win = max(1, int(self.config.rolling_window_s))
        rolling_goodput: list[float] = []
        for s in range(1, self.n_buckets + 1):
            start = max(0, s - win)
            rolling_goodput.append(
                sum(self.tasks_completed[start:s]) / (s - start)
            )

        burst_end_s = self.config.burst_start_s + self.config.burst_duration_s
        first_check_s = int(burst_end_s) + win
        threshold = self.config.recovered_threshold * baseline_goodput

        recovery_time_s: float | None = None
        for s in range(first_check_s, self.n_buckets + 1):
            if rolling_goodput[s - 1] >= threshold:
                recovery_time_s = float(s) - burst_end_s
                break

        recovered = recovery_time_s is not None
        tail_win = min(120, self.n_buckets)
        final_goodput = (
            sum(self.tasks_completed[-tail_win:]) / tail_win
            if tail_win > 0
            else 0.0
        )
        final_goodput_ratio = (
            final_goodput / baseline_goodput if baseline_goodput > 0 else 0.0
        )
        metastable = (
            recovery_time_s is None
            or recovery_time_s > self.config.metastable_timeout_s
            or final_goodput_ratio < 0.5
        )
        relapsed = recovered and (
            final_goodput_ratio < self.config.recovered_threshold
        )

        total_sent = cum_r_sent
        total_rejected = cum_r_rej
        total_tokens = sum(self.tokens_used)
        total_wasted = sum(self.wasted_tokens)

        retry_amplification = (
            total_sent / self.unique_calls if self.unique_calls > 0 else 1.0
        )
        rate_429 = total_rejected / total_sent if total_sent > 0 else 0.0
        wasted_request_share = (
            (self.failed_task_accepted_requests + total_rejected) / total_sent
            if total_sent > 0
            else 0.0
        )
        wasted_share = total_wasted / total_tokens if total_tokens > 0 else 0.0
        p95_latency = (
            float(np.percentile(self.completed_latencies, 95))
            if self.completed_latencies
            else 0.0
        )

        summary = {
            "baseline_goodput": baseline_goodput,
            "recovered": recovered,
            "recovery_time_s": recovery_time_s,
            "metastable": metastable,
            "final_goodput_ratio": final_goodput_ratio,
            "relapsed": relapsed,
            "retry_amplification": retry_amplification,
            "rate_429": rate_429,
            "wasted_request_share": wasted_request_share,
            "wasted_token_share": wasted_share,
            "p95_task_latency_s": p95_latency,
            "tasks_arrived": cum_t_arr,
            "tasks_completed": cum_t_comp,
            "tasks_failed": cum_t_fail,
            "tasks_shed": cum_t_shed,
            "tasks_in_flight": in_flight_tasks[-1] if in_flight_tasks else 0,
            "requests_sent": total_sent,
            "requests_succeeded": cum_r_succ,
            "requests_rejected": total_rejected,
            "requests_in_flight": in_flight_requests[-1] if in_flight_requests else 0,
            "unique_calls": self.unique_calls,
            "tokens_used": total_tokens,
            "wasted_tokens": total_wasted,
            "cooldown_time_s": cooldown_time_s,
        }

        series = {
            "t_s": list(range(self.n_buckets)),
            "tasks_arrived": self.tasks_arrived,
            "tasks_completed": self.tasks_completed,
            "tasks_failed": self.tasks_failed,
            "tasks_shed": self.tasks_shed,
            "requests_sent": self.requests_sent,
            "requests_succeeded": self.requests_succeeded,
            "requests_rejected": self.requests_rejected,
            "tokens_used": self.tokens_used,
            "wasted_tokens": self.wasted_tokens,
            "in_flight_tasks": in_flight_tasks,
            "in_flight_requests": in_flight_requests,
            "rolling_goodput": rolling_goodput,
        }

        cfg_dict = asdict(self.config)
        cfg_dict["task_arrival_rate"] = self.config.task_arrival_rate
        cfg_dict["burst_start_s"] = self.config.burst_start_s

        return {"config": cfg_dict, "summary": summary, "series": series}


def save_result(result: dict[str, Any], path: str | Path) -> Path:
    """Write simulation result dictionary to a JSON file."""
    out_path = Path(path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    return out_path
