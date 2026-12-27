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
- **Later exception:** E10, E10b and E10c probed the Groq and Gemini free tiers with at most 150 requests per run. No agent fleet runs against them.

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

### D9 — TPM set to 700,000 so both limits bind near baseline load
- **Replaced by D14:** the default is now 7,000,000.
- **Why:** if TPM is too high relative to RPM, context inflation can never push requests into token-limit exhaustion.
- **Rejected:** keeping TPM at 1,000,000 where RPM always dominates.

### D10 — Tasks have a deadline; late work counts as wasted
- **Why:** tasks past `task_deadline_s` are abandoned and counted failed while their in-flight calls still consume quota and count as wasted tokens (classic metastability ingredient, Bronson et al.).
- **Rejected:** unbounded task lifetimes where late completions still count as goodput.

### D11 — Rejections take `reject_latency_s`; no zero-time retries
- **Why:** prevents unrealistic zero-delay retry loops in the simulation; real 429 responses have network/server round-trip latency.
- **Rejected:** instantaneous (0 s) 429 responses.

### D12 — Arrival rate is derived from utilization, never set directly
- **Why:** keeps load anchored to provider capacity (`baseline_utilization * rpm_limit / 60 / calls_per_task`) so utilization experiments stay consistent.
- **Rejected:** an independent `task_arrival_rate` config field that can drift out of sync with `rpm_limit`.

### D13 — Output tokens not modeled in MVP
- **Why:** keeps the token-accounting model simple for Stage 1; input/context growth already captures workload amplification. (Limitation: real providers also count output tokens toward TPM.)
- **Rejected:** modeling separate input and output token distributions in MVP.

### D14 — 10x scale (6,000 RPM / 7,000,000 TPM) to reduce Poisson noise
- **Why:** at 1.6 tasks/s, a 10 s rolling window averages only 16 tasks so Poisson variance is large; 16 tasks/s (160 tasks per 10 s window) keeps baseline goodput smooth without changing utilization or per-request ratios.
- **Rejected:** keeping 600 RPM where rolling goodput fluctuates noisily around the 90% recovery threshold.

### D15 — Recovered = first crossing after burst end
- **Why:** defines recovery unambiguously as the first time after burst end that rolling 10 s goodput >= 90% of baseline; random noise can only make recovery look earlier, never fake metastability.
- **Rejected:** requiring sustained recovery over an additional window (adds another arbitrary parameter).

### D16 — Cooldown window reset option (`cooldown_resets_window`)
- **Why:** Two cooldown variants modeled; current one (`cooldown_resets_window=False`) may self-lock; to be resolved by diagnostics/audit.
- **Rejected:** hardcoding a single cooldown reset behavior before comparing both.

### D17 — Debt floor = one minute of quota
- **Why:** Unbounded debt was unrealistic; floor = one minute of quota (`-rpm_limit` and `-tpm_limit`).
- **Rejected:** unbounded negative bucket balances under `failed_costs_quota`.

### D18 — Rate-based cooldown trigger; window-reset removed
- **Why:** Absolute threshold didn't scale with 10x rates (fired at baseline); now rate-based (`429s / requests >= 0.5` with `min_requests >= 50` over 10 s). Window-reset option removed: no measured effect.
- **Rejected:** absolute 429 count threshold and `cooldown_resets_window` toggle.

### D19 — Independent RNG streams via `SeedSequence.spawn`
- **Why:** Common random numbers: every policy sees identical arrivals, so comparisons are fair.
- **Rejected:** sharing one RNG across task arrivals and policy randomness.

### D20 — `failed_costs_tokens` option
- **Why:** Unclear whether providers charge tokens for rejected requests; both variants tested.
- **Rejected:** assuming rejected requests always charge both RPM and TPM.

### D21 — Relapse check (`final_goodput_ratio` and `relapsed`)
- **Why:** First-crossing recovery can be fooled by a backlog-drain spike; relapse check added (`final_goodput_ratio = mean goodput over last 120 s / baseline`, `relapsed = recovered and final_goodput_ratio < 0.9`).
- **Rejected:** changing the `Recovered` definition mid-experiment.

