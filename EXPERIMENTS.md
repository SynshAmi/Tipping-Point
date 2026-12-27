# Experiments

Raw data lives in `results/`: CSV files for most experiments (named after the experiment ID), JSON for E1, `results/real/` for the HTTP runs, and PNG for plots. This file is the human-readable log.

Some numbers are only in this file, with no committed data behind them: E9 seeds `11..20` and its `10 s` jitter check, E13's per-second sanity numbers, the probe's `5/5` mock validation, E5's simulation side, and the E7c simulation comparison.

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
| E1 | Can we reproduce one run that recovers and one that stays stuck? | 1 | audited |
| E2 | Where is the tipping point (burst size × duration)? | 2 | audited |
| E3 | Which sustaining effect keeps the system stuck? | 2 | audited |
| E4 | Which policies recover, how fast, at what normal-load cost? | 2 | audited |
| E4b | Which policies rescue a run that is already stuck? | 2 | logged |
| E4c | Does Retry-After jitter change whether `admission_control` rescues a stuck run? | 2 | logged |
| E4f | Which policies prevent collapse under `failed_costs_quota` only? | 2 | logged |
| E5 | Do sim predictions match real-HTTP runs within ±20%? | 3 | logged |
| E6 | (Optional) Does a real local model change the results? | 3 | Planned |
| E7 | Does the gateway rescue stuck runs with ≤ 5% overhead? | 3 | logged (FAIL) |
| E7b | Does gateway v0 with subprocess isolation and fail-fast shed pass E7? | 3 | logged |
| E7c | Does gateway v0 rescue stuck runs (Config 5) after fixing `httpx` stall? | 3 | logged |
| E7d | Do the E7b prevention and overhead results hold with the current `httpx2` gateway client? | 3 | logged |
| E7e | Do the E7d gateway results hold on the current gateway code (v2.0.2)? | 3 | logged |
| E8 | Does the gateway detector catch metastability with 0 false alarms and trigger `auto_protect`? | 3 | logged |
| E8b | Does the E8 automatic recovery hold on the current gateway code (v2.0.2)? | 3 | logged |
| E9 | How sensitive is the tipping-point and rescue result to rate-limiter accounting assumptions? | A | logged |
| E10 | How does a real free-tier provider's rate limiter behave (window, 429 cost, headers)? | B | logged |
| E10b | Do rejections count on the Gemini free tier (more pairs)? | B | logged (inconclusive) |
| E10c | Do rejections count on Gemini at a steady 2x the limit? | B | logged (free) |
| E11 | How do 5 real client setups compare on the `tippingpoint chaos` proxy? | D/E | logged |
| E12 | What is the detector's false-alarm rate over >= 6 h of normal and spiky traffic? | E | logged |
| E13 | Does Retry-After (fixed 5 s, random 1–10 s, or missing) change whether E2 tips? | E | logged |

## Log

### E1 — Recover vs stuck reproduction
- Date: 2026-12-16
- Status: audited
- Question: Can we reproduce one run that recovers and one that stays stuck?
- Config + seed: `sdk_default`, `burst_capacity_fraction=0.2`, `burst_duration_s=30.0`, `seed=42`; toggles all off (`E1_recover`) vs all on (`E1_stuck`)
- Result:
  - `E1_recover` (toggles off): `baseline_goodput=16.18`, `recovered=true`, `recovery_time_s=11.0`, `metastable=false`, `retry_amplification=1.03`, `rate_429=0.0308`, `wasted_token_share=0.0036`, `p95_task_latency_s=5.25`, `tasks_completed=9210/9567`
  - `E1_stuck` (toggles on): `baseline_goodput=16.18`, `recovered=false`, `recovery_time_s=null`, `metastable=true`, `retry_amplification=1.72`, `rate_429=0.5861`, `wasted_token_share=0.7549`, `p95_task_latency_s=5.25`, `tasks_completed=1870/9567`, `cooldown_time_s=390.00`
- Plot: `results/E1_recover.png`, `results/E1_stuck.png`
- Conclusion: Reproduced: same burst, toggles off -> recovers in 11 s; all on -> metastable. Supports hypothesis.

### E2 — Tipping-point heatmap
- Date: 2026-12-16
- Status: audited
- Question: Where is the tipping point (burst size × duration)?
- Config + seed: `sdk_default`, `burst_capacity_fraction` in `{0.1..0.8}`, `burst_duration_s` in `{2,5,10,15,20,30,45,60}`, `seed` in `{1,2,3}` (192 runs per toggle config)
- Result (metastable boundary, numbers only):
  - `E2_fcq` (`failed_costs_quota` only): `0/3` metastable at `dur=2s` for `frac >= 0.4`, `0.33` at `(0.3,2s)`, `0.67` at `(0.2,2s)`, `1.00` at `(0.1,2s)`; `>= 2/3` metastable at `dur >= 5s` for `frac <= 0.6`, `dur >= 15s` for `frac=0.7`, `dur=60s` for `frac=0.8`. (`50/64` cells `>= 2/3` metastable.)
  - `E2_cooldown` (`key_cooldown` only, 10 seeds `1..10`): `0/10` metastable at `dur=2s, 5s` (all fractions) and `frac >= 0.6` (all durations); `>= 0.50` metastable in 7 cells (`(0.1,60s)=0.50`, `(0.2,30s)=0.50`, `(0.3,15s)=0.50`, `(0.3,20s)=0.60`, `(0.3,30s)=0.50`, `(0.3,60s)=0.70`, `(0.5,60s)=0.60`); max `0.70`.
  - `E2_all_on` (all toggles on): `0/3` metastable at `dur=2s` for `frac >= 0.4`, `0.33` at `(0.3,2s)`, `0.67` at `(0.2,2s)`, `1.00` at `(0.1,2s)`; `>= 2/3` metastable at `dur >= 5s` for `frac <= 0.6`, `dur >= 15s` for `frac=0.7`, `dur=60s` for `frac=0.8`. (`50/64` cells `>= 2/3` metastable.)
- Plot: `results/E2_fcq.png`, `results/E2_cooldown.png`, `results/E2_all_on.png`
- Conclusion: With failed_costs_quota, bursts as short as 2 s at 10% capacity tip sdk_default at 80% load; >=2/3 of seeds stuck in 50/64 cells. Cooldown alone gives probabilistic collapse (max 70%).

### E3 — Sustaining-effect isolation across seeds
- Date: 2026-12-16
- Status: audited
- Question: Which sustaining effect keeps the system stuck?
- Config + seed: `{no_retry, naive, sdk_default, backoff_jitter}` × 8 toggle sets, default burst (`0.2` for `30s`), `seed` in `{1,2,3,4,5}` (160 runs); raw summary in `results/E3.csv`
- Result (fraction metastable across 5 seeds, numbers only):
  - `all_off`: `0.00` metastable for all 4 policies (`no_retry` `14.0s`, `naive` `10.0s`, `sdk_default` `12.0s`, `backoff_jitter` `13.0s`).
  - `no_retry`: `0.00` metastable across all 8 toggle sets (median recovery `14.0s`–`27.0s`).
  - `context_inflation` (`100`/`500`/`1500`): `0.00` metastable for all 4 policies (`naive` `13.0s`–`14.0s`, `sdk_default` `12.0s`–`22.0s`, `backoff_jitter` `14.0s`–`44.0s`).
  - `failed_costs_quota` (`tokens=True` and `tokens=False`): `1.00` metastable for `naive`, `sdk_default`, `backoff_jitter` (median `wasted_request_share` `0.9988`, `0.7723`, `0.8280`).
  - `key_cooldown` alone: `1.00` metastable for `naive` and `backoff_jitter`, `0.60` for `sdk_default`, `0.00` for `no_retry`.
  - `all_on`: `1.00` metastable for `naive`, `sdk_default`, `backoff_jitter` (median `wasted_request_share` `0.9988`, `0.7849`, `0.8280`).
