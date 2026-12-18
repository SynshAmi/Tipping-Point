# Tipping Point

Retry storms can keep an LLM app stuck long after the provider recovers — but only if rejected requests still count against your rate limit. OpenAI says they do. Groq and Gemini, which we measured, don't. Check your provider, and test your app.

This repo ships three tools to measure, reproduce, and prevent retry collapse: `tippingpoint probe`, `tippingpoint chaos`, and the `gateway`. Live Lab: **https://tipping-point.pages.dev** · ![Lab demo: Start, inject burst, STUCK, switch to retry budget, HEALTHY](docs/lab-demo.gif)

## In plain words

AI agents call an LLM provider in multi-step loops, and the provider caps how many requests and tokens it accepts per minute. When a brief capacity drop triggers `429` rate-limit errors, the agents' built-in retries send those failed requests again. Because rejected requests still consume rate-limit quota, fewer requests succeed, which triggers more retries and traps the system at near-zero throughput even after normal capacity returns. Putting a `10%` retry budget in front of the provider caps retries and lets the fleet recover.

## What you're looking at

![Lab hero band in STUCK](docs/lab-hero-stuck.png)
Live simulation hero band after a 10 s burst: goodput stays near zero and the status reads `STUCK.`

![Lab control row](docs/lab-controls.png)
Playback, policy switcher, burst injection, and setup controls below the hero chart.

![Findings 02 heatmap](docs/findings-heatmap.png)
Tipping-point heatmap from 192 runs showing a `2 s` drop to 10% capacity is enough to lock `sdk_default`.

![How it works loop diagram](docs/loop-diagram.png)
The 4-step feedback loop that keeps the system stuck once `429`s consume quota.

![CLI example report](docs/cli-report.png)
Generated report from `tippingpoint.analyze` on [examples/default_setup.yaml](examples/default_setup.yaml).

## The feedback loop

```mermaid
flowchart LR
  A["Agents send requests"] --> B["Provider rate limit"]
  B --> C["429 rejected"]
  C --> D["Retries"]
  D --> E["Rejected requests still cost quota"]
  E --> F["Fewer requests succeed"]
  F --> C
```

## Key results

Full tables and raw configs in [EXPERIMENTS.md](EXPERIMENTS.md):

- **Sustaining cause (E3):** `0/20` runs stuck with all toggles off; `15/15` stuck with `failed_costs_quota` across retrying policies.
- **Tipping grid (E2, E2b–E2d):** `>= 2/3` stuck in `52/64` cells (`2 s` at 10% capacity tips `3/3`); `u*(1+r) > 1` matches `32/40` (`FN=0`) and fluid model matches `35/40` (`FP=0`).
- **Policies (E4f, E4b, E9):** `retry_budget` prevents `10/10` (`0` shed) and rescues `15/15` (`19 s`); unbounded `admission_control` prevents `10/10` (`379` shed) and rescues `0/5` (`0 s` jitter), though a `25%` drain-and-release cap for `30 s` rescues `4/5`.
- **Real HTTP vs mock (E5, E7b, E7c):** `4/4` E5 configs match sim verdicts (`3/3`) and median recovery (`0.0%` diff) using the official OpenAI SDK against our local mock provider (not commercial APIs); gateway `retry_budget` prevents `3/3`, rescues `3/3` (`16.0 s`), at `100.02%` normal-load goodput (`+0.031 s` p95).
- **Real free tiers (E10):** Probing Groq (`142` reqs) and Gemini (`127` reqs) free tiers shows neither debits quota on `429`s (`bucket_free` / `sliding_60s` + `free`).
- **Detector (E8):** `3/3` detected (`28.06 s` median), `0/3` false alarms observed across 3 runs (~21 min normal traffic), `auto_protect` rescues `3/3` (`42.0 s`).

## Architecture

```mermaid
flowchart TD
  AG["Agents (OpenAI SDK)"] --> GW["Gateway (retry_budget + detector)"]
  GW --> PR["Provider (RPM / TPM)"]
  POL["Shared clock-agnostic policies"] --> GW
  POL --> SIM["SimPy Engine"]
  SIM --> UI["Lab & Findings UI"]
  SIM --> CLI["analyze CLI"]
```

## Quick start

### Dashboard

```powershell
.venv\Scripts\python.exe -m pip install -e .
npm --prefix dashboard/web install
npm --prefix dashboard/web run dev
```

### Chaos proxy & provider probe

`tippingpoint chaos` runs a local OpenAI-compatible fake provider with configurable rate-limiter accounting (`openai-documented`, `groq-measured`, `gemini-measured`, or any E9 mode) and fault injection (`burst`, `spend-cap`, `missing-retry-after`, `random-retry-after`), reporting `HEALTHY`/`DEGRADED`/`STUCK` on `Ctrl+C` or `GET /report`.

```powershell
tippingpoint chaos --mode openai-documented --rpm 600 --port 8080 --fault burst --at 60 --duration 10 --depth 0.1
```

`tippingpoint probe` measures a real OpenAI-compatible provider's enforcement window, whether `429`s debit quota, and `Retry-After` / `x-ratelimit-*` headers.

```powershell
tippingpoint probe --base-url https://api.groq.com/openai/v1 --model qwen/qwen3.8-27b --key-env GROQ_API_KEY --out results/probe.csv
```

### Gateway

```powershell
$env:GATEWAY_UPSTREAM_URL = "http://127.0.0.1:8001"
.venv\Scripts\python.exe -m uvicorn gateway.app:app --port 8002 --workers 1
```

## Research basis and limitations

- [Bronson et al., HotOS '21](https://doi.org/10.1145/3458336.3465286) — Stable → vulnerable → metastable lifecycle and deadline-abandoned work.
- [Huang et al., OSDI '22](https://www.usenix.org/conference/osdi22/presentation/huang-lexiang) — Capacity-drop triggers and workload/capacity amplification taxonomy.
- [Alvaro / Isaacs et al., HotOS '25](https://doi.org/10.1145/3713082.3730380) — Combining simulation with analytical models to bracket tipping thresholds.
- ["Bursts That Outlast Themselves" (2026)](https://arxiv.org/pdf/2611.13412) — Inference-layer metastability (prefix cache); we study the client/gateway layer.
- ["Retry Amplification in Distributed Systems" (2026)](https://arxiv.org/pdf/2608.25403) — Retry amplification metric and retry budgeting.
- [OpenAI API rate limits](https://help.openai.com/en/articles/5955598-api-rate-limits) — Unsuccessful requests contribute to per-minute limits; 1 s enforcement windows.

Limitations:
- Simulation only: runs on a SimPy virtual clock, not live commercial API calls.
- Single provider: no multi-provider routing or failover.
- Output tokens are not modeled; only input/context tokens count toward TPM.
- 1 s token buckets are documented as possible by OpenAI, but remain stricter than a 60 s sliding window.
- The dashboard's live `STUCK` badge triggers 30 s after a burst, faster than the 300 s research definition.
- Zero normal-load overhead was measured at 80% utilization and may differ closer to 100% load.
