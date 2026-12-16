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
| `--bg` | `#62A7EA` glacier | `#0C1B48` navy | Nav and hero band |
| `--panel` | `#EAF3FC` | `#102457` | Reading surfaces, charts, controls |
| `--ink` | `#0C1B48` | `#CFE3F7` | Text, healthy lines |
| `--ink-muted` | `#2E4475` | `#8DB3DE` | Secondary text, baselines. Only on `--panel` |
| `--rule` | `#0C1B48` at 20% | `#CFE3F7` at 18% | Hairline dividers |
| `--accent` | `#F2EA1E` lemon | `#F2EA1E` lemon | Failure only |
| `--on-accent` | `#0C1B48` | `#0C1B48` | Text on lemon |

Rules:
- **Light mode:** lemon never as text or thin line on glacier or panel. Failure text = navy on a lemon fill block (highlighter).
- **Dark mode:** lemon text on navy allowed.
- `--ink-muted` only on `--panel`, never on `--bg`.
- No pure black or white. No gradients, glows, shadows or glass.
- Status is never color-only: the word (HEALTHY / DEGRADED / STUCK) carries the meaning.

## Typography
| Role | Font | Size | Notes |
|---|---|---|---|
| Status headline | Anton | 96–160px | Uppercase. One per page. |
| Section headline | Anton | 56–72px | Uppercase, short (≤ 5 words). |
| Hero number | Anton | 48–64px | Max one per view. |
| Body / UI | Archivo (normal width) | 16px / 1.6 | Sentence case. Tabular numbers. |
| Small | Archivo | 14px | Captions, secondary values. |
| Label | Archivo Expanded (wdth 125) | 11–12px, tracking 0.16em, uppercase | Max ~3 per view. |

- Never use Anton for paragraphs, controls or tables.
- Line length for prose: max ~65 characters.

## Spacing and grid
- 8px base unit. Section padding 96–128px desktop, 48–64px mobile.
- Max width 1200px; prose blocks 640px.
- Asymmetric layouts welcome (wide main column + narrow side column). No rows of equal cards.

## Pages

### 1. Lab (home)
Visible immediately, nothing else:
1. Status headline: `HEALTHY.` (ink) → `DEGRADED.` → `STUCK.` (failure text, see Color), with one caption below ("Burst ended 42 s ago").
2. One hero number: goodput (tasks/s) vs baseline.
3. One chart: goodput over time, baseline dashed, burst window as a lemon band, stuck period marked.
4. Two controls: policy select and the `Inject burst` button (lemon fill, the only filled button on the page).

Behind **Details** (expands below the chart): 429 rate, retry amplification, wasted requests, time since burst end, whether the research definition of metastable is met, load-vs-capacity chart, last 5 events.
Behind **Setup** (side panel on desktop, bottom sheet on mobile): sustaining-effect toggles, burst size and duration, speed (1×/5×/20×), seed, reset.

A narrow side column next to the headline shows current context in labels: policy, active toggles, burst. Read-only.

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
- Hover tooltips show exact values; nothing else on hover.

## Motion
Only two motions, both meaningful:
1. Status headline change (≈200 ms crossfade).
2. Live chart drawing.
No fade-in-on-scroll, no stagger, no pulsing badges. Respect `prefers-reduced-motion`.

## Theme toggle
Light and dark swap the two bases (glacier ↔ navy); lemon stays. Toggle sits in the nav as a small text control, not an icon-only button.

## Copy
- Plain, specific, numbers first: "Goodput 0.0 tasks/s, 42 s after the burst."
- Uppercase only inside Anton headlines. Everything else sentence case.
- Banned words: seamless, unlock, empower, leverage, revolutionary, simply, just.

## Banned (AI giveaways)
- Gradients, glow, glassmorphism, drop shadows
- Cards wrapping everything; rows of equal cards; icon-on-top feature cards
- Big-number strips of 4+ KPIs
- Emoji or decorative icons; pulsing/"live" badges
- Monospace eyebrow labels everywhere
- Fade-up-on-scroll animations
- Placeholder names or fake numbers

## Responsive
- Mobile: single column. Headline → number → chart → Inject burst. Setup becomes a bottom sheet; Details stays inline.
- Status headline scales down but stays the largest element.

## Accessibility
- Text contrast ≥ 4.5:1 in both themes.
- Visible focus states. All controls keyboard-reachable.
- Charts have a one-line text summary for screen readers.