- Plot: `results/E3.csv`
- Conclusion: Retries alone never sustain failure (fast 429s). failed_costs_quota is the dominant sustaining effect; cooldown sustains for aggressive policies; context inflation slows recovery (up to ~3x) but never sustains.

### E2b — Predicted tipping condition (`utilization * (1 + max_retries) > 1`)
- Date: 2026-12-16
- Status: audited
- Question: Does `baseline_utilization * (1 + max_retries) > 1` predict the metastable boundary under `failed_costs_quota`?
- Prediction (written before running): With `failed_costs_quota` only and default burst (`0.2`, `30 s`), the system is metastable when `baseline_utilization * (1 + max_retries) > 1`, and recovers when `< 1`.
- Config + seed: `sdk_default`, `failed_costs_quota=True`, `baseline_utilization` in `{0.2..0.9}`, `max_retries` in `{0..4}`, `seed` in `{1..5}` (200 runs)
- Result:
  - `0.00` metastable for all `u <= 0.4`, `r=0` (all `u`), `(0.5, 1)`, `(0.5, 2)`, `(0.6, 1)`.
  - `0.20` metastable at `(0.7, 1)`.
  - `1.00` metastable for `(0.5, 3..4)`, `(0.6, 2..4)`, `(0.7, 2..4)`, `(0.8, 1..4)`, `(0.9, 1..4)`.
  - Prediction match: `30/38` non-boundary cells (`u*(1+r) != 1`) match (`u*(1+r) > 1` -> `>= 0.5` metastable); both `u*(1+r) == 1` boundary cells (`(0.2, 4)` and `(0.5, 1)`) had `0.00` metastable (`32/40` if `<= 1` predicts recover).
- Plot: `results/E2b.png`
- Miss table (all `13/40` cells where either model misses; `u*(1+r)-1` = distance from simple boundary):

| Cell (`u`, `r`) | Actual stuck | Simple (`u*(1+r)>1`) | `u*(1+r)-1` | Fluid | Miss side |
|---|---|---|---|---|---|
| `(0.3, 3)` | `0/5` | True | `+0.20` | False | Simple: predicted stuck, recovered |
| `(0.3, 4)` | `0/5` | True | `+0.50` | False | Simple: predicted stuck, recovered |
| `(0.4, 2)` | `0/5` | True | `+0.20` | False | Simple: predicted stuck, recovered |
| `(0.4, 3)` | `0/5` | True | `+0.60` | False | Simple: predicted stuck, recovered |
| `(0.4, 4)` | `0/5` | True | `+1.00` | False | Simple: predicted stuck, recovered |
| `(0.5, 2)` | `0/5` | True | `+0.50` | False | Simple: predicted stuck, recovered |
| `(0.6, 1)` | `0/5` | True | `+0.20` | False | Simple: predicted stuck, recovered |
| `(0.7, 1)` | `1/5` | True | `+0.40` | False | Simple: predicted stuck, recovered |
| `(0.5, 3)` | `5/5` | True | `+1.00` | False | Fluid: predicted safe, tipped |
| `(0.6, 2)` | `5/5` | True | `+0.80` | False | Fluid: predicted safe, tipped |
| `(0.7, 2)` | `5/5` | True | `+1.10` | False | Fluid: predicted safe, tipped |
| `(0.8, 1)` | `5/5` | True | `+0.60` | False | Fluid: predicted safe, tipped |
| `(0.9, 1)` | `5/5` | True | `+0.80` | False | Fluid: predicted safe, tipped |

- Conclusion: The tipping boundary is bracketed: u*(1+r)>1 is conservative (0 false negatives), the fluid model is optimistic (0 false positives); the true boundary lies between.

### E2c — Fluid model prediction vs `E2b`
- Date: 2026-12-16
- Status: audited
- Question: Does the fluid model (`max_p A(p) >= C`) match the `E2b` metastable boundary better than `u * (1 + r) > 1`?
- Prediction (written before comparing, `1` = stuck, `0` = recover):
  - `u=0.2..0.4`: `0` for all `r=0..4`
  - `u=0.5`: `0` for `r=0..3`, `1` for `r=4`
  - `u=0.6`: `0` for `r=0..2`, `1` for `r=3..4`
  - `u=0.7`: `0` for `r=0..2`, `1` for `r=3..4`
  - `u=0.8`: `0` for `r=0..1`, `1` for `r=2..4`
  - `u=0.9`: `0` for `r=0..1`, `1` for `r=2..4`
- Config + seed: `fluid.py` (`calls_per_task=5`, `rpm_limit=6000`) compared against `results/E2b.csv`
- Result:
  - Simple formula (`u*(1+r) > 1`): `32/40` matches (`FP=8` predicted stuck but recovered, `FN=0`).
  - Fluid model (`max_p A(p) >= C`): `35/40` matches (`FP=0`, `FN=5` predicted recover at `(0.5,3)`, `(0.6,2)`, `(0.7,2)`, `(0.8,1)`, `(0.9,1)` but stuck in sim).
- Plot: `results/E2b.png`
- Miss table (all `13/40` cells where either model misses; `u*(1+r)-1` = distance from simple boundary):

| Cell (`u`, `r`) | Actual stuck | Simple (`u*(1+r)>1`) | `u*(1+r)-1` | Fluid | Miss side |
|---|---|---|---|---|---|
| `(0.3, 3)` | `0/5` | True | `+0.20` | False | Simple: predicted stuck, recovered |
| `(0.3, 4)` | `0/5` | True | `+0.50` | False | Simple: predicted stuck, recovered |
| `(0.4, 2)` | `0/5` | True | `+0.20` | False | Simple: predicted stuck, recovered |
| `(0.4, 3)` | `0/5` | True | `+0.60` | False | Simple: predicted stuck, recovered |
| `(0.4, 4)` | `0/5` | True | `+1.00` | False | Simple: predicted stuck, recovered |
| `(0.5, 2)` | `0/5` | True | `+0.50` | False | Simple: predicted stuck, recovered |
| `(0.6, 1)` | `0/5` | True | `+0.20` | False | Simple: predicted stuck, recovered |
| `(0.7, 1)` | `1/5` | True | `+0.40` | False | Simple: predicted stuck, recovered |
| `(0.5, 3)` | `5/5` | True | `+1.00` | False | Fluid: predicted safe, tipped |
| `(0.6, 2)` | `5/5` | True | `+0.80` | False | Fluid: predicted safe, tipped |
| `(0.7, 2)` | `5/5` | True | `+1.10` | False | Fluid: predicted safe, tipped |
| `(0.8, 1)` | `5/5` | True | `+0.60` | False | Fluid: predicted safe, tipped |
| `(0.9, 1)` | `5/5` | True | `+0.80` | False | Fluid: predicted safe, tipped |

- Conclusion: The tipping boundary is bracketed: u*(1+r)>1 is conservative (0 false negatives), the fluid model is optimistic (0 false positives); the true boundary lies between.

