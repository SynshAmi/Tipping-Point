# Design

Readable first, striking second. The design must never get in the way of understanding the result.

## Principles
1. **One thing per view.** Each screen has one headline, one number, one figure. Everything else is one click away.
2. **Two disclosure levels, max.** Visible now, or behind one "Details" / "Setup" / "How we measured". Never deeper.
3. **Whitespace over boxes.** Group with space and hairline rules, not cards.
4. **Lemon means broken.** The accent marks failure: the stuck status, burst bands, stuck hatching and load above capacity. The one exception is `Inject burst`, the button that causes it and the only filled lemon button. Never on a selection or decoration.
5. **Specific over generic.** Real numbers from the engine, plain sentences, no marketing words.

## Color (locked)
Two strong bases + one pattern-breaking accent.

| Token | Light | Dark | Use |
|---|---|---|---|
| `--bg` | `#62A7EA` glacier | `#0C1B48` navy | Nav and hero band |
| `--panel` | `#EAF3FC` | `#102457` | Reading surfaces, controls, Details |
| `--ink` | `#0C1B48` | `#CFE3F7` | Text |
| `--strong` | `#0C1B48` navy | `#62A7EA` glacier | Chart line and cursor, main button, selected pill |
| `--on-strong` | `#EAF3FC` | `#0C1B48` | Text on `--strong` |
| `--ink-muted` | `#2E4475` | `#8DB3DE` | Secondary text, load chart axis and capacity line. Only on `--panel` |
| `--rule` | `#0C1B48` at 20% | `#CFE3F7` at 18% | Hairline dividers |
| `--accent` | `#F2EA1E` lemon | `#F2EA1E` lemon | Failure, and `Inject burst` |
| `--on-accent` | `#0C1B48` | `#0C1B48` | Text on lemon |

Rules:
- **Status colors.** In both themes the word and the bar are `--ink`, and plain lemon when STUCK. No outline, shadow or block. On glacier that is only 2.0:1, accepted for a word this large; the line below it says the same in navy text.
- The empty part of the goodput bar is `--ink` at 15%, without an outline.
- **The burst band on glacier has a navy edge**, because the two are only 2.0:1 apart. On navy it needs none.
- Lemon is never text in light mode, except STUCK, and never a thin line, except the stuck hatching.
- `--ink-muted` only on `--panel`, never on `--bg`.
- No pure black or white. No gradients, glows, shadows or glass.
- Status is never color-only: the word (READY / HEALTHY / DEGRADED / STUCK) carries the meaning.

## Typography
| Role | Font | Size | Notes |
|---|---|---|---|
| Status word | Anton | 64–160px | Uppercase. One per page. Scales with the window width and height, so the controls stay in view on a laptop. |
| Section headline | Anton | 56–72px | Uppercase, short (≤ 5 words). |
| Hero number | Anton | 48–64px | Max one per view. Not used on the Lab. |
| Nav wordmark | Anton | 22px | Uppercase, next to the logo badge. |
| Body / UI | Archivo (normal width) | 16px / 1.6 | Sentence case. Tabular numbers. |
| Context labels | Archivo Expanded (wdth 125) | 13px, weight 500, tracking 0.08em, uppercase | Lab hero only, `--ink`. |
| Small | Archivo | 14px | Notes, secondary values. |
| Label | Archivo Expanded (wdth 125) | 11–12px, tracking 0.16em, uppercase | Max ~3 per view. |

- Never use Anton for paragraphs, controls or tables.
- Line length for prose: max ~65 characters.

## Logo
- A lemon square with a bold navy T, tipped 14° to the left: a system at its tipping point. The same colors in both themes.
- The T is two rectangles, no font. Its margins to the four edges are equal after the rotation.
- Nav: 28px badge, 10px gap, wordmark in `--ink`. It links to the Lab.
- Browser tab and home screen: the badge alone (`public/icon.svg`, 32px and 180px PNG). `Logo.tsx` draws the same shape, so change both together.

## Spacing and grid
- 8px base unit. Section padding 96–128px desktop, 48–64px mobile. The Lab is denser: 24px above the status word, 48px below Details.
- Max width 1200px; prose blocks 640px.
- Asymmetric layouts welcome (wide main column + narrow side column). No rows of equal cards.

## Pages

### 1. Lab (home)
A full-width hero band on `--bg`, then the controls and Details on `--panel`. The verdict and its evidence are one composition.

**Hero band:**
1. Top left, the status word: `READY.` / `HEALTHY.` / `DEGRADED.` / `STUCK.`
2. Top right, three context labels: policy, active toggles, burst settings. Read-only. A replay adds its seed, its scheduled policy change, and its load and max retries when they vary.
3. Under the word, an 8px goodput bar and one line: "15.9 tasks/s · 98% of normal · burst ended 42 s ago". The last part appears after a burst. The bar, both numbers and the status rule use the same 30 s goodput (D33, D35). The bar stops at 100%.
4. The goodput chart, as wide as the content, 40% of the window height, directly on the band.

**Control row:** playback, policy select, `Inject burst`, **Setup**. One line on a desktop; it wraps on narrower windows.

**Details** follows.

**Playback:** main button, reset, clock, then one slot that holds either the speed (1× / 5× / 20×) or the step controls (back, forward, 1 / 5 / 30 s), the selected one as a filled pill. Controls that don't apply are hidden, not grayed out, and keep their space, so nothing moves. `Back to live` (`Back to end` in Finished) appears under the clock.

