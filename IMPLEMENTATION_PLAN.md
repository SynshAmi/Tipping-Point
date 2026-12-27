# Implementation Plan

Tags: **[Carbon]** build in Antigravity · **[Opus]** independent review in Claude · **[You]** checkpoint.
Each phase is done only when its done-condition holds and the must-pass checks pass.

Target layout (grow it as needed, don't pre-create):
```
tippingpoint/   sim engine, provider, agents, burst, policies, metrics
experiments/    experiment scripts
results/        raw JSON + plots
tests/
dashboard/      (Stage 2)
gateway/        (Stage 3)
```

---

## Stage 1 — Base (Days 1–2)

### Phase 1 — Setup
**Status:** Done (merged to main)
- 1.1 Repo skeleton, dependencies, single config (dataclass) with seed. [Carbon]
- 1.2 Review `MVP.md` definitions and provider rules before coding. Log changes in `DECISIONS.md`. [Opus]

**Done:** project installs, `pytest` runs, review logged.

### Phase 2 — Engine
**Status:** Done (merged to main)
- 2.1 Provider: RPM + TPM token buckets, 429 with Retry-After, latency = base + per-token cost. [Carbon]
- 2.2 Agents: Poisson task arrivals, K calls per task, context grows each step. [Carbon]
- 2.3 Burst injector: capacity → X% for D seconds. [Carbon]
- 2.4 Policy interface (clock-agnostic) + naive, SDK default, backoff + jitter. [Carbon]

**Done:** a 10-minute simulated run finishes in seconds with no errors.

### Phase 3 — Metrics and checks
**Status:** Done (merged to main)
- 3.1 Metrics: 1 s time series + run summary written to JSON. [Carbon]
- 3.2 The 4 must-pass checks as pytest tests. [Carbon]
- 3.3 `run` CLI + goodput timeline plot with the burst window shaded. [Carbon]

**Done:** all 4 checks pass.

### Phase 4 — Reproduction
**Status:** Done (merged to main)
- 4.1 Sustaining toggles: quota cost of failures, context inflation, key cooldown. [Carbon]
- 4.2 **E1:** find one config that recovers and one that stays stuck. [Carbon]
- 4.3 Audit: "How could these results be fake?" Review rate limiter, retry logic, metrics. [Opus]
- 4.4 Checkpoint 2: look at the E1 plot, confirm the control check passes. [You]

**Done:** E1 logged with plot, audit issues fixed.

---

## Stage 2 — Experiments + demo (Days 3–5)

### Phase 5 — Experiments
**Status:** Done (merged to main)
- 5.1 Sweep runner: parallel runs, each writes `results/<ID>.json`. [Carbon]
- 5.2 **E2:** tipping-point heatmap (burst size × duration). [Carbon]
- 5.3 **E3:** each sustaining effect alone vs combined. [Carbon]
- 5.4 Policies: retry budget, circuit breaker, admission control. [Carbon]
- 5.5 **E4:** policy comparison: recovery time + overhead under normal load. [Carbon]
- 5.6 Check that every claim in `EXPERIMENTS.md` is backed by the data. [Opus]
- Note: Extra experiments E2b, E2c, and E2d were added (see `EXPERIMENTS.md`).

**Done:** E2–E4 logged.

### Phase 6 — Dashboard
**Status:** Done (merged to main)
- 6.1 Create `DESIGN.md` from your design references. [You + Claude]
- 6.2 FastAPI + WebSocket streaming the sim live; controls: inject burst, switch policy, toggles, speed, seed. [Carbon]
- 6.3 Frontend: live goodput, load vs capacity, 429 rate, status badge. [Carbon]
- 6.4 Findings page: four findings from `results/`, click a cell to replay it in the Lab. [DESIGN.md]

**Done:** the 60-second demo script in `MVP.md` works end to end.

---
**— One-week line. Stages 1–2 are a complete, presentable project. —**
---

## Stage 3 — Real-world validation (+2–3 days)

### Phase 7 — Real HTTP
**Status:** Done (E5 passed)
- 7.1 FastAPI mock provider (OpenAI format) reusing the provider logic, wall-clock time. [Carbon]
- 7.2 Load generator using the official OpenAI Python SDK (`base_url` → mock). [Carbon]
- 7.3 **E5:** sim vs real for 3–4 configs. Tolerance ±20%. [Carbon]
- 7.4 Optional **E6:** small Ollama model behind the limiter for real latency/tokens. *(Skipped — see D40)*

**Done:** E5 logged; decision on CLI claim level written in `DECISIONS.md`.

### Phase 8 — Gateway v0
**Status:** Done (merged to main)
- 8.1 OpenAI-compatible proxy reusing the policy classes. [Carbon]
- 8.2 **E7:** same burst with vs without gateway; overhead under normal load. [Carbon]

**Done:** E7 shows whether the gateway rescues stuck runs with ≤ 5% overhead.

---

## Stage 4 — Product (+2 days)

### Phase 9 — Gateway v1
**Status:** Done (merged to main)
- 9.1 Metastability detector: alert when the 429 rate and the retry share stay high; shed retries only if `auto_protect` is on. [Carbon]
- 9.2 Metrics endpoint (simple JSON). [Carbon]

### Phase 10 — `analyze` CLI + wrap-up
**Status:** Done (merged to main; 7.4 skipped per D40)
- 10.1 Config in → sweep → report: tipping point, recommended policy, assumptions. Claim level per E5. [Carbon]
- 10.2 README with results and limitations. [Carbon]
- 10.3 Final claim check across README and `EXPERIMENTS.md`. [Opus]

**Done:** gateway + CLI run on a fresh clone; README claims match the data.
