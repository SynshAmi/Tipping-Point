# Tipping Point

Research project: metastable failures in LLM-agent infrastructure,
simulated with SimPy. Stages 1 to 4 are done (simulator, experiments, dashboard,
real HTTP, gateway, CLI), and so are the later experiments E9 to E13.

## Read before any task
CODING_PRINCIPLES.md, MVP.md, IMPLEMENTATION_PLAN.md, DECISIONS.md,
EXPERIMENTS.md, and DESIGN.md (once it exists).

## Rules
- Follow CODING_PRINCIPLES.md strictly. Simple code, no bloat.
- Never change simulation logic, parameters or metric definitions in
  tippingpoint/ unless the task explicitly says so. The dashboard only
  uses the engine and reads results.
- Every number shown in the UI comes from the engine or from
  results/*.json / results/*.csv. Never hard-code numbers. The exceptions are
  the sample outputs in Cli.tsx and the validation sentences in analyze.py.
- Policies stay clock-agnostic (no time/simpy imports in policies.py).
- Do only the current sub-phase. Commit per sub-phase: "6.2: ...".
- Log design or architecture changes in DECISIONS.md.

## Commands (Windows, from repo root)
- Tests: .venv\Scripts\pytest.exe -q
- One run: .venv\Scripts\python.exe -m tippingpoint.run --policy sdk_default --out results/x.json
- Plot: .venv\Scripts\python.exe -m tippingpoint.plot results/x.json
- Dashboard setup (once): .venv\Scripts\python.exe -m pip install -e . ; npm --prefix dashboard/web install
- Dashboard (server + web): npm --prefix dashboard/web run dev, then open http://localhost:5173
- Dashboard, production build (smooth, for demos): npm --prefix dashboard/web start, then open http://localhost:4173
- Dashboard type check + build: npm --prefix dashboard/web run build
- Dashboard end-to-end tests: npm --prefix dashboard/web run e2e (once: cd dashboard/web ; npx playwright install chromium).
  Uses a production preview that is already open, so restart that after a server change and rebuild after a web change.

## Key results (for UI copy; source of truth is EXPERIMENTS.md)
- Retries alone never sustain failure; failed-requests-cost-quota is the
  dominant sustaining effect.
- Tipping boundary is bracketed: u*(1+r)>1 (conservative) vs fluid model
  (optimistic).
- Retry budget recovers 10/10 runs with zero shed tasks.
