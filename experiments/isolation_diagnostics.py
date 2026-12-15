"""Run isolation diagnostics across policies, toggle sets, and cooldown variants."""

from tippingpoint.config import Config
from tippingpoint.engine import run_simulation
from tippingpoint.metrics import save_result

POLICIES = ["no_retry", "naive", "sdk_default", "backoff_jitter"]

TOGGLE_SETS = [
    ("failed_costs_quota", dict(failed_costs_quota=True), [False]),
    ("context_inflation", dict(context_inflation=True), [False]),
    ("key_cooldown", dict(key_cooldown=True), [False, True]),
    (
        "all_on",
        dict(failed_costs_quota=True, context_inflation=True, key_cooldown=True),
        [False, True],
    ),
]


def main() -> None:
    rows: list[tuple[str, ...]] = []
    for policy in POLICIES:
        for label, toggles, reset_variants in TOGGLE_SETS:
            for reset_win in reset_variants:
                cfg = Config(
                    policy=policy,
                    cooldown_resets_window=reset_win,
                    seed=42,
                    **toggles,
                )
                res = run_simulation(cfg)
                reset_tag = str(reset_win).lower()
                out = f"results/diagnostics/{policy}_{label}_reset_{reset_tag}.json"
                save_result(res, out)
                s = res["summary"]
                rows.append(
                    (
                        policy,
                        label,
                        str(reset_win) if toggles.get("key_cooldown") else "-",
                        str(s["recovered"]),
                        str(s["recovery_time_s"]),
                        f"{s['retry_amplification']:.2f}",
                        f"{s['rate_429']:.4f}",
                        f"{s['wasted_token_share']:.4f}",
                        f"{s['cooldown_time_s']:.2f}",
                    )
                )

    header = (
        "policy",
        "toggles",
        "reset_window",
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