### E2d — Bucket capacity and Retry-After jitter sensitivity
- Date: 2026-12-16
- Status: audited
- Question: Does increasing `bucket_capacity_s` (`10s`) or `retry_after_jitter_s` (`2s`) move the `E2b` boundary toward the fluid prediction?
- Config + seed: `E2b` grid (`sdk_default`, `failed_costs_quota=True`, seeds `1..5`) with `bucket_capacity_s=10.0` (`results/E2b_bucket10.csv`) and `retry_after_jitter_s=2.0` (`results/E2b_jitter2.csv`)
- Result:
  - Baseline `E2b`: `16/40` cells `>= 0.5` metastable; fluid match `35/40` (`FP=0`, `FN=5`).
  - `bucket_capacity_s=10`: `10/40` cells `>= 0.5` metastable; fluid match `35/40` (`FP=3`, `FN=2`).
  - `retry_after_jitter_s=2`: `13/40` cells `>= 0.5` metastable; fluid match `36/40` (`FP=1`, `FN=3`).
- Plot: `results/E2b_bucket10.csv`, `results/E2b_jitter2.csv`
- Conclusion: Larger buckets and Retry-After jitter move the boundary toward the fluid model, so the gap comes from short-term burstiness (small buckets, synchronized retry waves).

### E4 — Policy comparison (burst recovery and normal-load overhead)
- Date: 2026-12-16
- Status: audited
- Question: Which policies recover, how fast, at what normal-load cost?
- Config + seed: `{sdk_default, backoff_jitter, retry_budget, circuit_breaker, admission_control}`, all toggles on, default burst (`0.2`, `30s`) vs no burst (`sdk_default` and `no_retry` baselines), `seed` in `{1..10}` (110 runs)
- Result (numbers only, `results/E4.csv`):
  - `sdk_default`: `fraction_metastable=1.00`, `median_recovery_time_s=null`, `median_final_goodput_ratio=0.0000`, `median_tasks_shed=0`, `vs_sdk_pct=100.00%`, `vs_no_retry_pct=100.00%`, `norm_shed_pct=0.00%`, `norm_fail_pct=0.00%`
  - `backoff_jitter`: `fraction_metastable=1.00`, `median_recovery_time_s=null`, `median_final_goodput_ratio=0.0000`, `median_tasks_shed=0`, `vs_sdk_pct=100.00%`, `vs_no_retry_pct=100.00%`, `norm_shed_pct=0.00%`, `norm_fail_pct=0.00%`
  - `retry_budget`: `fraction_metastable=0.00`, `median_recovery_time_s=23.0`, `median_final_goodput_ratio=0.9974`, `median_tasks_shed=0`, `vs_sdk_pct=100.00%`, `vs_no_retry_pct=100.00%`, `norm_shed_pct=0.00%`, `norm_fail_pct=0.00%`
  - `circuit_breaker`: `fraction_metastable=0.00`, `median_recovery_time_s=14.5`, `median_final_goodput_ratio=0.9974`, `median_tasks_shed=338`, `vs_sdk_pct=100.00%`, `vs_no_retry_pct=100.00%`, `norm_shed_pct=0.00%`, `norm_fail_pct=0.00%`
  - `admission_control`: `fraction_metastable=0.00`, `median_recovery_time_s=17.0`, `median_final_goodput_ratio=0.9974`, `median_tasks_shed=379`, `vs_sdk_pct=100.00%`, `vs_no_retry_pct=100.00%`, `norm_shed_pct=0.00%`, `norm_fail_pct=0.00%`
- Plot: `results/E4.png`
- Conclusion: Retry budget recovers 10/10 with zero shed tasks; circuit breaker and admission control recover faster but shed ~340-380 tasks. sdk_default and backoff_jitter stay stuck 10/10.

### E4b — Rescuing a run that is already stuck
- Date: 2026-12-16
- Status: logged
- Question: If the policy is switched 60 s after the burst ends, which policies recover the run, and how fast?
- Config + seed: `sdk_default`, `failed_costs_quota` only, burst `0.2` for `30s`, switch at burst end + `60s`, `seed` in `{1..5}`, 300 s observed after the switch (25 runs, `experiments/run_e4b.py`). Recovered = rolling goodput >= 90% of baseline, checked from switch + 10 s.
- Result (`results/E4b.csv`; goodput ratio is the last 120 s of the 300 s, divided by baseline):

| Policy | Recovered | Median time to recover | Median goodput ratio |
|---|---|---|---|
| `retry_budget` | 5/5 | 18 s | 0.99 |
| `no_retry` | 5/5 | 20 s | 0.99 |
| `circuit_breaker` | 5/5 | 27 s | 0.99 |
| `admission_control` | 0/5 | - | 0.48 |
| `backoff_jitter` | 0/5 | - | 0.00 |

- Why admission control fails: it lowers the average load enough, but not the peaks. It sends 73-75 requests/s against a capacity of 100/s, yet 32-33% of seconds are over capacity. Rejections repeat every 6 s (autocorrelation 0.92-0.95), because rejected calls all wait the same 5 s `Retry-After` and come back together. Each wave empties the 1 s bucket and its rejected requests push the quota into debt; between waves quota goes unused. Admission control sheds on the 10 s average 429 rate (0.48-0.49) and only turns away new tasks, not retries already in flight, so it settles at about half the tasks shed (0.47-0.49) and 0.46-0.50 of baseline goodput.
- Conclusion: Prevention and rescue differ: admission control prevents collapse (E4) but cannot rescue a stuck system with a fixed 5 s `Retry-After` (E4b; see E4c for jitter); retry budget does both. `retry_budget`, `no_retry` and `circuit_breaker` rescue 5/5 stuck runs; `admission_control` and `backoff_jitter` rescue 0/5. E4 had all toggles on and the policy in place from the start, so the two are not directly comparable.

### E4c — Admission control rescue with Retry-After jitter
- Date: 2026-12-16
- Status: logged
- Question: Does Retry-After jitter change whether `admission_control` rescues a stuck run?
- Config + seed: as E4b, switch to `admission_control` at burst end + `60s`, `retry_after_jitter_s` in `{0, 1, 2, 5}` for the whole run (also before the switch), `seed` in `{1..5}` (20 runs, `experiments/run_e4c.py`). Recovered = as in E4b: rolling goodput reaches 90% of baseline at least once.
- Result (`results/E4c.csv`; medians over 5 seeds, range in brackets; final ratio is the last 120 s of the 300 s, divided by baseline):

| Jitter | Goodput ratio at switch | Recovered | Median time to recover | Final goodput ratio | 429 rate | Shed share |
|---|---|---|---|---|---|---|
| 0 s | 0.11 | 0/5 | - | 0.48 (0.46-0.50) | 0.48 | 0.48 |
| 1 s | 0.16 | 2/5 | 48 s | 0.52 (0.50-0.52) | 0.44 | 0.43 |
| 2 s | 0.34 | 5/5 | 34 s | 0.58 (0.55-0.60) | 0.37 | 0.36 |
| 5 s | 0.35 | 5/5 | 26 s | 0.99 (0.96-1.01) | 0.05 | 0.05 |

