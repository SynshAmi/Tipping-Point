import type { ReactNode } from "react";
import { percent } from "./labels";
import type { LiveEvent, LiveState, Status, Tick } from "./useLiveRun";

const STATUSES: Status[] = ["ready", "healthy", "degraded", "stuck"];

interface Props {
  state: LiveState;
  /** The tick being viewed, and the events up to it. */
  tick: Tick;
  events: LiveEvent[];
  /** The controls, below the divider. */
  children: ReactNode;
}

/** The right column. Its background is the state. */
export function Verdict({ state, tick, events, children }: Props) {
  const { status, goodput, baseline, goodput_ratio: ratio } = tick;

  return (
    <section className="verdict" data-status={status} aria-label="Status">
      <div className="verdict-content">
        <div className="verdict-readout">
          {/* All words are stacked, so a change can crossfade. */}
          <p className="status" aria-hidden="true">
            {STATUSES.map((word) => (
              <span key={word} data-shown={word === status}>
                {word}.
              </span>
            ))}
          </p>
          <p className="visually-hidden" role="status">{`Status: ${status}`}</p>
          <div className="goodput-bar">
            <div style={{ transform: `scaleX(${Math.min(1, ratio)})` }} />
          </div>
          <p className="bar-caption">{percent(ratio)} of normal</p>
          <p className="hero-number">
            <strong>{goodput.toFixed(1)}</strong>
            tasks/s, baseline {baseline.toFixed(1)}
          </p>
          <p className="caption" role={state.connection === "lost" ? "alert" : undefined}>
            {caption(state, tick, events)}
          </p>
        </div>
        {children}
      </div>
    </section>
  );
}

function caption(state: LiveState, tick: Tick, events: LiveEvent[]): string {
  if (state.connection === "lost") {
    return "No connection to the simulation. Reload the page to start a new run.";
  }
  if (state.burstRequested && state.phase !== "running") {
    return `Burst starts when you press ${state.phase === "ready" ? "Start" : "Resume"}`;
  }
  if (state.phase === "finished" && state.viewIndex === null) return "Run ended";

  if (!lastBurst(events)) return "No burst yet";
  if (tick.seconds_since_burst_end === null) return "Burst in progress";
  return `Burst ended ${tick.seconds_since_burst_end} s ago`;
}

export function lastBurst(events: LiveEvent[]) {
  return events.findLast((event) => event.type === "burst_start");
}