| Mode | Main button | Slot | Meaning |
|---|---|---|---|
| Ready | Start | Empty | 00:00, waiting, empty chart. Reset is inactive |
| Auto (running) | Pause | Speed | The simulation advances |
| Manual (paused) | Resume | Step | Stands still. Steps and viewing the past |
| Finished | Run again | Step | 20:00, the run is over. Viewing the past only |

- **The server owns the mode and the time** (D36). The browser sends commands and shows what comes back. A command without an answer for 1 s is followed by a request for the current state.
- **Reset** goes to Ready from any mode, with the same seed and the current settings. It never starts the run. Run again = Reset + Start.
- **Step back** and a **click on a chart** move the cursor over recorded data, in Manual and Finished; nothing is simulated again. The whole page shows that moment: status, bar, numbers, Details, and charts that end at the clock. The axes keep their length.
- **Step forward** moves the cursor toward live. At live it advances the simulation by exactly one step; in Finished it stops at the end. Any other playback command interrupts a step.
- Inject burst, a policy change and a toggle work in every mode except Finished, and return to live first.
- **Keys:** Space start/pause, ← / → step (Manual and Finished), R reset. Ignored while a field has focus or Setup is open.
- The 120 s warmup is never shown. The visible clock starts at 00:00 after it.

Behind **Details** (a disclosure with a chevron, below the controls): Rejected (429), Retry amplification, Wasted requests, Since burst ended, Research verdict (300 s), and the load chart. Labels only, values right-aligned.
Behind **Setup** (side panel on desktop, bottom sheet on mobile): sustaining-effect toggles with a one-line note each, burst size and duration, seed, reset.

Not on this page: an explanatory sentence, a link to How it works above the chart, policy notes, an event list.

Toggle notes must match `provider.py`. Times are shown as mm:ss of simulated time.

### 2. Findings
One scrolling page, numbered `01 — 04`. Each finding is a full-width section:
- Section headline (Anton) on a `--bg` band, then one figure next to one or two plain sentences and `Replay in lab →`. One column up to 1000px.
- Config, seeds and number of runs behind **How we measured**.

| # | Headline | Figure | Source |
|---|---|---|---|
| 01 | RETRIES ALONE DON'T BREAK IT. | Stuck runs per sustaining effect and policy | E3, E1 |
| 02 | TWO SECONDS CAN BE ENOUGH. | Heatmap: burst duration × capacity left | E2 |
| 03 | WE CAN PREDICT THE RANGE. | Heatmap: load × max retries, with both model boundaries | E2b–E2d |
| 04 | PREVENTING IS NOT RESCUING. | Stuck runs per policy: in place before the burst, or switched to while stuck | E4, E4b |

Copy must match `EXPERIMENTS.md`; `tests/test_findings.py` checks the claims against the data.

- Figures: `--strong` = recovered, lemon = stuck, with the steps in between for a share of runs. Tables also print the count ("3 of 5"), and a missing combination says "Not run".
- Every cell is a link that replays one of its runs. Hover or focus shows the numbers; arrow keys move between heatmap cells.
- Model boundaries: a pale line with a navy edge, solid for the simple formula and dashed for the fluid model.
- A replay opens the Lab in Ready and never starts by itself. Reset brings the replay back as it was loaded; the Lab link in the nav opens the default run.

### 3. How it works
Editorial reading page: the feedback loop diagram (agents → provider → 429 → retries → quota), model assumptions, research basis with links, limitations. Prose on `--panel`, 640px column.

## Charts
- Recharts for line/bar charts; custom SVG grid for heatmaps.
- Max 2 series per chart plus baseline. Direct labels on lines; legends only if unavoidable.
- Axis text Archivo 12px, `--ink` on the hero band and `--ink-muted` on `--panel`. Light gridlines or none.
- Hover tooltips show exact values (on the goodput chart: time, goodput, status); nothing else on hover.

Lab time charts:
- The x axis starts at 00:00 with minute ticks, fewer when space is short. The y axis runs from 0 to 1.3× normal, and higher if the data needs it.
- Only two horizontal lines: 0 and the dashed baseline (or capacity). No vertical gridlines.
- The dashed baseline in the hero is `--ink` at 65% in light and 50% in dark, the lightest that stays above 3:1.
- Goodput line: `--strong`, 2.5px, with a thin background-colored edge that keeps it readable on lemon. Load line: 1.5px, because it spikes every few seconds.
- Burst = solid lemon band. Stuck period = a solid 3px lemon strip along the top edge, over thin diagonal lemon hatching: 1px lines, 8px apart, at 35% in light and 25% in dark. No edges. The goodput line is always on top.
- Events sit on the top edge as a small tick with a short label ("Burst", "Stuck", "→ Retry budget", "Cooldown"), never inside a band. Only the first burst, stuck period and cooldown are labeled. A label that would overlap the one before is left out.
- Nothing is drawn past the clock: lines, bands and markers all end there. Viewing the past also draws a vertical `--strong` line at the cursor.
- Load chart: the area above capacity is lemon, the requests the provider can't serve.

## Motion
Only three motions, all meaningful:
1. Status change: word crossfade (≈200 ms).
2. Goodput bar width and color (≈200 ms).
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
- Up to 1000px: the context labels move under the goodput line. Order: hero → controls → Details. Setup becomes a bottom sheet on phones; Details stays inline.
- The status word scales down but stays the largest text.

## Accessibility
- Text contrast ≥ 4.5:1 in both themes.
- Visible focus states. All controls keyboard-reachable.
- Icon buttons have accessible names.
- Charts have a one-line text summary for screen readers.