### E4f — Policy comparison under `failed_costs_quota` only (prevention)
- Date: 2026-12-16
- Status: logged
- Question: Which policies prevent collapse under `failed_costs_quota` only (same conditions as E4b)?
- Config + seed: `{no_retry, sdk_default, backoff_jitter, retry_budget, circuit_breaker, admission_control}`, `failed_costs_quota=True` only, burst `0.2` for `30s` vs no burst (`sdk_default` and `no_retry` baselines), `seed` in `{1..10}` (120 runs, `experiments/run_e4f.py`)
- Result (numbers only, `results/E4f.csv`):
  - `no_retry`: `fraction_metastable=0.00`, `median_recovery_time_s=14.5`, `median_final_goodput_ratio=0.9974`, `median_tasks_shed=0`, `vs_sdk_pct=100.00%`, `vs_no_retry_pct=100.00%`, `norm_shed_pct=0.00%`, `norm_fail_pct=0.00%`
  - `sdk_default`: `fraction_metastable=1.00`, `median_recovery_time_s=null`, `median_final_goodput_ratio=0.0579`, `median_tasks_shed=0`, `vs_sdk_pct=100.00%`, `vs_no_retry_pct=100.00%`, `norm_shed_pct=0.00%`, `norm_fail_pct=0.00%`
  - `backoff_jitter`: `fraction_metastable=1.00`, `median_recovery_time_s=null`, `median_final_goodput_ratio=0.0000`, `median_tasks_shed=0`, `vs_sdk_pct=100.00%`, `vs_no_retry_pct=100.00%`, `norm_shed_pct=0.00%`, `norm_fail_pct=0.00%`
  - `retry_budget`: `fraction_metastable=0.00`, `median_recovery_time_s=16.0`, `median_final_goodput_ratio=0.9974`, `median_tasks_shed=0`, `vs_sdk_pct=100.00%`, `vs_no_retry_pct=100.00%`, `norm_shed_pct=0.00%`, `norm_fail_pct=0.00%`
  - `circuit_breaker`: `fraction_metastable=0.00`, `median_recovery_time_s=14.5`, `median_final_goodput_ratio=0.9974`, `median_tasks_shed=338`, `vs_sdk_pct=100.00%`, `vs_no_retry_pct=100.00%`, `norm_shed_pct=0.00%`, `norm_fail_pct=0.00%`
  - `admission_control`: `fraction_metastable=0.00`, `median_recovery_time_s=17.0`, `median_final_goodput_ratio=0.9974`, `median_tasks_shed=379`, `vs_sdk_pct=100.00%`, `vs_no_retry_pct=100.00%`, `norm_shed_pct=0.00%`, `norm_fail_pct=0.00%`
- Note: `circuit_breaker` and `admission_control` match E4 (`338` and `379` shed, `14.5 s` and `17.0 s` recovery) because in E4 the single 15 s `key_cooldown` finishes during the 30 s burst and `context_inflation` (+100 tokens/retry) never causes TPM to bind or alters task admission.

### E5 — Sim vs real HTTP (OpenAI SDK against mock provider)
- Date: 2026-12-16
- Status: logged
- Question: Do sim predictions match real-HTTP runs (verdict in >= 2/3 runs, median recovery within ±20%)?
- Config + seed: 4 configs at 80% utilization (`6000 RPM`, `7,000,000 TPM`), burst `0.2` for `10s`, warmup `60s`, baseline `60s`, `300s` post-burst (`total_duration_s=430s`), real seeds `1..3` (`experiments/run_e5.py`, raw JSONs in `results/real/`) vs sim seeds `1..5`. Baseline HTTP send rate check: `83.40 req/s` (`104.2%` of `80.0 req/s` target, within 5%; no scaling needed).
- Prediction (written before running, 5 sim seeds `1..5`, burst `0.2` for `10s`, 80% utilization):
  - `sdk_default`, `failed_costs_quota` ON: `5/5` stuck (`1.00`), median recovery `null`
  - `sdk_default`, all toggles OFF: `0/5` stuck (`0.00`), median recovery `11.0 s`
  - `retry_budget`, `failed_costs_quota` ON: `0/5` stuck (`0.00`), median recovery `16.0 s`
  - `no_retry`, `failed_costs_quota` ON: `0/5` stuck (`0.00`), median recovery `15.0 s`
- Result:

| Config | Sim stuck (5 seeds) | Sim med recovery | Real stuck (3 seeds) | Real med recovery | Diff | Pass |
|---|---|---|---|---|---|---|
| `sdk_default`, `failed_costs_quota` ON | 5/5 | — | 3/3 | — | — | PASS |
| `sdk_default`, all toggles OFF | 0/5 | 11.0 s | 0/3 | 11.0 s | 0.0% | PASS |
| `retry_budget`, `failed_costs_quota` ON | 0/5 | 16.0 s | 0/3 | 16.0 s | 0.0% | PASS |
| `no_retry`, `failed_costs_quota` ON | 0/5 | 15.0 s | 0/3 | 15.0 s | 0.0% | PASS |

- Conclusion: 4/4 configs pass: real OpenAI SDK HTTP runs match sim verdicts (`3/3` per config) and median recovery times (`0.0%` difference, well within ±20%).
- Note: Real and sim runs are genuinely independent (for `c2_sdk_off` seed 1, `292/430` per-second goodput values differ, `max_abs_diff=8.0` tasks/s, `mean_abs_diff=1.2581` tasks/s; `c2_sdk_off` seed 3 recovers at `12.0 s` real vs `11.0 s` sim); the medians coincide because both use the same seeded Poisson arrivals and 10 s rolling window checked at 1 s resolution.

### E7 — Gateway v0 prevention, rescue, and normal-load overhead
- Date: 2026-12-17
- Status: logged
- Question: Does `gateway` v0 prevent and rescue stuck runs with `<= 5%` normal-load overhead?
- Config + seed: Real HTTP, unmodified `AsyncOpenAI(max_retries=2)` clients, `failed_costs_quota=True` at mock (`6000 RPM`, `7,000,000 TPM`), burst `0.2` for `10s`, 80% utilization, seeds `1..3` (`experiments/run_e7.py`, raw JSONs in `results/real/e7_*.json`).
- Prediction (written before running):
  - Config 1 (direct to mock, no gateway) and Config 2 (gateway `passthrough`): `3/3` stuck.
  - Config 3 (gateway `retry_budget`) and Config 4 (gateway `retry_budget` + `retry_after_jitter_s=2`): `0/3` stuck (prevent collapse).
  - Config 5 (rescue: `passthrough` -> `retry_budget` at `burst_end + 60 s`): `3/3` rescued (`0/3` stuck).
  - Overhead (no burst, `retry_budget` gateway vs direct): goodput `>= 95%` (`<= 5%` overhead).
- Result:

| Config | Stuck (3 seeds) | Median recovery | Median final goodput ratio | Pass |
|---|---|---|---|---|
| 1. Direct to mock (no gateway, E5 c1) | 3/3 | — | 0.0856 | — |
| 2. Gateway `passthrough` | 3/3 | — | 0.1225 | — |
| 3. Gateway `retry_budget` | 3/3 | — | 0.3904 | **FAIL** |
| 4. Gateway `retry_budget` + `jitter=2s` | 2/3 | 16.0 s (1/3) | 0.3446 | **FAIL** |
| 5. Rescue (`passthrough` -> `retry_budget`) | 1/3 | 61.5 s (2/3) | 0.7817 | — |

- Normal-load overhead (no burst, seeds `1..3`, Config 3 vs Config 1):
  - Direct (`e7_noburst_direct`): mean goodput `16.0919` tasks/s (`16.0459`, `16.2757`, `15.9541`), mean p95 latency `5.3437 s`.
  - Gateway `retry_budget` (`e7_noburst_budget`): mean goodput `12.0568` tasks/s (`6.1405`, `16.2784`, `13.7514`), mean p95 latency `19.6886 s`.
  - Goodput ratio `74.92%` (`25.08%` overhead, fails `>= 95%`), added p95 latency `+14.3449 s` (**FAIL**).
