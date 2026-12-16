"""Run isolation diagnostics across policies and toggle sets."""

import multiprocessing
from typing import Any

from tippingpoint.config import Config
from tippingpoint.engine import run_simulation
from tippingpoint.metrics import save_result

POLICIES = ["no_retry", "naive", "sdk_default", "backoff_jitter"]

TOGGLE_SETS: list[tuple[str, dict[str, Any]]] = [
    ("all_off", dict()),
    ("fcq_tokens_true", dict(failed_costs_quota=True, failed_costs_tokens=True)),
    ("fcq_tokens_false", dict(failed_costs_quota=True, failed_costs_tokens=False)),
    ("ctx_inf_100", dict(context_inflation=True, error_context_tokens=100)),
    ("ctx_inf_500", dict(context_inflation=True, error_context_tokens=500)),
    ("ctx_inf_1500", dict(context_inflation=True, error_context_tokens=1500)),
    ("key_cooldown", dict(key_cooldown=True)),
    (
        "all_on",
        dict(failed_costs_quota=True, context_inflation=True, key_cooldown=True),
    ),
]


def _run_one(task: tuple[str, str, dict[str, Any]]) -> tuple[str, ...]:
    policy, label, toggles = task
    cfg = Config(policy=policy, seed=42, **toggles)
    res = run_simulation(cfg)
    save_result(res, f"results/diagnostics/{policy}_{label}.json")
    s = res["summary"]
    return (
        policy,
        label,
        str(s["recovered"]),
        str(s["recovery_time_s"]),
        f"{s['retry_amplification']:.2f}",
        f"{s['rate_429']:.4f}",
        f"{s['wasted_token_share']:.4f}",
        f"{s['cooldown_time_s']:.2f}",
    )


def main() -> None:
    tasks = [
        (policy, label, toggles)
        for policy in POLICIES
        for label, toggles in TOGGLE_SETS
    ]
    with multiprocessing.Pool() as pool:
        rows = pool.map(_run_one, tasks)

    header = (
        "policy",
        "toggles",
        "recovered",
        "recovery_time_s",
        "amplification",
        "429_rate",
        "wasted_share",
        "cooldown_s",
    )
    print(" | ".join(header))
    print(" | ".join(["---"] * len(header)))
    for r in rows:
        print(" | ".join(r))


if __name__ == "__main__":
    main()