### D22 — 1 s token bucket capacity limitation
- **Why:** Token buckets hold 1 s of capacity, stricter than real per-minute windows; may make metastability easier to reach. Limitation.
- **Note:** OpenAI's Help Center says per-minute limits may also be enforced over 1-second periods (https://help.openai.com/en/articles/5955598-api-rate-limits), so a 1 s bucket is a documented possibility, not only a modeling shortcut.
- **Rejected:** modeling 60 s bursty buckets in Stage 1/2 (kept 1 s smoothing for clean continuous rate limiting).

### D23 — Recovery check starts after rolling window clears; final state checked
- **Why:** Rolling window at the first check overlapped pre-burst seconds, so short bursts looked recovered; check now starts after the window clears (`burst_end_s + rolling_window_s`); final state also checked (`final_goodput_ratio < 0.5`).
- **Rejected:** checking `burst_end_s + 1` where the 10 s window still includes burst/pre-burst seconds.

### D24 — Per-run sweep JSONs are not committed
- **Why:** Per-run sweep JSONs are not committed (too large). Dashboard replay re-runs the simulation from the cell's config + seed, which is deterministic and gives identical results.
- **Rejected:** committing hundreds of MB of per-run sweep JSONs into git.

### D25 — Engine can be stepped and changed mid-run (`Simulation`)
- **Why:** the live dashboard needs chunked stepping, runtime bursts, policy swaps and toggle flips. `run_simulation` is now one `Simulation` advanced to the end, so batch and live use the same code and batch outputs are byte-identical.
- **Rules:** a switched-in policy starts with empty state and also governs tasks already in flight; quota debt survives turning `failed_costs_quota` off; a burst that overlaps another is rejected, so "burst end" is always one moment.
- **Rejected:** a separate live engine (would drift from the research); changing `policies.py`.

### D26 — How MVP definitions apply to a live run
- **Why:** MVP definitions describe a finished run; a live run needs a status every second.
- **Status (superseded by D28):** `degraded` from burst start until recovered (MVP definition), or when rolling goodput falls below 50% of baseline; `stuck` when still not recovered 300 s after burst end; otherwise `healthy`. A stuck run can become healthy again, e.g. after a policy switch. Batch `metastable` is unchanged.
- **Baseline:** 60 s before the burst. If those 60 s were not healthy, the previous baseline is kept, so a second burst during an outage is not compared with the outage.
- **Ratios:** 429 rate, amplification and wasted request share cover the last 10 s. 429 rate and wasted share divide by requests whose outcome was decided in the window, so they stay between 0 and 1. They are not comparable with the whole-run values in `EXPERIMENTS.md`.
- **Start:** warmup and the first baseline window (120 s) are sent at once, unpaced, so every burst has a valid baseline. Live runs last 1,200 s.
- **Rejected:** calling a run stuck before 300 s; making the viewer wait 120 s before the first burst.

### D27 — Frontend scaffold
- **Why:** React Router gives each page its own URL; `concurrently` starts the server and Vite with one command and stops both together. Vite proxies `/api` and `/ws`, so the server needs no CORS setup.
- **Version:** React Router 7, because version 8 needs a newer Node (22.22) than the one in use (22.20).
- **Theme:** follows the system setting until the viewer uses the toggle, then that choice is remembered.
- **Nav text uses `--ink`:** `--ink-muted` on the light `--bg` has a contrast of 3.7:1, below the 4.5:1 that `DESIGN.md` requires.
- **Rejected:** a UI kit (`DESIGN.md` defines its own look).

