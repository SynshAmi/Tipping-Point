"""CLI to analyze a setup YAML: tipping point sweep, model bracket, and recommendation."""

import argparse
import json
from pathlib import Path
import tempfile
from typing import Any

import yaml

from tippingpoint.fluid import predict_stuck
from tippingpoint.sweep import run_sweep

BURST_FRACTIONS = [0.1, 0.2, 0.3, 0.5, 0.7]
BURST_DURATIONS = [2.0, 5.0, 10.0, 20.0, 30.0]
SEEDS = [1, 2, 3]

OPENAI_RATE_LIMITS_URL = "https://help.openai.com/en/articles/5955598-api-rate-limits"

LIMITATIONS = [
    "Simulation only: runs on a SimPy virtual clock, not live HTTP calls.",
    "Single provider: no multi-provider routing or failover.",
    "Output tokens are not modeled; only input/context tokens count toward TPM.",
    "1 s token buckets are documented as possible by OpenAI, but remain stricter than a 60 s sliding window.",
    "Zero normal-load overhead was measured at 80% utilization and may differ closer to 100% load.",
]


def load_setup(path: str | Path) -> dict[str, Any]:
    """Load and normalize a setup YAML file."""
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    return {
        "rpm_limit": int(raw.get("rpm_limit", 6000)),
        "tpm_limit": int(raw.get("tpm_limit", 7_000_000)),
        "baseline_utilization": float(raw.get("utilization", 0.8)),
        "calls_per_task": int(raw.get("calls_per_task", 5)),
        "base_context_tokens": int(raw.get("base_context_tokens", 500)),
        "context_tokens_per_step": int(raw.get("context_tokens_per_step", 300)),
        "policy": str(raw.get("policy", "sdk_default")),
        "max_retries": int(raw.get("max_retries", 2)),
        "retry_after_s": float(raw.get("retry_after_s", 5.0)),
        "failed_costs_quota": bool(raw.get("failed_costs_quota", True)),
    }