- Conclusion: **FAIL** — `gateway` v0 improves final goodput (`0.39` vs `0.09` direct) and shows no clean rescue in Config 5 (see the note below), but fails both prevention (`3/3` stuck in Config 3, `2/3` stuck in Config 4) and normal-load overhead (`74.92%` goodput, `+14.34 s` p95) because shedding a retry with `429` causes unmodified `sdk_default` clients to sleep `5 s` and retry again rather than failing fast.
- Note on Config 5: the `2/3` recovered runs are not evidence of rescue. Seed 1 recovered `36 s` after the burst, before the switch at `60 s`, and seed 2 ended at `0.78` of baseline. E7c is the evidence that the gateway rescues stuck runs (`3/3`).

### E7b — Gateway v0 rerun with subprocess isolation and fail-fast shedding (`x-should-retry: false`)
- Date: 2026-12-17
- Status: logged
- Question: With GIL-free subprocess isolation (D42) and `x-should-retry: false` on shed retries (D43), does `gateway` v0 prevent and rescue stuck runs with `<= 5%` normal-load overhead?
- Config + seed: Real HTTP, unmodified `AsyncOpenAI(max_retries=2)` clients, `failed_costs_quota=True` at mock (`6000 RPM`, `7,000,000 TPM`), burst `0.2` for `10s`, 80% utilization, seeds `1..3` (`experiments/run_e7.py`, raw JSONs in `results/real/e7b_*.json`).
- Prediction (written before running):
  - Config 1 (direct, E5 c1) and Config 2 (gateway `passthrough`): `3/3` stuck.
  - Config 3 (gateway `retry_budget`) and Config 4 (gateway `retry_budget` + `retry_after_jitter_s=2`): `0/3` stuck (prevent collapse).
  - Config 5 (rescue: `passthrough` -> `retry_budget` at `burst_end + 60 s`): `0/3` stuck (`3/3` rescued).
  - Overhead (no burst, seeds `1..3`): both `passthrough` vs direct and `retry_budget` vs direct have goodput `>= 95%` (`<= 5%` overhead).
- Result:

| Config | Stuck (3 seeds) | Median recovery | Median final goodput ratio | Pass |
|---|---|---|---|---|
| 1. Direct to mock (no gateway, E5 c1) | 3/3 | — | 0.0856 | — |
| 2. Gateway `passthrough` | 3/3 | — | 0.0000 | — |
| 3. Gateway `retry_budget` | 0/3 | 16.0 s | 0.9980 | **PASS** |
| 4. Gateway `retry_budget` + `jitter=2s` | 0/3 | 16.0 s | 0.9980 | **PASS** |
| 5. Rescue (`passthrough` -> `retry_budget`) | 3/3 | — | 0.0000 | **FAIL** (rescue) |

- Normal-load overhead (no burst, seeds `1..3`):
  - Direct (`e7b_noburst_direct`): mean goodput `16.0901` tasks/s (`16.0459`, `16.2703`, `15.9541`), mean p95 latency `5.3130 s`.
  - Gateway `passthrough` (`e7b_noburst_passthrough`): mean goodput `16.0928` tasks/s (`16.0432`, `16.2784`, `15.9568`), **`100.02%`** of direct, added p95 latency **`+0.0303 s`** (**PASS**).
  - Gateway `retry_budget` (`e7b_noburst_budget`): mean goodput `16.0928` tasks/s (`16.0459`, `16.2757`, `15.9568`), **`100.02%`** of direct, added p95 latency **`+0.0307 s`** (**PASS**).
- Conclusion: **PASS** on prevention and overhead (`0/3` stuck in Configs 3 and 4 vs `3/3` stuck in Configs 1 and 2; `100.02%` normal-load goodput and `+0.031 s` p95 latency), while Config 5 (mid-incident rescue from `passthrough`) stayed stuck `3/3` because `gateway`'s `httpx.AsyncClient` wedged `~100–520` upstream connections during the post-burst retry wave (leaving `mock` `req_tokens=+99.0` at `~15 req/s` and `6,930` requests in flight in the client).

### E7c — Config 5 rescue rerun after `httpx2` fix in `gateway`
- Date: 2026-12-17
- Status: logged
- Question: With `gateway` using `httpx2.AsyncClient` (fixing the `httpx` post-burst connection stall), does Config 5 (`passthrough` -> `retry_budget` at `burst_end + 60 s`) rescue `3/3` stuck runs?
- Config + seed: `sdk_default`, `failed_costs_quota=True`, burst `0.2` for `10s`, 80% utilization, switch at `t=190 s`, seeds `1..3` (raw JSONs in `results/real/e7c_c5_rescue_s*.json`).
- Result:

| Seed | Stuck | Recovery (from burst end) | Time after switch | Final goodput ratio | Gateway forwarded | Shed retries |
|---|---|---|---|---|---|---|
| 1 | No | 75.0 s | 15.0 s | 0.9837 | 34978 | 293 |
| 2 | No | 76.0 s | 16.0 s | 0.9954 | 34998 | 258 |
| 3 | No | 76.0 s | 16.0 s | 1.0216 | 34656 | 373 |

- Conclusion: **PASS** — `3/3` stuck runs rescued (`0/3` stuck, median recovery `76.0 s` from burst end = `16.0 s` after switch, vs matching sim `78.0 s` = `18.0 s` after switch).

### E7d: E7b direct vs gateway rerun with the `httpx2` client
- Date: 2026-12-27
- Status: logged
- Question: E7b was measured with the old `httpx` gateway client. Do its prevention and overhead results hold with the current `httpx2` client?
- Config + seed: same as E7b (real HTTP, `sdk_default`, `failed_costs_quota=True`, 80% utilization, burst `0.2` for `10 s` or no burst, `430 s` runs, seeds `1..3`), direct vs gateway `retry_budget`. All 12 runs were done one at a time (`experiments/run_e7d.py`, raw JSONs in `results/real/e7d_*.json`). The E7b files are kept.
- Prediction: none written before running.
- Result (means over 3 seeds, throughput over everything after warmup, p95 over completed tasks only):

| Load | Side | Throughput (tasks/s) | p95 (s) | Added p95 (s) | Stuck |
|---|---|---|---|---|---|
| Normal | Direct | 16.090 | 5.323 | | 0/3 |
| Normal | Gateway `retry_budget` | 16.090 | 5.328 | +0.005 | 0/3 |
| Burst | Direct | 3.618 | 44.191 | | 3/3 |
| Burst | Gateway `retry_budget` | 15.490 | 5.328 | -38.863 | 0/3 |

- Conclusion: the E7b result holds. The gateway kept 100% of direct throughput at normal load and prevented collapse in 3/3 runs (recovery `16.0 s` in each). The `+0.005 s` is one seed differing by `0.015 s`; the other two seeds were identical. The p95 values move in steps of about `0.015 s`, so treat the added latency as too small for this setup to measure, not as an exact figure. Rescue from a stuck state was not rerun here (see E7c).

### E7e: E7d gateway runs on the current gateway
- Date: 2026-12-27
- Status: logged
- Question: after E7d the gateway changed (compression headers, `min_retries=3` per 10 s window). Do the E7d gateway results still hold?
- Config + seed: the gateway half of E7d, unchanged (`retry_budget`, normal and burst, seeds `1..3`), one run at a time (`experiments/run_e7e.py`, raw JSONs in `results/real/e7e_*.json`). The gateway code is the same as in v2.0.2. The E7d direct runs were not repeated, because that path does not use the gateway.
- Prediction: none written before running.
- Result (means over 3 seeds, same measures as E7d):

