# Design

Readable first, striking second. The design must never get in the way of understanding the result.

## Principles
1. **One thing per view.** Each screen has one headline, one number, one figure. Everything else is one click away.
2. **Two disclosure levels, max.** Visible now, or behind one "Details" / "Setup" / "How we measured". Never deeper.
3. **Whitespace over boxes.** Group with space and hairline rules, not cards.
4. **Lemon means broken.** The accent appears only for failure: the burst, the stuck state, the "Inject burst" action.
5. **Specific over generic.** Real numbers from the engine, plain sentences, no marketing words.

## Color (locked)
Two strong bases + one pattern-breaking accent.

| Token | Light | Dark | Use |
|---|---|---|---|
| `--bg` | `#62A7EA` glacier | `#0C1B48` navy | Nav only |
| `--panel` | `#EAF3FC` | `#102457` | Reading surfaces, charts, controls |
| `--ink` | `#0C1B48` | `#CFE3F7` | Text, healthy lines |
| `--ink-muted` | `#2E4475` | `#8DB3DE` | Secondary text, baselines. Only on `--panel` |
| `--rule` | `#0C1B48` at 20% | `#CFE3F7` at 18% | Hairline dividers |
| `--accent` | `#F2EA1E` lemon | `#F2EA1E` lemon | Failure only |
| `--on-accent` | `#0C1B48` | `#0C1B48` | Text on lemon |

Rules:
- **Light mode:** lemon never as text or thin line on glacier or panel. The status word is always navy; lemon fills the goodput bar when the run is stuck. The bar has a 1 px `--ink-muted` outline, so the lemon stays visible on the panel.
- **Dark mode:** lemon text on navy allowed. The status word and the bar fill share one color: glacier (`--ink`), or lemon when stuck.
- `--ink-muted` only on `--panel`, never on `--bg`.
- No pure black or white. No gradients, glows, shadows or glass.
- Status is never color-only: the word (HEALTHY / DEGRADED / STUCK) carries the meaning.

## Typography
| Role | Font | Size | Notes |
|---|---|---|---|
| Status word | Anton | 64–104px | Uppercase. One per page. Scales with its column. |
| Section headline | Anton | 56–72px | Uppercase, short (≤ 5 words). |
| Hero number | Anton | 48–64px | Max one per view. |
| Body / UI | Archivo (normal width) | 16px / 1.6 | Sentence case. Tabular numbers. |
| Inputs line | Archivo | 15px | Lab only: policy, active toggles, last burst. |
| Small | Archivo | 14px | Notes, secondary values. |
| Label | Archivo Expanded (wdth 125) | 11–12px, tracking 0.16em, uppercase | Max ~3 per view. |

- Never use Anton for paragraphs, controls or tables.
- Line length for prose: max ~65 characters.

## Spacing and grid
- 8px base unit. Section padding 96–128px desktop, 48–64px mobile. The Lab is denser: 24px above the content, 48px below.
- Max width 1200px; prose blocks 640px.
- Asymmetric layouts welcome (wide main column + narrow side column). No rows of equal cards.

## Pages

### 1. Lab (home)
Two columns on `--panel`, no hero band.

**Left (2/3):**
1. Context sentence with a `How it works →` link.
2. Inputs line: current policy · active toggles · last burst. Read-only.
3. Playback bar (below).
4. Goodput chart, about 60% of the window height: baseline dashed, bursts as lemon bands, stuck periods as pale bands. Each kind of band is labeled once.
5. **Details**.

**Right (1/3), the verdict panel:**
1. Status: the word (`HEALTHY.` / `DEGRADED.` / `STUCK.`), an 8px goodput bar under it, then "NN% of normal". Same structure in every state, no background block. Bar width = rolling goodput / baseline, capped at 100%.
2. One hero number: goodput (tasks/s) with the baseline.
3. One caption: "Burst ended 43 s ago".
4. Policy select with a one-line note that says what the policy does.
5. `Inject burst` (lemon fill, the only filled button on the page) and **Setup**.

