# Tipping Point

Retry storms can keep an LLM app stuck long after the provider recovers, especially when rejected requests still count against your rate limit. OpenAI says they do. Groq doesn't count them, and Gemini kept accepting requests even while we stayed over its limit. Check your provider, and test your app.

Live Lab: **https://tipping-point.pages.dev**

![Lab demo: Start, inject burst, stuck, switch to retry budget, healthy](docs/lab-demo.gif)

*Live Lab: inject a rate-limit burst, watch throughput stay near zero, and switch to a shared retry budget to recover.*

## What it is

- **Provider probe:** measures your real provider's rate-limit window, whether rejected requests count against your limit, and what retry headers it sends.
- **Chaos proxy:** runs a local OpenAI-compatible fake provider with rate-limit bursts and billing-cap faults so you can test your real app.
- **Gateway:** sits between your app and your provider to cap retries at a fixed share of traffic and stop retrying errors that can never succeed.

## What we found

- **Rejected requests that count are the main cause:** when they use up your limit, retries kept the system stuck in every isolation run. A key cooldown, where the provider locks your API key after too many rejections, can also keep it stuck. With neither, it recovered on its own.
- **Real free tiers differ from OpenAI's docs:** Groq's free tier does not count rejections against your limit, while OpenAI's docs say OpenAI does. Gemini's free tier kept accepting requests while we stayed at twice its limit for 3 minutes, in both runs. A limit that fully resets each minute would look the same, so this does not show how Gemini counts rejections.
- **Retries after capacity returns are the danger:** fixed retry delays synchronize waves that keep the system stuck; retries that give up early during a burst don't.
- **Stacked retries collapse; pacing and budgets hold:** adding your own retry loop on top of the SDK was the worst setup tested, while a paced queue and the gateway stayed healthy.
- **Shared retry budgets rescue stuck fleets:** the budget rescued every stuck run. Cutting traffic hard and then releasing the cap is one other way (4/5 runs). Jittered retry delays with load shedding, and a circuit breaker, also rescued 5/5.

Full tables, configs, and raw numbers are in [EXPERIMENTS.md](EXPERIMENTS.md).

![Findings heatmap](docs/findings-heatmap.png)

*Tipping-point heatmap: with rejections counting against quota, a 2 s drop to 10% capacity locks default SDK retries at 80% load.*

## Quick start

*(On Windows PowerShell, use `.venv\Scripts\python.exe` instead of `python` and `$env:VAR="..."` instead of `export VAR=...`.)*

### Install

```bash
git clone https://github.com/SynshAmi/Tipping-Point && cd Tipping-Point
python -m pip install -e .
```

### 1. Probe your provider

```bash
export GROQ_API_KEY="your-key"
tippingpoint probe \
  --base-url https://api.groq.com/openai/v1 \
  --model qwen/qwen3.8-27b \
  --key-env GROQ_API_KEY \
  --out results/probe.csv
```

### 2. Test your app with the chaos proxy

```bash
tippingpoint chaos \
  --mode openai-documented \
  --rpm 600 \
  --port 8080 \
  --fault burst --at 60 --duration 10 --depth 0.1
```

Point your OpenAI client at `http://localhost:8080/v1`, run your app, and check the verdict:

```bash
curl localhost:8080/report
```

### 3. Protect your app with the gateway

```bash
export GATEWAY_UPSTREAM_URL="http://127.0.0.1:8080"
python -m uvicorn gateway.app:app \
  --port 8002 \
  --workers 1
```

The gateway starts in `passthrough`, which forwards every request. It only steps in on billing errors that can never succeed, by telling the SDK not to retry them. Turn on the retry budget once it is running, and again after every restart:

```bash
curl -X POST http://127.0.0.1:8002/admin/policy -H "Content-Type: application/json" -d "{\"name\": \"retry_budget\"}"
```

In Windows PowerShell, use this instead:

```powershell
Invoke-RestMethod -Method Post http://127.0.0.1:8002/admin/policy -ContentType "application/json" -Body '{"name": "retry_budget"}'
```

Point your OpenAI client at `http://127.0.0.1:8002/v1` and check stats at `http://127.0.0.1:8002/admin/stats`.

### Dashboard (local dev)

```bash
npm --prefix dashboard/web install
npm --prefix dashboard/web run dev
```

## Limitations

- Most experiments use a discrete-event simulation and a local mock provider; real commercial APIs were probed only for rate-limit rules, not run under full agent fleets.
- Single provider only: no multi-provider routing or failover.
- Simulation models input/context tokens only, not output tokens.
- A 1 s token bucket is documented as possible by OpenAI, but is stricter than a 60 s sliding window.
- Normal-load gateway overhead was measured at 80% utilization and may differ closer to 100% load.
