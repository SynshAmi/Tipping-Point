import { useRef, useState } from "react";
import { Link } from "react-router";
import { Icon } from "../Icon";
import { Details } from "./Details";
import { percent, POLICIES, TOGGLES } from "./labels";
import { Playback } from "./Playback";
import { type Burst, Setup } from "./Setup";
import { type Period, TimeChart } from "./TimeChart";
import { type LiveEvent, type Settings, type Tick, useLiveRun } from "./useLiveRun";
import { lastBurst, Verdict } from "./Verdict";
import "./lab.css";

export function Lab() {
  const { state, send, view } = useLiveRun();
  const [customBurst, setCustomBurst] = useState<Burst | null>(null);
  const [detailsOpen, setDetailsOpen] = useState(false);
  const setup = useRef<HTMLDialogElement>(null);

  const { settings, ticks, viewIndex } = state;
  const liveTick = ticks.at(-1);

  if (!settings || !liveTick) {
    return (
      <div className="lab">
        <div className="lab-grid">
          <div>
            <Intro />
            <p role={state.connection === "lost" ? "alert" : undefined}>
              {state.connection === "lost"
                ? "No connection to the simulation. Reload the page to try again."
                : "Connecting to the simulation"}
            </p>
          </div>
        </div>
      </div>
    );
  }

  const tick = viewIndex === null ? liveTick : ticks[viewIndex];
  const liveEvents = eventsUpTo(ticks, liveTick);
  const events = eventsUpTo(ticks, tick);
  const burst = customBurst ?? {
    fraction: settings.burst_fraction,
    duration: settings.burst_duration_s,
  };
  const bursts = burstPeriods(liveEvents, liveTick.t + 1);
  const stuck = stuckPeriods(ticks);
  const viewedTime = viewIndex === null ? null : tick.t + 1;
  const burstActive = bursts.length > 0 && liveTick.seconds_since_burst_end === null;
  const canInject =
    state.connection === "open" && !state.ended && !state.burstRequested && !burstActive;
  const policy = POLICIES[settings.policy];

  return (
    <div className="lab">
      <div className="lab-grid">
        <div>
          <Intro />
          <p className="inputs">{inputs(settings, liveEvents)}</p>
          <Playback state={state} settings={settings} tick={tick} send={send} view={view} />
          <div className="main-chart">
            <TimeChart
              title={`Goodput: completed tasks per second, ${settings.rolling_window_s} s average`}
              summary={goodputSummary(tick, bursts.length, stuck.length)}
              points={ticks.map((t) => ({
                time: t.t + 1,
                value: t.goodput,
                reference: t.baseline,
                status: t.status,
              }))}
              startTime={settings.warmup_s}
              viewedTime={viewedTime}
              bursts={bursts}
              stuck={stuck}
              referenceName="Baseline"
              axisStep={10}
              format={(value) => `${value.toFixed(1)} tasks/s`}
            />
          </div>
        </div>

        <div className="side">
          <Verdict state={state} tick={tick} events={events} />
          <div className="controls">
            <label htmlFor="policy">Retry policy</label>
            <select
              id="policy"
              aria-describedby="policy-note"
              value={settings.policy}
              onChange={(e) => send({ type: "set_policy", name: e.target.value })}
            >
              {Object.entries(POLICIES).map(([name, { label }]) => (
                <option key={name} value={name}>
                  {label}
                </option>
              ))}
            </select>
            <p id="policy-note" className="policy-note">
              {policy.note}
            </p>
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

        <div className="details">
          <button
            type="button"
            className="disclosure"
            aria-expanded={detailsOpen}
            onClick={() => setDetailsOpen(!detailsOpen)}
          >
            Details
            <Icon name={detailsOpen ? "chevronUp" : "chevronDown"} />
          </button>
          {detailsOpen && (
            <Details
              settings={settings}
              ticks={ticks}
              tick={tick}
              viewedTime={viewedTime}
              events={events}
              bursts={bursts}
              stuck={stuck}
            />
          )}
        </div>
      </div>

      <Setup
        dialog={setup}
        settings={settings}
        burst={burst}
        onBurstChange={setCustomBurst}
        send={send}
      />
    </div>
  );
}

function Intro() {
  return (
    <>
      <title>Lab · Tipping point</title>
      <h1 className="visually-hidden">Lab</h1>
      <p className="intro">
        A simulated fleet of AI agents calls a rate-limited LLM API. Inject a short outage and
        watch whether it recovers.{" "}
        <Link className="nowrap" to="/how-it-works">
          How it works →
        </Link>
      </p>
    </>
  );
}

/** What the run is fed: policy, active toggles, last burst. */
function inputs(settings: Settings, events: LiveEvent[]): string {
  const effects = Object.keys(settings.toggles)
    .filter((name) => settings.toggles[name])
    .map((name) => TOGGLES[name].name);
  const burst = lastBurst(events);
  return [
    POLICIES[settings.policy].label,
    ...(effects.length > 0 ? effects : ["No sustaining effects"]),
    burst
      ? `Last burst: ${percent(burst.fraction)} capacity for ${burst.duration_s} s`
      : "No burst yet",
  ].join("\u00a0· ");
}

function eventsUpTo(ticks: Tick[], tick: Tick): LiveEvent[] {
  return ticks.slice(0, tick.t + 1).flatMap((t) => t.events);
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