### D28 — Live status rule
- **Superseded by D33**, except `metastable_confirmed`.
- **Why:** waiting 300 s to say STUCK makes the demo slow and hides what the chart already shows. Replaces the status part of D26.
- **HEALTHY:** rolling 10 s goodput at or above 90% of baseline.
- **DEGRADED:** below 90%, during a burst or less than 30 s (simulated) after it ends.
- **STUCK:** below 50% of baseline for at least 30 s in a row, counted from burst end at the earliest.
- **Between the rules:** 50–90% more than 30 s after a burst is DEGRADED if the run has not been healthy since that burst.
- **Noise:** once a run is healthy and no burst is near, it stays HEALTHY until goodput falls below 50%. Without a burst, random arrivals alone put the rolling value below 90% for 7–16% of the time (4 seeds, 480 s each, lowest 74%), so the status would flicker.
- **`metastable_confirmed`:** separate flag, true when the research definition (not recovered within 300 s of burst end) is met. It stays true until the next burst or reset, and is shown only in Details.
- **Rejected:** showing STUCK and the research definition as the same thing.

### D29 — Live defaults
- **What:** `failed_costs_quota` on, `sdk_default` policy, burst preset 0.2 capacity for 10 s. Batch defaults in `Config` are unchanged.
- **Why:** matches OpenAI's documented behavior that failed requests count toward rate limits. With these settings the run stayed metastable in 11 of 11 seeds tried (42 and 1–10), so the first click shows the failure.
- **Source:** OpenAI Help Center, "Unsuccessful requests contribute to per-minute limits" (https://help.openai.com/en/articles/5955598-api-rate-limits).
- **Rejected:** all toggles off (the burst recovers by itself, so there is nothing to rescue).

### D30 — Lab page layout and chart
- **Why:** the headline, the number, the chart and "Inject burst" should all be visible at 1440×900 without scrolling.
- **Spacing:** Lab sections use 48 px vertical padding, less than the 96–128 px in `DESIGN.md`. The status headline goes down to 64 px, so "DEGRADED." fits a 320 px screen.
- **Time axis:** shows 300 s and grows by 300 s when a run fills it. The axis stays still between ticks, and the burst stays in view.
- **Reset:** the old run stays on screen until the new run's warmup has arrived, so the layout does not jump.
- **Rejected:** a sliding time window (everything moves all the time, and the burst scrolls out of view).

### D31 — Lab opens at 5× speed
- **Why:** ready for a demo: the default burst reaches STUCK in about 8 s instead of about 40 s at 1×.
- **How:** the server sets the speed and sends it in the `start` message, so the page always shows the real value. A reset keeps the chosen speed.
- **Rejected:** a second default in the web code (the two could drift apart).

### D32 — Lab layout: chart left, verdict right
- **Partly superseded by D34:** playback, glacier only in the nav, the light status panel, the context sentence and the policy notes.
- **Layout superseded by D35.**
- **Why:** review feedback. The full-width glacier band pushed the chart down, and the lemon block behind STUCK gave each status a different shape. Replaces the spacing part of D30; its time axis and reset rules stay.
- **Layout:** two columns above 900 px. Context, inputs line, playback bar, chart and Details on the left; status, number, policy and Inject burst on the right. Glacier is used for the nav only.
- **Status:** word, goodput bar and "NN% of normal" in every state. On the light panel the word stays navy, because lemon text there is unreadable. The bar has a thin outline for the same reason.
- **Playback:** stepping back moves a cursor over the ticks the browser already has, so the past is exactly what was shown. The server got two messages: `set_paused` and `step {seconds}`. A step advances a paused run by exactly 1 or 5 simulated seconds.
- **Playback details:** stepping back does not pause the run; Play or "Back to live" returns to the newest second. The cursor stops at 02:00, the first second with a baseline. A restarted run always plays. Speed moved from Setup to the playback bar, so there is one control for it.
- **Policy and toggle notes:** checked against `policies.py` and `provider.py`. The retry budget allows a retry up to and including 10%, so its note says "within 10%".
- **Rejected:** simulating again from an earlier time (slow, and a policy change during the run would have to be replayed too).

### D33 — One goodput ratio for the live status
- **Extended by D35:** the tasks/s number next to the status now uses the 30 s window too. The chart stays at 10 s.
- **Why:** the bar showed 10 s goodput while the status looked back 30 s, so the word and the number next to it could disagree.
- **Rule:** the bar, "NN% of normal" and the status all use `goodput_ratio`: goodput over the last 30 s / baseline. The hero number and the chart stay at 10 s, the window of the research metrics.
- **READY** at 00:00, **HEALTHY** until the first burst. Without a burst the ratio never fell below 84% (7 policies, 8 toggle combinations, 1200 s each), so this never hides a failure.
- **After a burst:** HEALTHY at or above 90%. STUCK below 50%, at least 30 s after burst end, so the window holds no burst seconds. DEGRADED otherwise.
- **Noise:** away from a burst, a healthy run stays HEALTHY down to 50%. Arrival noise alone puts the ratio below 90% for about 4% of the time. The page can therefore show HEALTHY next to 88%.
- **Unchanged:** `metastable_confirmed` and the recovery metrics still follow the research definition (10 s window).
- **Effect on D31:** the default burst still reaches STUCK 30 s after it ends, about 8 s at 5×.

### D34 — Playback state machine and verdict column
- **Partly superseded by D35:** the verdict column, the two-row playback bar and no lemon on buttons. The state machine is unchanged. **D36** replaces how steps run, the messages, and what is shown when.
- **Why:** review feedback. A reset played by itself, the clock started at 02:00, and the status was easy to miss. Replaces the playback and status parts of D32 and the reset rule of D30.
- **States:** the server owns ready, running, paused and finished, and creates no ticks outside running except for an explicit step. Viewing the past is only a cursor in the browser, because the server never needs to know about it.
- **Messages:** `play`, `pause` and `step {1, 5, 30}` replace `set_paused`. The server reports each change as `state`. `reset` always ends in ready.
- **Warmup:** runs inside the reset before the first message. `t = 0` on the wire is the end of the warmup, and the 20 minutes count from there.
- **Burst while waiting:** allowed. It starts with the first simulated second after Start, Resume or a step, and the caption says so.
- **Space:** a mouse click does not keep focus on a button, so Space stays start/pause after clicking. A button reached with Tab is pressed by Space as usual.
- **Verdict column:** the background is the state in both themes, so the status reads from across a room. Lemon left the buttons to keep one meaning.
- **Playback bar in two rows:** in one row, "Back to live" wrapped the bar and moved the chart under the pointer that had just clicked it.
- **Rejected:** simulating the past again (see D32); a playback state in the browser only (it could disagree with the server).

### D35 — Hero band with the chart inside
- **Why:** 6.3c split layout reverted: it weakened the poster composition; chart moved into the hero instead. The status and the line that proves it now read as one picture.
- **Layout:** full-width hero band (status word, context labels, goodput bar and line, goodput chart), then one control row and Details on the panel. Playback behavior and code are unchanged.
- **One window per line:** "15.9 tasks/s · 98% of normal" uses the 30 s goodput for both numbers. With 10 s for the first, the two could disagree next to each other. The chart stays at 10 s, as its title says.
- **Status colors** (light superseded by D36): light keeps the word navy, because lemon on glacier is 2.0:1. Dark turns the word lemon (13.1:1).
- **Contrast on glacier** (bar and hatching superseded by D36): lemon shapes get a navy edge (6.5:1). The baseline is ink at 65%, because 50% is 2.5:1; dark keeps 50% (4.1:1).
- **Lemon button:** `Inject burst` is filled lemon again, the only one. It causes the failure that lemon stands for.
- **Back to live** sits under the clock, so showing it does not move the chart or the row.
- **Status word size** is also limited by the window height, so the control row is visible at 1366 × 768.
- **Rejected:** the split layout with a verdict column (6.3b, 6.3c).

### D36 — Auto and manual playback, with the server as the only source of truth
- **Why:** pausing and resuming did not always work, and a chart could run ahead of the clock. All three reports had the same root: the browser and the server could show different things.
- **Cause 1, steps blocked everything:** a step of 30 s was one command that the server finished before it read the next one. With immediate retries a storm costs about 0.15 s per simulated second, so the clock kept moving for 4 to 5 s under a "Resume" button, and clicks waited in the queue. Now a step is a number of seconds left, and the server reads commands between any two seconds.
- **Cause 2, two times on one page:** while viewing the past, the clock showed the cursor but bands and lines were drawn to the live edge. Now everything ends at the clock.
- **Modes:** ready, running (auto), paused (manual), finished. Speed belongs to auto, step controls and viewing the past belong to manual. They share one slot.
- **Messages:** every message carries `mode` and `t`. Every command is answered with `state` (all settings) or `error`, also when there was nothing to do. `sync` only asks for the state.
- **Browser:** shows no setting before the server confirms it, and ignores a second from before a pause. Without an answer in 1 s it syncs; after 5 more it reports a lost connection.
- **Still local:** the viewing cursor and the selected step size. The server has no use for them.
- **End-to-end tests:** Playwright against the production preview, because these bugs only show with both sides running. New dev dependency `@playwright/test`.
- **Rejected:** cancelling a second that is being simulated (the engine has no safe point inside one, and the longest takes about 0.3 s); a faint line for the data after the cursor (it would again show more than the clock).
- **STUCK is lemon in both themes** (replaces the navy word of D35): the same color means the same thing everywhere. On glacier it is 2.0:1, below the 3:1 for large text. Accepted, because the line below gives the numbers in navy and the chart labels the stuck period.
- **Quieter hatching:** the stuck period covers most of the chart after a failure, so heavy stripes competed with the line. A strip along the top now marks its length, and a thin hatch its area.

### D37 — Live/batch parity, and a scheduled policy switch
- **Why:** the Lab is only evidence if it gives the same numbers as the research runs.
- **Tests:** `tests/test_live_parity.py` compares whole per-second series, not summaries: a burst and a policy swap during a live run against the batch engine, step sizes of 1, 5 and 30 s, pausing, and one E4b row against `results/E4b.csv`. Toggle flips have no batch option, so they are compared with the engine run in three long stretches.
- **Result:** every series is identical. Nothing in the live path had to change.
- **`policy_switch_at`:** `(time, new policy)`, off by default, and a process inside the engine. The live path calls `set_policy` between two steps instead, so the comparison covers two separate code paths. E4b now uses it, and `results/E4b.csv` and `E4c.csv` come out byte for byte the same.
- **The past in Finished:** viewing it was limited to Manual, but reading back is most useful at the end of a run. The step controls now show in Finished too, without simulating past 20:00.

### D38 — Findings page, and replays through the URL
- **Numbers:** `/api/findings` reads the CSV and JSON files in `results/` and counts stuck runs per cell. Each cell carries the config of one of its runs, so the page knows no experiment settings. Which runs belong together comes from the experiment scripts.
- **Replay in the URL:** `/?replay=<config>` opens the Lab, and the same text goes to `/ws/live`. Reload, the back button and a shared link work without storage. The server validates it and falls back to the default run with a message.
- **Waits in Ready:** the burst and the policy switch are loaded, but nothing runs before Start. Reset restores the whole replay, including settings changed since, because a replay with other settings is no longer that run.
- **Same verdict:** tests run the featured replays of 01 to 03 to the end of a batch run and compare the verdict with the engine. A mixed cell replays a run that did what most of its runs did.
- **Softer than the drafts:** "retries alone", "can be enough" and "the range", because no_retry never got stuck, 2 s is enough only for deep cuts at 80% load, and the models bracket the boundary without hitting it.
- **04 compares within a column:** E4 runs with all three effects and E4b with one, so the page says not to compare across.
- **Rejected:** recovery time vs tasks shed for 04 (says nothing about rescue); running the batch engine on click (the Lab already gives the same numbers, see D37).

### D39 — Real OpenAI SDK retry behavior (`openai` 3.71.0) vs `SdkDefault`
- **Inspected:** `openai/_constants.py` and `openai/_base_client.py` (`BaseClient._calculate_retry_timeout`).
- **Behavior:** `DEFAULT_MAX_RETRIES = 2`. On 429, if `Retry-After` is present and `0 < retry_after <= 120` (`MAX_RETRY_AFTER_DELAY`), it returns `retry_after` verbatim with no jitter. Otherwise it computes `min(0.5 * 2**nb_retries, 8.0)` s and multiplies by `1 - 0.25 * random()` (0–25% downward jitter).
- **Comparison with `SdkDefault`:** `SdkDefault` matches on `max_retries=2`, exact `Retry-After` honoring, and the `0.5 s` / `8.0 s` exponential bounds. One difference is the 0–25% downward jitter when `Retry-After` is absent. The other is the range: the SDK ignores a `Retry-After` of `0` and does not retry above `120 s`, while `SdkDefault` obeys any value. For values in between, when `Retry-After` is present (5 s in our mock), both wait the exact header value. `policies.py` is left unchanged.

### D40 — Skip E6 (local model) for now
- **Decision:** Skip optional E6 (Ollama local model behind the mock limiter) and move directly to Phase 8 (Gateway v0).
- **Why:** E5 already validates the simulation model against real HTTP + the official OpenAI SDK (`4/4` configs pass, `0.0%` median recovery difference).

### D41 — Official OpenAI SDK sends `X-Stainless-Retry-Count`
- **Inspected:** `openai/_base_client.py` (`BaseClient._build_headers`).
- **Behavior:** The SDK sets `X-Stainless-Retry-Count: str(retries_taken)` on every request (`"0"` on the first attempt, `"1"`, `"2"`, ... on retries).
- **Decision:** `gateway` uses `X-Stainless-Retry-Count` (> 0) to distinguish client retries from first attempts without requiring any client-side changes beyond `base_url`.

### D42 — Gateway subprocess isolation and pool/timeout settings
- **Root cause found:** In-process threads for mock, gateway, and load generator contended on the Python GIL, stalling request forwarding (`~28–33 req/s` for 1 s) and then flushing a `~99–132 req/s` wave into the mock's 1 s token bucket, triggering `429` collapse even with no burst (`passthrough` seeds 2 and 3 fell to `41.8%` and `15.7%` of direct goodput).
- **Fix:** Raise `gateway` `httpx.AsyncClient` pool limits (`max_connections=1000`, `max_keepalive_connections=500`, `keepalive_expiry=30.0`) with explicit `Timeout(connect=10.0, read=65.0, write=10.0, pool=10.0)`, run mock and gateway in separate single-worker `uvicorn` processes (`--workers 1 --timeout-keep-alive 60`) so shared policy state stays in-process without GIL contention.

### D43 — OpenAI SDK honors `x-should-retry: false`
- **Inspected:** `openai/_base_client.py` (`BaseClient._should_retry` and `_http_stop_reason`).
- **Behavior:** `_http_stop_reason` checks `response.headers.get("x-should-retry")` before status codes; `"false"` returns `"non_retryable"` even on HTTP `429`, so `_should_retry` returns `False` and the SDK stops retrying immediately.
- **Decision:** When `gateway` `retry_budget` sheds a client retry, it returns HTTP `429` with `"x-should-retry": "false"`; other forwarded responses keep their headers except where D52 says otherwise.

### D44 — E5 in-process mock caveat
- **Caveat:** E5 ran `realhttp.mock` in a background thread inside the load generator process (before D42 subprocess isolation).
- **Impact:** E5's results are not affected: baseline HTTP send rate hit `83.40 req/s` (`104.2%` of the `80.0 req/s` target, within 5%), and the independence check showed `4/4` configs matched sim verdicts (`3/3` per config) and median recovery times (`11.0 s`, `16.0 s`, `15.0 s`; `0.0%` diff) while `c2_sdk_off` seed 1 still differed from sim on `292/430` per-second goodput values (`max_abs_diff=8.0`, `mean_abs_diff=1.2581`).

### D45 — Gateway uses `httpx2==2.18.1`
- **Decision:** `gateway` uses `httpx2.AsyncClient` (`httpx2==2.18.1` pinned in `pyproject.toml`) instead of `httpx.AsyncClient`.
- **Why:** In our 50 s reproducer (`sdk_default`, `failed_costs_quota=True`, `0.2 × 10 s` burst), `gateway` with `httpx` stalled upstream connections during the post-burst retry wave (`299` completed, `2` failed, `req_in_flight=502`), whereas direct `realhttp -> mock` (`283` completed, `191` failed, `req_in_flight=2`) and `gateway` with `httpx2` (`283` completed, `190` failed, `req_in_flight=2`) did not stall. This is an observation of our setup, not a general claim about `httpx`.

### D46 — Split deployment: Cloudflare Pages + Render free tier
- **Frontend (Cloudflare Pages):** `dashboard/web` built with `npm run build` (`dist` output), `VITE_API_URL` for backend HTTP/WS URLs, `public/_redirects` (`/* /index.html 200`) for SPA routing, and build-time static JSON (`public/static/findings.json`, `cli-example.json`) so Findings and CLI load even when the backend sleeps.
- **Backend (Render free tier):** `render.yaml` (`plan: free`, `runtime: python`, `healthCheckPath: /health`). Render free web services support WebSockets (`wss://`), spin down after `15` minutes of inactivity (`~1` min cold start), and share `750` free instance hours/month per workspace. Per-visitor `/ws/live` sessions are isolated, capped at `MAX_SESSIONS` (default `5`), and closed after `10` min idle (`IDLE_TIMEOUT_S=600`).

### D47 — Featured Findings replay cases
- **01 (Isolation):** `policy="sdk_default"`, `failed_costs_quota=True`, `seed=1` ("Replay: SDK default with failed requests costing quota").
- **02 (Tipping):** `policy="sdk_default"`, `failed_costs_quota=True`, `burst_capacity_fraction=0.1`, `burst_duration_s=2.0`, `seed=1` ("Replay: 2 s burst at 10% capacity").
- **03 (Prediction):** `policy="sdk_default"`, `failed_costs_quota=True`, `baseline_utilization=0.7`, `max_retries=2`, `seed=1` ("Replay: 70% load, max retries 2").
- **04 (Policies):** `policy="sdk_default"`, `failed_costs_quota=True`, `policy_switch_at=[90, "retry_budget"]`, `seed=1` ("Replay: stuck on SDK default → switch to retry budget").

### D48 — Deployed site is fully static (Pyodide Web Worker)
- **Decision:** The deployed site runs the simulation inside a Pyodide Web Worker (`dashboard/web/src/lab/engine.worker.ts`) using engine files copied from `tippingpoint/` and `dashboard/server/live.py` at build time (`scripts/sync-engine.mjs`), `numpy` from jsDelivr Pyodide CDN, and the vendored `simpy-4.1.2` wheel in `public/wheels/`.
- **Impact:** The deployed site is 100% static (Cloudflare Pages only, no `VITE_API_URL`, no Render backend). `dashboard/server/` and its tests are kept as a parity reference and for the saved results. The Lab uses the browser engine everywhere, also in local dev.

### D49 — Rate-limiter accounting sensitivity audit (E9)
- **Why:** Reviewers asked whether our headline (2 s burst at 10% capacity tips `sdk_default` at 80% load) depends on the 1 s bucket with `-60 s` debt floor (`D17`, `D22`).
- **Decision:** Keep defaults unchanged (`limiter="bucket"`, `reject_cost="debit"`, `debt_floor_s=-60.0`) so existing E1–E8 results and parity stay bit-exact; expose `limiter`, `window_s`, `reject_cost`, `debt_floor_s`, and `admission_cap` as opt-in `Config` fields.
- **Finding:** The 2 s burst threshold is specific to `-60 s` carry-over debt (`floor0` recovers `15/15` at 2 s, `sliding_10s` tips `3/5` at 2 s), while `10 s` and `30 s` bursts still tip `floor0` (`5/5` on seeds `1..5`, `5/10` on seeds `11..20`) and `sliding_10s` (`5/5`); `sliding_60s` and `free` always recover (`sliding_1s_debit` is unstable at 80% baseline). Static `admission_control` caps (`50/35/25/10%`) yield `0/15` sustained recovery, whereas `25%` drain-and-release (`30 s` cap then off) rescues `4/5` runs (`0.98` goodput), reversing our earlier E4b "admission control can't rescue" claim (`50%` drain-and-release rescues `0/5`).

### D50 — Real provider probe (E10) maps Groq to `bucket_free`
- **Why:** Validate which E9 rate-limiter accounting model matches a real free-tier OpenAI-compatible API (`qwen/qwen3.8-27b` on Groq).
- **Finding:** Groq enforces a `~10`-request token bucket refilling at `1 token / 6 s` (`10 RPM`, `Retry-After: 6`), `8,000 TPM`, `100 RPD` (`14m24s` per request), and **does not debit quota on 429s** (`idle` `6.25 s` vs `hammer` `6.20 s`, `x-ratelimit-remaining-requests` unchanged on 429). This maps closest to `bucket_free` (with multi-second bucket capacity), confirming that `failed_costs_quota=True` is an OpenAI-documented policy rather than universal across providers.

### D51: Rejection debiting is the main property for collapse (E10)
- **Why:** Groq (`bucket_free`, `10 RPM`) does not debit quota on `429` rejections (Gemini kept accepting requests at a steady 2x its limit, E10c), whereas OpenAI documents that unsuccessful requests count toward per-minute limits (`D29`).
- **Decision:** Treat whether a provider debits rejected requests (`reject_cost="debit"` vs `"free"`) as the main property deciding how likely retry-driven metastability is, not the only one: key cooldown alone also caused collapse (E2 and E3); E9 shows `bucket_free` and `sliding_60s` never tip (`0/5`), while `debit` modes tip across 1 s buckets and 10 s sliding windows.
- **Limit of the Gemini result:** a limit that fully resets each minute would look the same even if it counted rejections. E10c shows that rejections do not keep the limit exhausted, not how Gemini counts them.

### D52: What the gateway changes in forwarded responses
- **Billing errors:** a 429 that can never succeed (for example `insufficient_quota`) gets `x-should-retry: false`, in both `passthrough` and `retry_budget`, so the SDK stops retrying it.
- **Jitter:** with `retry_after_jitter_s > 0`, `Retry-After` on upstream 429s is replaced by a jittered value.
- **Compression:** the gateway decodes the upstream body, so it drops `content-encoding`. It also does not forward the client's `accept-encoding`, which could name an encoding the gateway cannot decode. The cost is an uncompressed reply between gateway and client.
- Connection-level headers (`content-length`, `transfer-encoding`, `connection`) are dropped too. Everything else passes through.

### D53: Minimum retry allowance in the retry budget
- **Why:** 10% of recent requests is less than one retry below about 1 request/s, so a small app got no retries at all.
- **Decision:** `RetryBudget(min_retries=...)` always allows that many retries per 10 s window. The default is 0, so simulator results stay identical. The gateway uses 3.
- **Trade-off:** below about 3 requests/s, retries can exceed 10% of traffic, by at most 3 per window. At the E7d load (80 requests/s) the 10% share is about 80 retries per window, so the allowance only applies to the first 30 requests after a start or a policy switch.

### D54: The probe label follows the evidence on rejections
- **Why:** `classify_mode` ignored whether hammering delayed recovery, so the recorded Groq data was labeled `sliding_10s_debit` although its rejections are free.
- **Decision:** each idle/hammer pair gives a verdict. A 200 while hammering means rejections are free. Otherwise, the wait after hammering is compared with the idle wait: about `idle - hammer time` means free, about the full idle wait or longer means counted, split halfway. A pair whose hammer arm never hit the limit is skipped. The probe prints `inconclusive` if the pairs disagree, if fewer than two are usable, or if the idle waits alone differ by more than 3x.
- **The 3x rule and the skipped pairs** were added after seeing the E10b data, where the first version printed "no" on evidence that did not support it.
- **Also:** idle polling is now slower than the refill rate by default. Polling at the refill rate keeps a limiter that counts rejections exhausted, so the idle arm was not idle.
- **Limit:** with a sliding window, a short hammer may add too few rejections to delay recovery, so counted rejections can look free.

### D55: Gemini Lab preset uses the SDK fallback delays
- **Why:** Gemini sends no `Retry-After` (E10). The preset had `retry_after_s=0.0`, which `SdkDefault` obeys as an immediate retry.
- **Decision:** the preset uses `retry_after_s=None`, so the SDK fallback applies: 0.5 s, then 1 s. Only this preset changed, and only its parity data.
