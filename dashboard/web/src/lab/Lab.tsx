import { type ReactNode, useRef, useState } from "react";
import { Details } from "./Details";
import { percent, POLICIES, TOGGLES } from "./labels";
import { type Burst, Setup } from "./Setup";
import { type Period, TimeChart } from "./TimeChart";
import {
  type LiveEvent,
  type LiveState,
  type Status,
  type Tick,
  useLiveRun,
} from "./useLiveRun";
import "./lab.css";

const STATUSES: Status[] = ["healthy", "degraded", "stuck"];

export function Lab() {
  const { state, send } = useLiveRun();
  const [customBurst, setCustomBurst] = useState<Burst | null>(null);
  const [detailsOpen, setDetailsOpen] = useState(false);
  const setup = useRef<HTMLDialogElement>(null);

  const { settings, ticks, events } = state;
  const tick = ticks.at(-1);

  if (!settings || !tick) {
    return (
      <>
        <Hero state={state} />
        <div className="lab-panel" />
      </>
    );
  }

  const burst = customBurst ?? {
    fraction: settings.burst_fraction,
    duration: settings.burst_duration_s,
  };
  const bursts = burstPeriods(events, tick.t + 1);
  const stuck = stuckPeriods(ticks);
  const canInject =
    state.connection === "open" &&
    !state.ended &&
    !state.burstRequested &&
    !isBurstActive(state);

  return (
    <>
      <Hero state={state}>
        <ul className="context" aria-label="Current setup">
          <li>{POLICIES[settings.policy]}</li>
          <li>{activeEffects(settings.toggles)}</li>
          <li>
            Burst: {percent(burst.fraction)} capacity{" "}
            <span className="nowrap">for {burst.duration} s</span>
          </li>
        </ul>
      </Hero>

      <section className="lab-panel" aria-label="Live run">
        <div className="lab-grid">
          <div>
            <p className="hero-number">
              <strong>{tick.goodput.toFixed(1)}</strong>
              tasks/s{tick.baseline !== null && `, baseline ${tick.baseline.toFixed(1)}`}
            </p>
            <TimeChart
              title={`Goodput: completed tasks per second, ${settings.rolling_window_s} s average`}
              summary={goodputSummary(tick, bursts.length, stuck.length)}
              points={ticks.map((t) => ({
                time: t.t + 1,
                value: t.goodput,
                reference: t.baseline,
              }))}
              startTime={settings.warmup_s}
              bursts={bursts}
              stuck={stuck}
              referenceName="Baseline"
              axisStep={10}
              format={(value) => `${value.toFixed(1)} tasks/s`}
            />
          </div>

          <div className="controls">
            <label htmlFor="policy">Retry policy</label>
            <select
              id="policy"
              value={settings.policy}
              onChange={(e) => send({ type: "set_policy", name: e.target.value })}
            >
              {Object.entries(POLICIES).map(([name, label]) => (
                <option key={name} value={name}>
                  {label}
                </option>
              ))}
            </select>
            {/* Not `disabled`, which would drop keyboard focus during a burst. */}
            <button
              type="button"
              className="inject"
              aria-disabled={!canInject}
              onClick={() => canInject && send({ type: "inject_burst", ...burst })}
            >
              Inject burst
            </button>
            <button
              type="button"
              className="text-button"
              onClick={() => setup.current?.showModal()}
            >
              Setup
            </button>
            {state.error && <p role="alert">{state.error}</p>}
          </div>
        </div>

        <div className="lab-grid details">
          <button
            type="button"
            className="text-button"
            aria-expanded={detailsOpen}
            onClick={() => setDetailsOpen(!detailsOpen)}
          >
            Details
          </button>
          {detailsOpen && (
            <Details
              settings={settings}
              ticks={ticks}
              events={events}
              bursts={bursts}
              stuck={stuck}
            />
          )}
        </div>
      </section>

      <Setup
        dialog={setup}
        settings={settings}
        speed={state.speed}
        burst={burst}
        onBurstChange={setCustomBurst}
        send={send}
      />
    </>
  );
}

function Hero({ state, children }: { state: LiveState; children?: ReactNode }) {
  return (
    <section className="lab-hero">
      <title>Lab · Tipping point</title>
      <div className="lab-grid">
        <div>
          <StatusHeadline status={state.ticks.at(-1)?.status} />
          <p className="caption" role={state.connection === "lost" ? "alert" : undefined}>
            {caption(state)}
          </p>
        </div>
        {children}
      </div>
    </section>
  );
}

/** All three words are stacked, so a change can crossfade. */
function StatusHeadline({ status }: { status: Status | undefined }) {
  return (
    <>
      <h1 className="status">
        {STATUSES.map((word) => (
          <span
            key={word}
            className={word === "stuck" ? "failure" : undefined}
            data-shown={word === status}
          >
            {word}.
          </span>
        ))}
      </h1>
      <p className="visually-hidden" role="status">
        {status && `Status: ${status}`}
      </p>
    </>
  );
}

function caption(state: LiveState): string {
  if (state.connection === "lost") {
    return "No connection to the simulation. Reload the page to start a new run.";
  }
  const tick = state.ticks.at(-1);
  if (!state.settings || !tick) return "Connecting to the simulation";
  if (state.ended) return `Run ended after ${state.settings.duration_s} s. Reset it in Setup.`;

  const burst = lastBurst(state.events);
  if (!burst) return "No burst yet";
  if (isBurstActive(state)) {
    return `Burst in progress: ${percent(burst.fraction)} capacity for ${burst.duration_s} s`;
  }
  return `Burst ended ${tick.seconds_since_burst_end} s ago`;
}

function lastBurst(events: LiveEvent[]) {
  return events.findLast((event) => event.type === "burst_start");
}

function isBurstActive({ ticks, events }: LiveState): boolean {
  return lastBurst(events) !== undefined && ticks.at(-1)?.seconds_since_burst_end === null;
}

function activeEffects(toggles: Record<string, boolean>): string {
  const active = Object.keys(toggles).filter((name) => toggles[name]);
  return active.map((name) => TOGGLES[name].name).join(", ") || "No sustaining effects";
}

function burstPeriods(events: LiveEvent[], now: number): Period[] {
  return events
    .filter((event) => event.type === "burst_start")
    .map((event) => [event.t, Math.min(now, event.t + event.duration_s)]);
}

function stuckPeriods(ticks: Tick[]): Period[] {
  const periods: Period[] = [];
  for (const { t, status } of ticks) {
    if (status !== "stuck") continue;
    const current = periods.at(-1);
    if (current?.[1] === t) current[1] = t + 1;
    else periods.push([t, t + 1]);
  }
  return periods;
}

function goodputSummary(tick: Tick, bursts: number, stuck: number): string {
  const baseline = tick.baseline === null ? "" : `, baseline ${tick.baseline.toFixed(1)}`;
  return (
    `Goodput is ${tick.goodput.toFixed(1)} tasks per second${baseline}, ` +
    `at ${tick.t + 1} simulated seconds. Bursts: ${bursts}. Stuck periods: ${stuck}.`
  );
}