| Load | Run | Throughput (tasks/s) | p95 (s) | Recovery (s) | Stuck |
|---|---|---|---|---|---|
| Normal | E7d gateway (old) | 16.090 | 5.328 | | 0/3 |
| Normal | E7e gateway (new) | 16.090 | 5.328 | | 0/3 |
| Burst | E7d gateway (old) | 15.490 | 5.328 | 16 / 16 / 16 | 0/3 |
| Burst | E7e gateway (new) | 15.491 | 5.328 | 16 / 16 / 16 | 0/3 |

- Conclusion: the E7d gateway results hold on the current code. The direct numbers used for comparison come from the earlier E7d session.

### E8 — Gateway v1 metastability detector and `auto_protect`
- Date: 2026-12-17
- Status: logged
- Question: Does `MetastabilityDetector` detect collapse (`passthrough` + burst), produce `0` false alarms with no burst, and rescue `3/3` runs when `auto_protect=True`?
- Config + seed: `sdk_default`, `failed_costs_quota=True` at mock, burst `0.2` for `10s` (`t=120..130s`) vs no burst, seeds `1..3` (`experiments/run_e8.py`, raw JSONs in `results/real/e8_*.json`).
- Prediction (written before running):
  - `(a)` `passthrough` + burst (`0.2 × 10 s`), seeds `1..3`: detector enters `metastable` `~22–32 s` after burst end (`3/3` detected).
  - `(b)` `passthrough` + no burst, seeds `1..3`: `0/3` false alarms (`state` stays `healthy`).
  - `(c)` `passthrough` + `auto_protect=True` + burst (`0.2 × 10 s`), seeds `1..3`: `auto_protect` switches to `retry_budget` and rescues `3/3` runs (`0/3` stuck).
- Result:

| Case | Seeds | Outcome | Per-seed values | Median |
|---|---|---|---|---|
| `(a)` `passthrough` + burst (detection) | 1..3 | `3/3` detected | `28.31 s`, `28.06 s`, `27.01 s` after burst end | `28.06 s` |
| `(b)` `passthrough` + no burst (false alarms) | 1..3 | `0/3` false alarms (3 runs, ~21 min of normal traffic) | `healthy` (`[]` changes) on all 3 seeds | `0` |
| `(c)` `passthrough` + `auto_protect` + burst | 1..3 | `0/3` stuck (`3/3` rescued) | rec `42.0 s`, `42.0 s`, `40.0 s` (`final` `0.9842`, `0.9944`, `1.0227`) | `42.0 s` |

- Conclusion: **PASS** — the detector catches collapse `~28 s` after burst end with `0/3` false alarms, and `auto_protect` rescues `3/3` runs (median recovery `42.0 s` from burst end, `~13–14 s` after switching).
- Timing split (`e8_c_autoprotect_s1..3`): `42.0 s` median total = `28.00 s` detection after burst end (`29.22 s`, `28.00 s`, `26.06 s`) + `13.94 s` recovery after switch (`12.78 s`, `14.00 s`, `13.94 s`).

### E8b: E8 automatic recovery on the current gateway
- Date: 2026-12-27
- Status: logged
- Question: does `auto_protect` still rescue every run on the current gateway code?
- Config + seed: E8 case (c), unchanged (`passthrough` + `auto_protect` + burst `0.2` for `10 s`, seeds `1..3`), one run at a time (`experiments/run_e7e.py e8b`, raw JSONs in `results/real/e8b_*.json`). Cases (a) and (b) were not rerun.
- Prediction: none written before running.
- Result (seconds, seeds 1 / 2 / 3):

| Run | Stuck | Burst end to switch | Switch to recovery | Total recovery | Median total |
|---|---|---|---|---|---|
| E8 (old) | 0/3 | 29.2 / 28.0 / 26.1 | 12.8 / 14.0 / 13.9 | 42 / 42 / 40 | 42 |
| E8b (new) | 0/3 | 27.4 / 28.0 / 28.0 | 12.6 / 14.0 / 12.0 | 40 / 42 / 40 | 40 |

- Conclusion: automatic recovery holds, 3/3 rescued. The 2 s lower median is within the spread between seeds, so it is not an improvement.

### E9 — Rate-limiter accounting sensitivity audit
- Date: 2026-12-18
- Status: logged
- Question: Does the headline tipping result (2 s burst at 10% capacity tips `sdk_default` at 80% load) and rescue behavior depend on bucket vs sliding-window accounting, debt floor (`-60 s` vs `0`), or `reject_cost` (`debit` vs `free`)?
- Config + seed: Base `sdk_default`, `baseline_utilization=0.8`, `burst_capacity_fraction=0.1`, `failed_costs_quota=True`, burst durations `{2, 10, 30} s`, random burst-start offset `U[0, 1) s` per seed, seeds `1..5` (`experiments/run_e9.py`, raw CSVs `results/e9_main.csv`, `results/e9_rescue.csv`, `results/e9_drain_release.csv`). Rescue sub-grid on all 51 tipped runs: switch at `burst_end + 60 s` to `retry_budget`, `admission_control` at `{50, 35, 25, 10}%` caps, and `backoff_jitter` using sustained recovery (`recovered_at` and `post_rescue_goodput >= 0.9`). Drain-and-release: `admission_control` capped at `25%` or `50%` for `30 s`, then cap released (5 tipped runs each, `bucket_debit_floor60`, `10 s` burst, seeds `1..5`). Follow-up checks: `bucket_debit_floor0` seeds `11..20`; `retry_after_jitter_s=10.0` at `10 s` burst seeds `1..5`.
- Result (`results/e9_main.csv`, tipped `k/5` (stuck, or recovered and then relapsed) and median `final_goodput_ratio` in parentheses; pre-burst `baseline_goodput = 16.27` tasks/s for all 5 modes below; `sliding_1s_debit` dropped as unstable at baseline with `baseline_goodput = 0.73` tasks/s):

| Mode | 2 s burst | 10 s burst | 30 s burst |
|---|---|---|---|
| `bucket_debit_floor60` (current) | 5/5 (`0.07`) | 5/5 (`0.07`) | 5/5 (`0.06`) |
| `bucket_debit_floor0` | 0/5 (`0.99`) | 5/5 (`0.51`) | 5/5 (`0.51`) |
| `bucket_free` | 0/5 (`0.99`) | 0/5 (`0.99`) | 0/5 (`0.99`) |
| `sliding_10s_debit` | 3/5 (`0.58`) | 5/5 (`0.54`) | 5/5 (`0.54`) |
| `sliding_60s_debit` | 0/5 (`0.99`) | 0/5 (`0.99`) | 0/5 (`0.99`) |

- Rescue (`results/e9_rescue.csv`, `bucket_debit_floor60`, 15 tipped runs, sustained `>= 0.9` recovery) & drain-and-release (`results/e9_drain_release.csv`, 5 tipped runs each):
  - `retry_budget`: `15/15` rescued (`med_t=19 s`, `med_gp=0.99`, `med_429=0.018`).
  - Static `admission_control` (`50/35/25/10%` caps): `0/15` sustained (`med_gp = 0.55, 0.39, 0.28, 0.12`, `med_429 = 0.112–0.195`; first-crossing only from transient backlog drain).
  - `backoff_jitter`: `0/15` rescued (`med_gp=0.00`, `med_429=0.985`).
  - Drain-and-release (`30 s` cap then off): `25%` cap rescues `4/5` (`med_t=30 s`, `med_gp=0.98`, `med_429=0.036`); `50%` cap rescues `0/5` (`med_gp=0.47`, `med_429=0.478`).