def _summarize_grid(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Summarize shortest stuck burst per capacity drop and total stuck cells."""
    by_frac: dict[float, float | None] = {}
    stuck_cells = 0
    for frac in BURST_FRACTIONS:
        shortest: float | None = None
        for dur in sorted(BURST_DURATIONS):
            cell = [
                r
                for r in rows
                if r["burst_capacity_fraction"] == frac and r["burst_duration_s"] == dur
            ]
            if sum(1 for r in cell if r["metastable"]) >= 2:
                stuck_cells += 1
                if shortest is None:
                    shortest = dur
        by_frac[frac] = shortest

    return {
        "total_cells": len(BURST_FRACTIONS) * len(BURST_DURATIONS),
        "stuck_cells": stuck_cells,
        "stuck_runs": sum(1 for r in rows if r["metastable"]),
        "total_runs": len(rows),
        "shortest_stuck_duration_s": {str(k): v for k, v in by_frac.items()},
    }


def analyze_setup(
    setup: dict[str, Any], workers: int | None = None
) -> dict[str, Any]:
    """Run grid sweeps for the configured policy and retry_budget, returning report data."""
    grid = {
        "burst_capacity_fraction": BURST_FRACTIONS,
        "burst_duration_s": BURST_DURATIONS,
        "seed": SEEDS,
    }
    base_overrides = {**setup, "burst_enabled": True}

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        policy_rows = run_sweep(
            grid,
            tmp_path / "policy",
            overrides=base_overrides,
            workers=workers,
        )
        budget_rows = run_sweep(
            grid,
            tmp_path / "retry_budget",
            overrides={**base_overrides, "policy": "retry_budget"},
            workers=workers,
        )

    u = setup["baseline_utilization"]
    r = setup["max_retries"]
    simple_val = round(u * (1 + r), 4)
    simple_stuck = simple_val > 1.0
    fluid_stuck = predict_stuck(
        utilization=u,
        max_retries=r,
        calls_per_task=setup["calls_per_task"],
        rpm_limit=setup["rpm_limit"],
    )

    policy_summary = _summarize_grid(policy_rows)
    budget_summary = _summarize_grid(budget_rows)

    return {
        "setup": setup,
        "tipping_point": policy_summary,
        "model_bracket": {
            "simple_formula_value": simple_val,
            "simple_formula_stuck": simple_stuck,
            "fluid_model_stuck": fluid_stuck,
        },
        "recommendation": {
            "policy": "retry_budget",
            **budget_summary,
        },
        "validation": {
            "e5": "Same verdict as the simulation in all 12 real-HTTP runs with the official OpenAI SDK; median recovery identical at 1 s resolution.",
            "e7b_e7c": "The gateway prevented 3/3 and rescued 3/3 collapses; normal-load throughput 100% of direct, +0.005 s p95 (E7d).",
            "failed_costs_quota_source": OPENAI_RATE_LIMITS_URL,
            "limitations": LIMITATIONS,
        },
    }


def render_markdown(report: dict[str, Any]) -> str:
    """Render the analysis report as plain, specific Markdown."""
    s = report["setup"]
    tp = report["tipping_point"]
    mb = report["model_bracket"]
    rec = report["recommendation"]
    val = report["validation"]

    lines = [
        "# Tipping Point Analysis",
        "",
        "## Setup",
        f"- Policy: `{s['policy']}` (`max_retries={s['max_retries']}`, `retry_after_s={s['retry_after_s']}`)",
        f"- Capacity: `{s['rpm_limit']}` RPM, `{s['tpm_limit']}` TPM, `{int(round(s['baseline_utilization'] * 100))}%` utilization",
        f"- Tasks: `{s['calls_per_task']}` calls/task, `{s['base_context_tokens']}` + `{s['context_tokens_per_step']}` tokens/step",
        f"- `failed_costs_quota`: `{s['failed_costs_quota']}` ([OpenAI rate-limit guide]({val['failed_costs_quota_source']}))",
        "",
        "## 1. Tipping point",
        (
            f"Grid: capacity fractions {', '.join(str(int(round(f * 100))) + '%' for f in BURST_FRACTIONS)}; "
            f"durations {', '.join(f'{d:g}' for d in BURST_DURATIONS)} s; {len(SEEDS)} seeds per cell."
        ),
        f"`{s['policy']}` stayed stuck (>= 2/3 seeds) in **{tp['stuck_cells']}/{tp['total_cells']}** grid cells ({tp['stuck_runs']}/{tp['total_runs']} runs).",
        "",
        "| Capacity left during burst | Shortest burst that got stuck (>= 2/3 seeds) |",
        "|---|---|",
    ]
    for frac_str, dur in tp["shortest_stuck_duration_s"].items():
        pct = int(round(float(frac_str) * 100))
        dur_text = f"{dur:g} s" if dur is not None else "Recovered (all tested)"
        lines.append(f"| {pct}% | {dur_text} |")

    bracket_interp = (
        "Both models agree the setup will get stuck."
        if mb["simple_formula_stuck"] and mb["fluid_model_stuck"]
        else "Both models agree the setup will recover."
        if not mb["simple_formula_stuck"] and not mb["fluid_model_stuck"]
        else "The two models disagree, so this setup sits near the tipping boundary."
    )
    rec_text = (
        f"`retry_budget` recovered in all {rec['total_cells']} cells (0/{rec['total_runs']} runs stuck)."
        if rec["stuck_cells"] == 0
        else f"`retry_budget` stayed stuck in {rec['stuck_cells']}/{rec['total_cells']} cells ({rec['stuck_runs']}/{rec['total_runs']} runs stuck)."
    )

    lines.extend(
        [
            "",
            "## 2. Model bracket",
            f"- Simple formula (`u * (1 + r) = {mb['simple_formula_value']}`): **{'STUCK' if mb['simple_formula_stuck'] else 'RECOVER'}**",
            f"- Fluid model (`max A(p) >= C`): **{'STUCK' if mb['fluid_model_stuck'] else 'RECOVER'}**",
            bracket_interp,
            "",
            "## 3. Recommendation",
            rec_text,
            "",
            "## 4. Validation note & limitations",
            f"- **E5:** {val['e5']}",
            f"- **E7b/E7c:** {val['e7b_e7c']}",
            "",
            "Limitations:",
            *[f"- {lim}" for lim in val["limitations"]],
            "",
        ]
    )
    return "\n".join(lines)


def main() -> None:
    p = argparse.ArgumentParser(description="Analyze a setup YAML for tipping points.")
    p.add_argument("setup", help="Path to setup YAML file.")
    p.add_argument("--out", default=None, help="Optional output markdown path (also writes .json).")
    args = p.parse_args()

    setup = load_setup(args.setup)
    report = analyze_setup(setup)
    md = render_markdown(report)

    if args.out:
        out_md = Path(args.out)
        out_md.parent.mkdir(parents=True, exist_ok=True)
        out_md.write_text(md, encoding="utf-8")
        out_json = out_md.with_suffix(".json")
        out_json.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(f"Wrote {out_md} and {out_json}")
    else:
        print(md)


if __name__ == "__main__":
    main()
