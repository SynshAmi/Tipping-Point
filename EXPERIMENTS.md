# Experiments

Raw data lives in `results/<ID>.json` and `results/<ID>.png`. This file is the human-readable log.

## Entry template
```
### E<n> — <short title>
- Date:
- Question:
- Config + seed:
- Result: (numbers, not adjectives)
- Plot: results/E<n>.png
- Conclusion: (one or two lines; say if it supports or falsifies the hypothesis)
```

## Planned
| ID | Question | Stage | Status |
|---|---|---|---|
| E1 | Can we reproduce one run that recovers and one that stays stuck? | 1 | pending audit |
| E2 | Where is the tipping point (burst size × duration)? | 2 | pending audit |
| E3 | Which sustaining effect keeps the system stuck? | 2 | Planned |
| E4 | Which policies recover, how fast, at what normal-load cost? | 2 | Planned |
| E5 | Do sim predictions match real-HTTP runs within ±20%? | 3 | Planned |
| E6 | (Optional) Does a real local model change the results? | 3 | Planned |
| E7 | Does the gateway rescue stuck runs with ≤ 5% overhead? | 3 | Planned |

## Log

### E1 — Recover vs stuck reproduction
- Date: 2026-12-16
- Status: pending audit
- Question: Can we reproduce one run that recovers and one that stays stuck?
- Config + seed: `sdk_default`, `burst_capacity_fraction=0.2`, `burst_duration_s=30.0`, `seed=42`; toggles all off (`E1_recover`) vs all on (`E1_stuck`)
- Result:
  - `E1_recover` (toggles off): `baseline_goodput=16.18`, `recovered=true`, `recovery_time_s=11.0`, `metastable=false`, `retry_amplification=1.03`, `rate_429=0.0308`, `wasted_token_share=0.0036`, `p95_task_latency_s=5.25`, `tasks_completed=9210/9567`
  - `E1_stuck` (toggles on): `baseline_goodput=16.18`, `recovered=false`, `recovery_time_s=null`, `metastable=true`, `retry_amplification=1.72`, `rate_429=0.5861`, `wasted_token_share=0.7549`, `p95_task_latency_s=5.25`, `tasks_completed=1870/9567`, `cooldown_time_s=390.00`
- Plot: `results/E1_recover.png`, `results/E1_stuck.png`
- Conclusion: Pending audit.

### E2 — Tipping-point heatmap
- Date: 2026-12-16
- Status: pending audit
- Question: Where is the tipping point (burst size × duration)?
- Config + seed: `sdk_default`, `burst_capacity_fraction` in `{0.1..0.8}`, `burst_duration_s` in `{2,5,10,15,20,30,45,60}`, `seed` in `{1,2,3}` (192 runs per toggle config)
- Result (metastable boundary, numbers only):
  - `E2_fcq` (`failed_costs_quota` only): `0/3` metastable at `dur=2s` (all fractions); `>= 2/3` metastable at `dur >= 5s` for `frac <= 0.6`, `dur >= 15s` for `frac=0.7`, `dur=60s` for `frac=0.8`. (`50/64` cells `>= 2/3` metastable.)
  - `E2_cooldown` (`key_cooldown` only): `0/3` metastable at `dur=2s, 5s` (all fractions) and `frac >= 0.6` (all durations); `2/3` metastable in 5 cells (`(0.1,60s)`, `(0.3,15s)`, `(0.3,20s)`, `(0.3,60s)`, `(0.4,30s)`); `0` cells at `3/3` metastable.
  - `E2_all_on` (all toggles on): `0/3` metastable at `dur=2s` (all fractions); `>= 2/3` metastable at `dur >= 5s` for `frac <= 0.6`, `dur >= 15s` for `frac=0.7`, `dur=60s` for `frac=0.8`. (`50/64` cells `>= 2/3` metastable.)
- Plot: `results/E2_fcq.png`, `results/E2_cooldown.png`, `results/E2_all_on.png`
- Conclusion: Pending audit.
