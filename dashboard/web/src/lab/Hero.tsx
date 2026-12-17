import type { ReactNode } from "react";
import { clock, percent, POLICIES, TOGGLES } from "./labels";
import type { Burst } from "./Setup";
import type { LiveEvent, LiveState, Settings, Status, Tick } from "./useLiveRun";

const STATUSES: Status[] = ["ready", "healthy", "degraded", "stuck"];

interface Props {
  state: LiveState;
  settings: Settings;
  /** What the next burst will be. */
  burst: Burst;
  /** The tick being viewed, and the events up to it. */
  tick: Tick;
  events: LiveEvent[];
  /** The chart. */
  children: ReactNode;
}

/** The band with the verdict and its evidence. */
export function Hero({ state, settings, burst, tick, events, children }: Props) {
  const { status, baseline, goodput_ratio: ratio } = tick;
  const { scheduled_switch: scheduled, replay } = settings;
  const note = burstNote(state, tick, events);

  return (
    <section className="hero" data-status={status} aria-label="Status">
      <div className="hero-head">
        <div>
          {/* All words are stacked, so a change can crossfade. */}
          <p className="status" aria-hidden="true">
            {STATUSES.map((word) => (
              <span key={word} data-word={word} data-shown={word === status}>
                {word}.
              </span>
            ))}
          </p>
          <p className="visually-hidden" role="status">{`Status: ${status}`}</p>
          <div
            className="goodput-bar"
            aria-hidden={status === "ready" || undefined}
            style={status === "ready" ? { visibility: "hidden" } : undefined}
          >
            <div style={{ transform: `scaleX(${Math.min(1, ratio)})` }} />
          </div>
          {/* Both numbers use the window of the status rule, so they always agree. */}
          <p className="readout" role={state.connection === "lost" ? "alert" : undefined}>
            {status === "ready" && state.connection !== "lost"
              ? `Baseline ${baseline.toFixed(1)} tasks/s, measured in a 2-minute warmup`
              : `${(ratio * baseline).toFixed(1)} tasks/s · ${percent(ratio)} of normal${note ? ` · ${note}` : ""}`}
          </p>
          {state.behind && (
            <p className="readout">
              {`Your device can't keep up at ${state.behind}x, try ${state.behind === 20 ? 5 : 1}x`}
            </p>
          )}
        </div>
        <ul className="context" aria-label="Current setup">
          <li>{POLICIES[settings.policy]}</li>
          {scheduled && (
            <li>
              {POLICIES[scheduled.policy]} from {clock(scheduled.t)}
            </li>
          )}
          <li>{activeEffects(settings.toggles)}</li>
          <li>
            Burst {percent(burst.fraction)} capacity · {burst.duration} s
          </li>
          {replay?.baseline_utilization !== undefined && (
            <li>
              Load {percent(replay.baseline_utilization)} · Max retries {replay.max_retries}
            </li>
          )}
          {replay && <li>Replay · Seed {settings.seed}</li>}
        </ul>
      </div>
      {children}
    </section>
  );
}

function activeEffects(toggles: Record<string, boolean>): string {
  const active = Object.keys(toggles).filter((name) => toggles[name]);
  if (active.length === 0) return "No sustaining effects";
  return `${active.map((name) => TOGGLES[name].short).join(", ")} on`;
}

function burstNote(state: LiveState, tick: Tick, events: LiveEvent[]): string | null {
  if (state.connection === "lost") return "connection lost, reload the page to start a new run";
  if (state.burstPending && state.mode !== "running") {
    return `burst starts when you press ${state.mode === "ready" ? "Start" : "Resume"}`;
  }
  if (state.mode === "finished" && state.viewIndex === null) return "run ended";

  if (!events.some((event) => event.type === "burst_start")) return null;
  if (tick.seconds_since_burst_end === null) return "burst in progress";
  return `burst ended ${tick.seconds_since_burst_end}\u00a0s ago`;
}
