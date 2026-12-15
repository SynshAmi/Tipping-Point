# Coding Principles

Read this before every task.

## General
- Simple, straightforward code. No clever tricks, no overcomplication.
- No bloat. Build only what the current sub-phase needs.
- Reuse existing code before writing new code.
- Comments only where the *why* isn't obvious from the code.
- No new dependency without a clear reason.
- No dead code, no commented-out code.
- Type hints on public functions.
- All tunable values live in one config, not scattered constants.

## Project rules (non-negotiable)
1. **Never hard-code, tune or special-case anything to produce a result.** Behavior must come only from the model rules in `MVP.md`.
2. **Must-pass checks** (see `MVP.md`) must pass before any phase counts as done.
3. **Stay in scope.** Build only the current sub-phase. Don't build ahead.
4. **Deterministic.** All randomness comes from one seeded RNG in the config.
5. **Policies are clock-agnostic.** Policy code never calls `time`, `asyncio` or SimPy directly. It receives the current time and returns a decision. The same policy class must later run inside the real gateway.
6. **Every experiment:** raw results go to `results/<ID>.json` (plots to `results/<ID>.png`), plus an entry in `EXPERIMENTS.md`.
7. **Every design change:** add an entry to `DECISIONS.md`. Don't change definitions in `MVP.md` without one.

## Stack
Python 3.11+, SimPy, NumPy, matplotlib, pytest. FastAPI from Stage 2.

## Git
- `main` holds working code.
- One branch per stage: `stage-1`, `stage-2`, ...
- One commit per sub-phase, message starts with its number: `2.1: provider rate limiter`.
- Merge to `main` when the stage's done-condition passes.