- Self-audit findings & hypothesis verdicts:
  - `(a)` `bucket_debit_floor0` **refuted** (2 s recovers `15/15` across seeds `1..5` and `11..20`, so the 2 s headline depends on carry-over debt; however `10 s` and `30 s` still tip `5/10` on seeds `11..20` with median goodput `0.51`).
  - `(b)` `sliding_10s_debit` / `sliding_60s_debit` **refuted for 10 s, confirmed for 60 s** (`sliding_60s_debit` recovers `5/5` at all durations; `sliding_10s_debit` tips `5/5` at 10 s and 30 s).
  - `(c)` `retry_after_jitter_s=10.0` (10 s burst, seeds `1..5`): **confirmed** for `bucket_debit_floor60` (`5/5` stuck) and `sliding_1s_debit` (`5/5` stuck); **refuted** for `bucket_debit_floor0` (`0/5` stuck).
  - `(d)` `admission_control` at `50/35/25/10%` caps: **refuted** for static caps (`0/15` sustained), **partially confirmed for drain-and-release** at `25%` (`4/5` rescued to `0.98` goodput after 30 s cap release, reversing our earlier "admission control can't rescue" E4b claim when a temporary <33% drain cap is used).
- Plot: `results/e9.png`
- Conclusion: The 2 s tipping headline depends on `-60 s` carry-over debt in a 1 s bucket (`floor0` recovers from 2 s and `10 s` sliding tips in `3/5`, and both tip `5/5` at 10 s and 30 s; `60 s` sliding and `free` always recover). `retry_budget` (`15/15`) and `25%` drain-and-release admission control (`4/5`) both rescue stuck runs to `>= 0.98` goodput, reversing our earlier claim that admission control cannot rescue.

### E10 — Real free-tier provider rate-limiter probe (Groq & Gemini)
- Date: 2026-12-18
- Status: logged
- Question: For real free-tier OpenAI-compatible providers (Groq `qwen/qwen3.8-27b` and Gemini `gemini-3.5-flash-lite`), what is the enforcement window, do 429s count against quota, and what `Retry-After` / `x-ratelimit-*` headers are returned?
- Config + seed: `realhttp/probe.py` (`max_tokens=1`, prompt `"hi"`):
  - **Groq** (`https://api.groq.com/openai/v1`, `qwen/qwen3.8-27b`, `142` reqs in `results/e10_groq.csv`): P1 `55 s` at `0.75 req/s`; P2 `3` reps of `idle` vs `6 s` `hammer` (`65 s` gaps).
  - **Gemini** (`https://generativelanguage.googleapis.com/v1beta/openai`, `gemini-3.5-flash-lite`, `127` reqs in `results/e10_gemini.csv`): P1 `65 s` at `0.31 req/s`; P2 `2` reps of `idle` vs `6 s` `hammer` (`65 s` gaps).
  - Mock validation (`--validate-mock`): `5/5` E9 modes identified.
- Result:

| Provider / Model | Window & refill | Rejections count? | `Retry-After` / headers | Closest E9 mode |
|---|---|---|---|---|
| Groq (`qwen/qwen3.8-27b`) | `~10` token bucket, `1 token / 6.0 s` (`10 RPM`) | **No** (`idle` `[6.34,6.25,6.17]s` vs `hammer` `[6.20,3.14,6.67]s`, `rem_req` unchanged on 429) | `Retry-After: 6`; `x-ratelimit-limit-requests=100` (24h), `tpm=8000` | `bucket_free` (multi-s bucket) |
| Gemini (`gemini-3.5-flash-lite`) | `~60 s` window (`15 RPM`, `58.1 s` to clear 15-req burst) | **Not seen to** (inconclusive in E10b; in E10c it kept accepting requests at a steady 2x the limit) | None (no `Retry-After` or `x-ratelimit-*` headers) | `sliding_60s`, rejections treated as free |

- Conclusion: Groq does not debit quota on 429s and behaves like `bucket_free` (`10 RPM`, `Retry-After: 6`), which recovers without collapse in E9. Gemini behaves like a `~60 s` window (`15 RPM`, no `Retry-After`), and in E10c it kept accepting requests while constantly over the limit. A limit that fully resets each minute would look the same, so this does not show how Gemini counts rejections. (Corrected after E10b and E10c. The first version said neither provider counts rejections.)

### E10b: Gemini rerun, do rejections count?
- Date: 2026-12-27
- Status: logged (inconclusive)
- Question: E10's "No" for Gemini rested mainly on one repeat. Does it hold over 5 idle/hammer pairs?
- Config + seed: `gemini-3.5-flash-lite`, free tier, `realhttp/probe.py --pairs-only --reps 5 --max-requests 150`, otherwise as E10 (`6 s` hammer, `65 s` gaps, `3 s` polls). Raw data in `results/e10b_gemini.csv`.
- Prediction: none written before running.
- Result: the cap of `150` requests was reached during pair 4, because each arm needs `15` to `17` requests just to hit the limit. 3 of 5 pairs are complete:

| Pair | Idle wait | 200s while hammering | Wait after hammering | Reading |
|---|---|---|---|---|
| 1 | 3.7 s | 2 | 3.6 s | Not usable: the hammer arm never got a 429 |
| 2 | 3.8 s | 1 (after 2 s) | 31.2 s | Mixed: one early 200, then blocked much longer than idle |
| 3 | 21.2 s | 1 (at once) | 13.6 s | Mixed: one early 200, then blocked |
| 4 | not reached | not run | not run | Cap reached |
| 5 | not run | not run | not run | Cap reached |

- Conclusion: inconclusive. The idle wait alone varied from `3.7 s` to `21.2 s`, so a difference after hammering cannot be put down to the rejections. Read E10's "No" for Gemini as unconfirmed. The E10 Groq result is not affected. A clear answer needs a larger cap: 5 pairs at this rate take about 250 requests. E10c later answered it with a different method.

### E10c: Gemini at a steady 2x the limit
- Date: 2026-12-27
- Status: logged
- Question: do rejected requests count against the Gemini free-tier limit?
- Config: `experiments/run_e10c.py`, `gemini-3.5-flash-lite`, free tier. `30` requests/min (2x the `15 RPM` limit) for 3 minutes, then `90 s` of silence and one last request. 2 runs, `91` requests each.
- Why this is cleaner than E10b: at 2x the limit, a limiter that counts rejections never gets room again, so successes drop to about zero. One that doesn't count them keeps accepting about `15` per minute.
- Decision rule (written and committed before any Gemini run; minute 1 is ignored):
  - **Free:** at least 70% of the limit (`11` or more) succeed in minute 2 and in minute 3.
  - **Counted:** at most 20% of the limit (`3` or fewer) succeed in minute 2 and in minute 3, and the request after the silence succeeds, so it was not a daily limit.
  - **Inconclusive:** everything else. Also if under 95% of requests got a 200 or a 429, or if minute 2 or 3 has fewer than 5 rejections.
  - Both runs must agree. Otherwise the answer is inconclusive.
- Check on the mock first (60 s window, real HTTP): the rule was right in both cases. Data in `results/e10c_mock_free.csv` and `results/e10c_mock_debit.csv`.
- Result (`results/e10c_gemini_r1.csv`, `results/e10c_gemini_r2.csv`; runs started 26 minutes apart, 182 requests in total):

