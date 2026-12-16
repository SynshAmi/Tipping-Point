import { percent } from "./labels";
import type { LiveEvent, LiveState, Status, Tick } from "./useLiveRun";

const STATUSES: Status[] = ["healthy", "degraded", "stuck"];

interface Props {
  state: LiveState;
  /** The tick being viewed, and the events up to it. */
  tick: Tick;
  events: LiveEvent[];
}

export function Verdict({ state, tick, events }: Props) {
  const { status, goodput, baseline } = tick;
  const ratio = baseline ? goodput / baseline : null;

  return (
    <section className="verdict" data-status={status} aria-label="Status">
      {/* All three words are stacked, so a change can crossfade. */}
      <p className="status" aria-hidden="true">
        {STATUSES.map((word) => (
          <span key={word} data-shown={word === status}>
            {word}.
          </span>
        ))}
      </p>
      <p className="visually-hidden" role="status">{`Status: ${status}`}</p>
      {ratio !== null && (
        <>
          <div className="goodput-bar">
            <div style={{ transform: `scaleX(${Math.min(1, ratio)})` }} />
          </div>
          <p className="bar-caption">{percent(ratio)} of normal</p>
        </>
      )}
      <p className="hero-number">
        <strong>{goodput.toFixed(1)}</strong>
        tasks/s{baseline !== null && `, baseline ${baseline.toFixed(1)}`}
      </p>
      <p className="caption" role={state.connection === "lost" ? "alert" : undefined}>
        {caption(state, tick, events)}
      </p>
    </section>
  );
}

function caption(state: LiveState, tick: Tick, events: LiveEvent[]): string {
  if (state.connection === "lost") {
    return "No connection to the simulation. Reload the page to start a new run.";
  }
  if (state.ended && state.viewIndex === null) return "Run ended. Restart it to inject another burst.";

  const burst = lastBurst(events);
  if (!burst) return "No burst yet";
  if (tick.seconds_since_burst_end === null) return "Burst in progress";
  return `Burst ended ${tick.seconds_since_burst_end} s ago`;
}

export function lastBurst(events: LiveEvent[]) {
  return events.findLast((event) => event.type === "burst_start");
}