**Playback bar:** play/pause, step back, step forward, restart (same seed), elapsed time, step size (1 s / 5 s), speed (1× / 5× / 20×).
- Stepping back moves a cursor over recorded data; it never simulates again. Status, bar, number and Details show the values at the cursor, and the chart marks it with a vertical line.
- `Back to live` appears only while viewing the past.
- Inject burst, a policy change and a toggle return to live first, then apply.

Behind **Details** (a disclosure with a chevron, below the chart): 429 rate, retry amplification, wasted requests, time since burst end, whether the research definition of metastable is met, load-vs-capacity chart, last 5 events.
Behind **Setup** (side panel on desktop, bottom sheet on mobile): sustaining-effect toggles with a one-line note each, burst size and duration, seed, restart.

Policy and toggle notes must match `policies.py` and `provider.py`. Times are shown as mm:ss of simulated time.

### 2. Findings
One scrolling page, numbered `01 — 04`. Each finding is a full-width section:
- Section headline (Anton), one figure, one plain sentence, `Replay in lab →`.
- Methods and raw numbers behind **How we measured**.

| # | Headline (draft) | Figure | Source |
|---|---|---|---|
| 01 | RETRIES DON'T BREAK IT. | Isolation by sustaining effect | E3 |
| 02 | TWO SECONDS IS ENOUGH. | Tipping heatmap; hover = numbers, click = replay | E2 |
| 03 | WE CAN PREDICT IT. | Heatmap with both model boundaries drawn | E2b–E2d |
| 04 | A BUDGET FIXES IT. | Recovery time vs tasks shed per policy | E4 |

Headlines are drafts; final copy must match `EXPERIMENTS.md` exactly.

### 3. How it works
Editorial reading page: the feedback loop diagram (agents → provider → 429 → retries → quota), model assumptions, research basis with links, limitations. Prose on `--panel`, 640px column.

## Charts
- Recharts for line/bar charts; custom SVG grid for heatmaps.
- Max 2 series per chart plus baseline. Direct labels on lines; legends only if unavoidable.
- Axis text Archivo 12px `--ink-muted`. Light gridlines or none.
- Hover tooltips show exact values (on the goodput chart: time, goodput, status); nothing else on hover.

## Motion
Only three motions, all meaningful:
1. Status word change (≈200 ms crossfade).
2. Goodput bar width (≈200 ms).
3. Live chart drawing.
No fade-in-on-scroll, no stagger, no pulsing badges. Respect `prefers-reduced-motion`.

## Theme toggle
Light and dark swap the two bases (glacier ↔ navy); lemon stays. The toggle sits in the nav as a sun/moon switch with an accessible name and no visible text.

## Copy
- Plain, specific, numbers first: "Goodput 0.0 tasks/s, 42 s after the burst."
- Uppercase only inside Anton headlines. Everything else sentence case.
- Banned words: seamless, unlock, empower, leverage, revolutionary, simply, just.

## Banned (AI giveaways)
- Gradients, glow, glassmorphism, drop shadows
- Cards wrapping everything; rows of equal cards; icon-on-top feature cards
- Big-number strips of 4+ KPIs
- Emoji or decorative icons (icons are for controls only: playback, chevron, theme); pulsing/"live" badges
- Monospace eyebrow labels everywhere
- Fade-up-on-scroll animations
- Placeholder names or fake numbers

## Responsive
- Up to 900px: single column. Context → inputs → playback → chart → verdict panel → controls → Details. Setup becomes a bottom sheet on phones; Details stays inline.
- The status word scales down but stays the largest text.

## Accessibility
- Text contrast ≥ 4.5:1 in both themes.
- Visible focus states. All controls keyboard-reachable.
- Icon buttons have accessible names.
- Charts have a one-line text summary for screen readers.