| Run | 200s in minute 1 / 2 / 3 | 429s in minute 1 / 2 / 3 | 200 after silence | Verdict |
|---|---|---|---|---|
| Mock, rejections free | 15 / 15 / 15 | 15 / 15 / 15 | yes | free |
| Mock, rejections counted | 15 / 0 / 0 | 15 / 30 / 30 | yes | counted |
| Gemini run 1 | 19 / 18 / 17 | 12 / 12 / 12 | yes | free |
| Gemini run 2 | 18 / 18 / 17 | 12 / 12 / 13 | yes | free |

- Counting detail: the script measures minutes from the first recorded send (`0.016 s`), so in run 1 the sends at `60.0 s` and `120.0 s` fall into the minute before. Counted by the planned schedule, run 1 is 18 / 18 / 18. The verdict is the same.
- Conclusion: **free**, by the rule written beforehand, in both runs. Being over the limit all the time did not stop Gemini from accepting a full share of requests every minute.
- Limits of this result:
  - Successes came mostly in a block at the start of each minute. That fits a sliding window that ignores rejections, but also a fixed window that resets each minute. In a fixed window, rejections could be counted and still have no effect after the reset. So the result shows that rejections do not keep the limit exhausted, not how Gemini counts them internally.
  - Gemini accepted `17` to `19` per minute, a little above the nominal `15`. The reason is unknown.
  - One model, one free-tier project, one evening. Paid tiers and token limits were not tested.

### E11 — Client comparison on the `tippingpoint chaos` proxy
- Date: 2026-12-18
- Status: logged
- Question: Under identical workloads against `tippingpoint chaos` (`openai-documented`), how do 5 client setups (`sdk_default`, `sdk_tenacity`, `paced_queue`, `litellm_router`, `gateway`) compare?
- Config + seed: `experiments/run_e11.py` (needs `pip install -e ".[e11]"`), `180 s` runs, **1 job = 5 sequential LLM calls with a 60 s job deadline**, `80%` utilization, burst `0.1` capacity at `t=60 s` for `10 s`, seeds `1..3`. `openai-documented` at `600 RPM` / `700k TPM`. (`groq-measured` dropped: a `60 s` bucket at `80%` load holds `60 s` of capacity, so a `10–30 s` burst produces `0` `429`s; draining it requires a `>75 s` total blackout.) Stage E extra run: `spend-cap` (`insufficient_quota`) fault at `t=20 s` for `30 s` (`60 s` run, seed `1`). The clients, gateway and chaos proxy ran as threads in one process, not in separate processes as D42 recommends.
- Result (`results/e11_summary.csv`, medians over 3 seeds; recovery reported only when sustained `>= 0.9` at end):

| Preset | Setup | Completed | Abandoned | Att/job | Att/call | Recovery (s) | p95 (s) | Verdict |
|---|---|---|---|---|---|---|---|---|
| `openai-documented` | `sdk_default` | 189 | 100 | 5.36 | 1.459 | — | 20.56 | DEGRADED |
| `openai-documented` | `sdk_tenacity` | 79 | 212 | 8.12 | 5.767 | — | 11.50 | STUCK |
| `openai-documented` | `paced_queue` | 245 | 44 | 4.57 | 1.016 | 21.0 | 13.40 | HEALTHY |
| `openai-documented` | `litellm_router` | 195 | 96 | 5.22 | 1.434 | — | 17.40 | DEGRADED |
| `openai-documented` | `gateway` | 223 | 62 | 4.66 | 1.100 | 13.0 | 5.39 | HEALTHY |

- Stage E (`spend-cap` fault, `results/e11_spend_cap.csv`): `sdk_default` sent `366` wire attempts (`78` retries wasted on non-retryable `429`s, `4.21` attempts/job); `gateway` sent `278` wire attempts (`0` retries wasted, `3.20` attempts/job).
- Plot: `results/e11.png`
- Conclusion: On `openai-documented`, stacking `tenacity` collapses throughput (`79` jobs, `5.767` att/call, `STUCK`), while `gateway` (`13 s` recovery, `5.39 s` p95) and `paced_queue` (`245` jobs) stay `HEALTHY`; `gateway` also eliminates all wasted retries on non-retryable `429`s (`78 -> 0`).

### E12 — Detector false alarms across 12 virtual hours
- Date: 2026-12-18
- Status: logged
- Question: What is the `MetastabilityDetector` false-alarm rate over `>= 6` hours of normal `80%` load and harmless short spikes?
- Config + seed: `experiments/run_e12.py`, `sdk_default`, `80%` utilization, `failed_costs_quota=True`, `12` seeds (`1..12`) × `1800 s` (`6.0 h` per variant = `12.0 h` total). `normal_80pct`: no bursts; `short_spikes`: five `0.7 × 2 s` spikes per run (`t=300..1500 s`, `0/12` tipped).
- Result (`results/e12_detector_fa.csv`):

| Variant | Virtual hours | False alarms | Rate (/hr) | 95% Poisson upper bound | `at_risk` events |
|---|---|---|---|---|---|
| `normal_80pct` | 6.0 h | 0 | 0.000 | `<= 0.499 / hr` | 0 |
| `short_spikes` (`0.7 × 2 s`) | 6.0 h | 0 | 0.000 | `<= 0.499 / hr` | 0 |
| Combined | 12.0 h | 0 | 0.000 | `<= 0.250 / hr` | 0 |

- Conclusion: `0` false alarms across `12.0` virtual hours (`95%` upper bound `<= 0.250 / hr` combined, `<= 0.499 / hr` per variant).

### E13 — `Retry-After` sensitivity on E2 baseline
- Date: 2026-12-18
- Status: logged
- Question: Does random `Retry-After` (`1–10 s`) or a missing `Retry-After` header (SDK exponential backoff `0.5 s, 1.0 s`) change whether `openai-documented` tips?
- Config + seed: `experiments/run_e13.py`, `sdk_default`, `80%` utilization, `failed_costs_quota=True`, burst `0.1` capacity for `{2, 10, 30} s`, seeds `1..5` (`45` runs).
- Result (`results/e13_retry_after.csv`, tipped `k/5`):

| Variant | 2 s burst | 10 s burst | 30 s burst |
|---|---|---|---|
| `fixed_5s` | 5/5 | 5/5 | 5/5 |
| `random_1_10s` (`U[1, 10) s`) | 0/5 | 5/5 | 5/5 |
| `missing` (exp backoff `0.5, 1.0 s`) | 0/5 | 0/5 | 0/5 |

- Conclusion: Retries that land after capacity returns are what tip the system; the SDK's short `0.5 s + 1.0 s` backoff gives up during the burst, losing those calls (`820` failed tasks) but leaving the system healthy (`0/5` tipped). Random `1–10 s` `Retry-After` prevents the `2 s` tip (`0/5`), but `10 s` and `30 s` bursts still tip `5/5`.
- Sanity check (`30 s` burst, `seed=1`): `missing` is not an artifact—it executes `1,682` retries (`amp=1.038`, `comp=8,711`, `rec=35.0 s`) vs `fixed_5s` (`26,827` retries, `amp=1.956`, `comp=2,400`, `rec=None`). In 5 s bins after `burst_end=150 s` (`[150..180 s]`), `missing` sends `[230, 247, 239, 214, 280, 462]` with rejections `[233, 243, 240, 213, 107, 0]` (its `0.5 s + 1.0 s` backoff exhausts retries *inside* the burst so post-burst load stays ~80 req/s and drains the debt by `t=175 s`), whereas `fixed_5s` carries `5 s` retry waves past `burst_end` (`sent=[236, 228, 240, 263, 446, 563]`, `rej=[237, 228, 241, 161, 224, 314]`).
