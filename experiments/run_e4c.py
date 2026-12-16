"""Run E4c: does Retry-After jitter let admission_control rescue a stuck run?"""

import csv
import multiprocessing
from pathlib import Path

import numpy as np

from experiments.run_e4b import SEEDS, run_rescue

JITTERS_S = [0.0, 1.0, 2.0, 5.0]
OUT_CSV = Path("results/E4c.csv")


def main() -> None:
    tasks = [("admission_control", s, j) for j in JITTERS_S for s in SEEDS]
    with multiprocessing.Pool() as pool:
        runs = pool.starmap(run_rescue, tasks)
    rows = [
        {"retry_after_jitter_s": jitter, **run}
        for (_, _, jitter), run in zip(tasks, runs)
    ]

    with OUT_CSV.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    print(
        "jitter s | recovered | median time s | median of: ratio at switch, "
        "ratio last 120 s, 429 rate, shed share, seconds over capacity"
    )
    for jitter in JITTERS_S:
        group = [r for r in rows if r["retry_after_jitter_s"] == jitter]
        times = [r["time_to_recover_s"] for r in group if r["recovered"]]
        median_time = float(np.median(times)) if times else None
        medians = [
            f"{np.median([r[key] for r in group]):.2f}"
            for key in (
                "goodput_ratio_at_switch",
                "goodput_ratio_last_120s",
                "rate_429",
                "shed_share",
                "share_of_seconds_over_capacity",
            )
        ]
        print(f"{jitter} | {len(times)}/{len(group)} | {median_time} | {medians}")


if __name__ == "__main__":
    main()
