# Decisions

Format: decision · why · rejected alternatives.

### D1 — Simulate with a virtual clock (SimPy)
- **Why:** sweeps run in minutes, results repeat exactly, no async timing bugs.
- **Rejected:** real-time asyncio over HTTP for everything (slow, flaky). Real HTTP is kept for validation in Stage 3.

### D2 — Policies are clock-agnostic
- **Why:** the same policy code runs in the simulation and in the real gateway, so the product can't drift from the research.
- **Rejected:** separate implementations for sim and gateway.

### D3 — No real LLM providers for experiments
- **Why:** can't control their rate limiting, results don't repeat, may break terms of service, costs money.
- **Rejected:** triggering 429s on OpenAI/Gemini. Mock rules follow their documented behavior instead.

### D4 — Metastable = not recovered within 300 s after burst end
- **Why:** fixed before experiments so the definition can't be bent to fit results.
- **Rejected:** deciding the threshold after seeing data.

### D5 — Build in 4 levels: base → experiments + demo → real validation + gateway → product
- **Why:** each level is usable on its own; Stages 1–2 alone are a complete project.
- **Rejected:** building the product first.

### D6 — Gateway and CLI must earn their claims
- **Why:** gateway kept only if it rescues stuck runs at ≤ 5% overhead; CLI predicts tipping points only if sim is within ±20% of real runs.
- **Rejected:** shipping product claims the data doesn't support.

### D7 — Study the client/gateway layer, not the serving layer
- **Why:** serving-layer metastability (prefix cache) is already covered by recent work and needs datacenter GPUs; our layer runs on a laptop.
- **Rejected:** GPU serving experiments.

### D8 — Formal CTMC model is optional
- **Why:** keeps the project simple; experiments alone answer the question.
- **Rejected:** making the math model a requirement.
