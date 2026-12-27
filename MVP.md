# Tipping Point — MVP

## One line
Show that a short rate-limit burst can leave a fleet of LLM agents stuck in failure long after the burst ends, find what keeps it stuck, and build the fix into a gateway.

## Question
Can a brief rate-limit event push LLM-agent infrastructure into a metastable state? If so, what sustains it, how big must the burst be, and which policies get it out?

## Hypothesis
Above some burst size × duration, the system does not recover on its own after the burst ends. Below it, it does.

**Falsified if:** the system always recovers after the burst, for every policy and burst size tested. That is a valid result too: it would mean agent infra is naturally resistant because providers reject fast (429) instead of slowing down.

## Research basis
- Bronson et al., HotOS '21 — defines metastable failures (stable → vulnerable → metastable). https://doi.org/10.1145/3458336.3465286
- Huang et al., OSDI '22 — taxonomy (load-spike / capacity-drop triggers; workload / capacity amplification) and controlled reproductions. Our Stage 1 follows this approach. https://www.usenix.org/conference/osdi22/presentation/huang-lexiang
- "Bursts That Outlast Themselves" (2026) — metastability at the inference/serving layer (prefix cache). We study the client/gateway layer instead. https://arxiv.org/pdf/2611.13412
- "Retry Amplification in Distributed Systems" (2026) — retry amplification metric and retry budgeting. https://arxiv.org/pdf/2608.25403

## What we model
| Part | Expectation | Huang category |
|---|---|---|
| Provider | Request- and token-per-minute limits, 429 with Retry-After, latency grows with tokens | — |
| Agents | Tasks arrive continuously; each task makes several LLM calls; context grows each step | — |
| Burst | Provider capacity drops to X% for D seconds | Capacity-drop trigger |
| Retries | Failed calls are retried per policy | Workload amplification |
| Context inflation (toggle) | A retry adds the error to the context → more tokens | Workload amplification |
| Failed requests cost quota (toggle) | Rejected requests still consume the limit | Both |
| Key cooldown (toggle) | When at least 50% of requests in a 10 s window are 429s (minimum 50 requests), the key is locked for T s | Capacity degradation |

Retry policies: no retry (control), naive immediate, SDK default (2 retries, exponential backoff), backoff + jitter, retry budget, circuit breaker, admission control.

Baseline load runs in the vulnerable zone: below capacity, but close to it (e.g. 70–85% utilization).

## Definitions
- **Goodput:** completed *tasks* per second (not requests).
- **Baseline:** mean goodput over the 60 s before the burst.
- **Recovered:** first time at or after burst end + 10 s that rolling 10 s goodput ≥ 90% of baseline.
- **Recovery time:** time from burst end until recovered.
- **Metastable:** not recovered within 300 s (simulated) after the burst ends, or final 120 s goodput < 50% of baseline.
- **Live status is not this definition.** The dashboard's HEALTHY / DEGRADED / STUCK is a faster display rule (`DECISIONS.md` D33): STUCK can appear 30 s after the burst. Whether a live run meets the 300 s definition is a separate flag, `metastable_confirmed`. Results always use the definition above.
- **Retry amplification:** requests sent ÷ unique requests.
- Also tracked: 429 rate, wasted tokens, p95 task latency.

## Must-pass checks
1. **Control:** retries off → system recovers right after the burst.
2. **Sanity:** no burst → system stays healthy for the whole run.
3. **Conservation:** tasks arrived = completed + failed + shed + in flight; requests sent = succeeded + rejected + in flight.
4. **Determinism:** same config + seed → identical results.

## Deliverables by stage
1. **Base:** simulation engine, 3 policies, metrics, must-pass checks, one reproduction (a run that recovers vs one that stays stuck).
2. **Experiments + demo:** tipping-point heatmap, sustaining-effect isolation, the policies compared, interactive live dashboard.
3. **Real-world validation:** real OpenAI SDK over HTTP against a mock provider; sim vs real comparison; gateway v0.
4. **Product:** gateway with live metastability detection; `tippingpoint analyze` CLI that reports a setup's tipping point and recommended policy.

## Demo (Stage 2)
Live simulation in the browser: inject a burst, watch goodput stay down and the status read "Metastable", switch policy while running, watch it recover. Results tab with the heatmap; click a cell to replay that run.

## Success criteria
- All must-pass checks pass.
- The heatmap shows a clear recover/stuck boundary, or clearly shows there is none.
- **Gateway** is worth keeping only if it rescues runs that otherwise stay stuck **and** costs ≤ 5% throughput under normal load.
- **CLI** may claim to predict tipping points only if sim predictions land within ±20% of real-HTTP measurements (Stage 3). Otherwise it only compares policies relative to each other. Every report lists its assumptions.

## Out of scope
- Running agent fleets against real LLM providers (E10 later probed the Groq and Gemini free tiers with a small number of requests)
- GPU serving, KV/prefix caching
- Multi-provider routing
- Production hardening
- Formal CTMC model (optional, only if time remains)
