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
| E2 | Where is the tipping point (burst size × duration)? | 2 | Planned |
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
  - `E1_recover` (toggles off): `baseline_goodput=15.52`, `recovered=true`, `recovery_time_s=12.0`, `metastable=false`, `retry_amplification=1.03`, `rate_429=0.0336`, `wasted_token_share=0.0039`, `p95_task_latency_s=5.25`, `tasks_completed=9308/9703`
  - `E1_stuck` (toggles on): `baseline_goodput=15.52`, `recovered=false`, `recovery_time_s=null`, `metastable=true`, `retry_amplification=1.73`, `rate_429=0.5949`, `wasted_token_share=0.7460`, `p95_task_latency_s=5.25`, `tasks_completed=1837/9703`, `cooldown_time_s=399.34`
- Plot: `results/E1_recover.png`, `results/E1_stuck.png`
- Conclusion: Pending audit.
