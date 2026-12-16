# Design

Readable first, striking second. The design must never get in the way of understanding the result.

## Principles
1. **One thing per view.** Each screen has one headline, one number, one figure. Everything else is one click away.
2. **Two disclosure levels, max.** Visible now, or behind one "Details" / "Setup" / "How we measured". Never deeper.
3. **Whitespace over boxes.** Group with space and hairline rules, not cards.
4. **Lemon means broken.** The accent appears only for failure: the stuck verdict column, burst bands, stuck hatching and load above capacity. Never on a button fill, a selection or decoration.
5. **Specific over generic.** Real numbers from the engine, plain sentences, no marketing words.

## Color (locked)
Two strong bases + one pattern-breaking accent.

| Token | Light | Dark | Use |
|---|---|---|---|
| `--glacier` | `#62A7EA` | `#62A7EA` | Verdict column, unless stuck |
| `--bg` | `#62A7EA` glacier | `#0C1B48` navy | Nav only |
| `--panel` | `#EAF3FC` | `#102457` | Reading surfaces, charts, controls |
| `--ink` | `#0C1B48` | `#CFE3F7` | Text |
| `--strong` | `#0C1B48` navy | `#62A7EA` glacier | Chart line and cursor, main button, selected pill |
| `--on-strong` | `#EAF3FC` | `#0C1B48` | Text on `--strong` |
| `--ink-muted` | `#2E4475` | `#8DB3DE` | Secondary text, baselines. Only on `--panel` |
| `--rule` | `#0C1B48` at 20% | `#CFE3F7` at 18% | Hairline dividers |
| `--accent` | `#F2EA1E` lemon | `#F2EA1E` lemon | Failure only |
| `--on-accent` | `#0C1B48` | `#0C1B48` | All text in the verdict column (glacier and lemon) |

Rules:
- **The verdict column flips.** Its background is the state, the same in both themes: glacier for READY, HEALTHY and DEGRADED, lemon for STUCK. Everything on it is navy.
- **Inject burst** is the column inverted: a navy fill with text in the column color (glacier, or lemon when stuck). This is the only lemon text.
- Lemon is never a thin line on the light panel. Lemon areas need no outline, because a label, the line or the word says the same thing.
- `--ink-muted` only on `--panel`, never on `--bg`.
- No pure black or white. No gradients, glows, shadows or glass.
- Status is never color-only: the word (READY / HEALTHY / DEGRADED / STUCK) carries the meaning.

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
Two columns: a reading column on `--panel` and a verdict column in the state color.

**Left (2/3):**
1. Inputs line: current policy · active toggles · last burst. Read-only.
2. Playback bar (below).
3. Goodput chart, about 60% of the window height.
4. **Details**.

**Right (1/3), the verdict column:** full height, and its content stays in view while the page scrolls.
1. Status word: `READY.` / `HEALTHY.` / `DEGRADED.` / `STUCK.`
2. An 8px goodput bar (navy on navy at 15%), then "NN% of normal". The bar, the percentage and the status rule use the same 30 s goodput / baseline (D33). The bar stops at 100%.
3. One hero number: 10 s goodput (tasks/s) with the baseline.
4. One caption: "Burst ended 43 s ago".
5. Divider, then policy select, `Inject burst` and **Setup**.

**Playback bar.** First row: main button, step back, step forward, reset, clock, `Back to live`. Second row: step size (1 / 5 / 30 s) and speed (1× / 5× / 20×), the selected one as a filled pill.

| State | Main button | Meaning |
|---|---|---|
| Ready | Start | 00:00, waiting, empty chart |
| Running | Pause | The simulation advances |
| Paused | Resume | At the live edge |
| Viewing past | Resume | Paused, with a cursor behind live. `Back to live` is shown |
| Finished | Run again | 20:00, the run is over |

- **Reset** goes to Ready from any state, with the same seed and the current settings. It never starts the run. Run again = Reset + Start.
- **Step back** and a **click on a chart** move the cursor over recorded data; nothing is simulated again. Status, bar, number and Details show the values at the cursor.
- **Step forward** moves the cursor toward live. At live it advances the simulation by exactly one step.
- A step or a chart click pauses a running simulation first.
- Inject burst, a policy change and a toggle return to live first, then apply. They also work while paused.
- **Keys:** Space start/pause, ← / → step, R reset. Ignored while a field has focus or Setup is open.
- The 120 s warmup is never shown. The visible clock starts at 00:00 after it.

Behind **Details** (a disclosure with a chevron, below the chart): Rejected (429), Retry amplification, Wasted requests, Since burst ended, Research verdict (300 s), and the load chart. Labels only, values right-aligned.
Behind **Setup** (side panel on desktop, bottom sheet on mobile): sustaining-effect toggles with a one-line note each, burst size and duration, seed, reset.

Not on this page: an explanatory sentence, a link to How it works above the chart, policy notes, an event list.

Toggle notes must match `provider.py`. Times are shown as mm:ss of simulated time.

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

Lab time charts:
- The x axis starts at 00:00 with minute ticks, fewer when space is short. The y axis runs from 0 to 1.3× normal, and higher if the data needs it.
- Only two horizontal lines: 0 and the dashed baseline (or capacity). No vertical gridlines.
- Goodput line: `--strong`, 2.5px, with a thin panel-colored edge that keeps it readable on lemon. Load line: 1.5px, because it spikes every few seconds.
- Burst = solid lemon band. Stuck period = diagonal lemon hatching. Only the first of each is labeled.
- Events sit on the top edge as a small tick with a short label ("Burst", "→ Retry budget", "Cooldown"). A label that would overlap the one before is left out.
- Viewing the past draws a vertical `--strong` line at the cursor.
- Load chart: the area above capacity is lemon, the requests the provider can't serve.

## Motion
Only three motions, all meaningful:
1. Status change: word crossfade and column color (≈200 ms).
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
- Up to 900px: single column. Inputs → playback → chart → verdict column → Details. Setup becomes a bottom sheet on phones; Details stays inline.
- The status word scales down but stays the largest text.

## Accessibility
- Text contrast ≥ 4.5:1 in both themes.
- Visible focus states. All controls keyboard-reachable.
- Icon buttons have accessible names.
- Charts have a one-line text summary for screen readers.
