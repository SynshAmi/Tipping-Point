# Tipping Point

A short rate-limit burst can leave LLM-agent fleets stuck in failure long after capacity returns; this repo simulates the collapse, validates it over real HTTP with the OpenAI SDK, and fixes it in a gateway.

![Lab demo: Start, inject burst, STUCK, switch to retry budget, HEALTHY](docs/lab-demo.gif)

## Question and answer

Can a brief rate-limit event push LLM-agent infrastructure into a metastable failure state, what sustains it, and which policies get it out?

Yes. At 80% utilization (`6,000` RPM), a `2 s` drop to 10% capacity leaves `sdk_default` stuck in `3/3` runs (`0.00` goodput) when rejected requests consume quota, whereas retries alone always recover (`0/20` stuck across 4 policies). A `10%` retry budget recovers `10/10` runs with `0` shed tasks and `0.0%` normal-load overhead (`+0.03 s` p95 latency in the HTTP gateway).

## Key findings

Numbers from [EXPERIMENTS.md](EXPERIMENTS.md):

| Experiment | Result | Source |
|---|---|---|
| **E3** (isolation) | `0/20` stuck with all effects off; `15/15` stuck with `failed_costs_quota` across retrying policies | [EXPERIMENTS.md](EXPERIMENTS.md#e3--sustaining-effect-isolation-across-seeds) |
| **E2** (tipping grid) | `>= 2/3` stuck in `52/64` cells; `2 s` at 10% capacity tips `3/3` runs | [EXPERIMENTS.md](EXPERIMENTS.md#e2--tipping-point-heatmap) |
| **E2b–E2d** (model bracket) | `u*(1+r) > 1` matches `32/40` cells (`FN=0`); fluid model matches `35/40` (`FP=0`) | [EXPERIMENTS.md](EXPERIMENTS.md#e2b--predicted-tipping-condition-utilization--1--max_retries--1) |
| **E4f / E4b** (policies) | `retry_budget` prevents `10/10` (`0` shed) and rescues `5/5` (`18 s`); `admission_control` prevents `10/10` (`379` shed) but rescues `0/5` (`0 s` jitter) | [EXPERIMENTS.md](EXPERIMENTS.md#e4f--policy-comparison-under-failed_costs_quota-only-prevention) |
| **E5** (sim vs real HTTP) | `4/4` configs match sim verdicts (`3/3` per config) and median recovery (`11.0 s`, `16.0 s`, `15.0 s`; `0.0%` diff) | [EXPERIMENTS.md](EXPERIMENTS.md#e5--sim-vs-real-http-openai-sdk-against-mock-provider) |
| **E7b / E7c** (gateway v0) | `retry_budget` prevents `3/3` (`16.0 s`), rescues `3/3` (`16.0 s` after switch), `100.02%` normal-load goodput (`+0.031 s` p95) | [EXPERIMENTS.md](EXPERIMENTS.md#e7b--gateway-v0-rerun-with-subprocess-isolation-and-fail-fast-shedding-x-should-retry-false) |
| **E8** (detector) | `3/3` detected (`28.06 s` median), `0/3` false alarms (~21 min normal traffic), `auto_protect` rescues `3/3` (`42.0 s`) | [EXPERIMENTS.md](EXPERIMENTS.md#e8--gateway-v1-metastability-detector-and-auto_protect) |

## Architecture

```text
  Agents (OpenAI SDK) ──► Gateway (retry_budget + detector) ──► Provider (RPM/TPM)
                                   ▲
                                   │ shared clock-agnostic policies
                                   │
  Lab & Findings UI ◄──── SimPy Engine ────► analyze CLI (setup.yaml -> report)
```

- `tippingpoint/` — SimPy discrete-event engine (`config.py`, `provider.py`, `agents.py`, `metrics.py`), clock-agnostic policies (`policies.py`), analytical fluid model (`fluid.py`), parallel sweeps (`sweep.py`), and `analyze.py` CLI.
- `dashboard/` — FastAPI + WebSocket live simulation server (`dashboard/server/`) and React + TypeScript Lab, Findings, and How it works UI (`dashboard/web/`).
- `realhttp/` — FastAPI OpenAI-compatible mock provider (`mock.py`) reusing `Provider` on wall-clock time, plus an `AsyncOpenAI` load generator (`run.py`).
- `gateway/` — FastAPI OpenAI-compatible proxy (`app.py`) enforcing `RetryBudget` via `X-Stainless-Retry-Count` and `x-should-retry: false`, plus a 1 s metastability detector (`detector.py`) with `GET /metrics` and `auto_protect`.

![Lab view in STUCK state](docs/lab.png)
![Findings page](docs/findings.png)

## Quick start

```powershell
# 1. Install Python package and dashboard dependencies
.venv\Scripts\python.exe -m pip install -e .
npm --prefix dashboard/web install

# 2. Run all Python tests
.venv\Scripts\pytest.exe -q

# 3. Run the interactive dashboard (http://localhost:5173)
npm --prefix dashboard/web run dev

# 4. Run the gateway against an upstream provider
$env:GATEWAY_UPSTREAM_URL = "http://127.0.0.1:8001"
.venv\Scripts\python.exe -m uvicorn gateway.app:app --port 8002 --workers 1

# 5. Analyze a setup YAML
.venv\Scripts\python.exe -m tippingpoint.analyze examples/default_setup.yaml --out report.md
```

## Research basis

- [Bronson et al., HotOS '21](https://doi.org/10.1145/3458336.3465286) — Stable → vulnerable → metastable lifecycle and deadline-abandoned work.
- [Huang et al., OSDI '22](https://www.usenix.org/conference/osdi22/presentation/huang-lexiang) — Capacity-drop triggers and workload/capacity amplification taxonomy.
- [Alvaro / Isaacs et al., HotOS '25](https://doi.org/10.1145/3713082.3730380) — Combining discrete-event simulation with analytical models to bracket tipping thresholds.
- ["Bursts That Outlast Themselves" (2026)](https://arxiv.org/pdf/2611.13412) — Inference-layer metastability (prefix cache); we study the client/gateway layer.
- ["Retry Amplification in Distributed Systems" (2026)](https://arxiv.org/pdf/2608.25403) — Retry amplification metric and retry budgeting.
- [OpenAI API rate limits](https://help.openai.com/en/articles/5955598-api-rate-limits) — Unsuccessful requests contribute to per-minute limits; 1-second enforcement windows.

## Limitations

- Simulation only: runs on a SimPy virtual clock, not live HTTP calls to a commercial API.
- Single provider: no multi-provider routing or failover.
- Output tokens are not modeled; only input/context tokens count toward TPM.
- 1 s token buckets are documented as possible by OpenAI, but remain stricter than a 60 s sliding window.
- The dashboard's live `STUCK` badge triggers 30 s after a burst, faster than the 300 s research definition.
- Zero normal-load overhead was measured at 80% utilization and may differ closer to 100% load.
