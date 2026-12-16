import { type MouseEvent, useRef, useState } from "react";
import { Icon } from "../Icon";
import { Details } from "./Details";
import { percent, POLICIES, TOGGLES } from "./labels";
import { Playback } from "./Playback";
import { type Burst, Setup } from "./Setup";
import { type Marker, type Period, TimeChart } from "./TimeChart";
import {
  type LiveEvent,
  type LiveState,
  type Send,
  type Settings,
  type Tick,
  useLiveRun,
} from "./useLiveRun";
import { usePlayback } from "./usePlayback";
import { lastBurst, Verdict } from "./Verdict";
import "./lab.css";

export function Lab() {
  const { state, send, view } = useLiveRun();

  return (
    <div className="lab" onMouseDown={keepKeysGlobal}>
      <title>Lab · Tipping point</title>
      {state.settings ? (
        <LiveLab state={state} settings={state.settings} send={send} view={view} />
      ) : (
        <>
          <div className="lab-main">
            <h1 className="visually-hidden">Lab</h1>
            <p role={state.connection === "lost" ? "alert" : undefined}>
              {state.connection === "lost"
                ? "No connection to the simulation. Reload the page to try again."
                : "Connecting to the simulation"}
            </p>
          </div>
          <div className="verdict" />
        </>
      )}
    </div>
  );
}

/** A click would focus the button, and Space would then press it instead of play/pause. */
function keepKeysGlobal(event: MouseEvent) {
  if (!(event.target as Element).closest(".lab > :not(dialog) button")) return;
  event.preventDefault();
  (document.activeElement as HTMLElement | null)?.blur();
}

interface Props {
  state: LiveState;
  settings: Settings;
  send: Send;
  view: (index: number | null) => void;
}

function LiveLab({ state, settings, send, view }: Props) {
  const [customBurst, setCustomBurst] = useState<Burst | null>(null);
  const [detailsOpen, setDetailsOpen] = useState(false);
  const setup = useRef<HTMLDialogElement>(null);
  const playback = usePlayback(state, settings, send, view);

  const { ticks, viewIndex } = state;
  const liveTick = ticks[ticks.length - 1];
  const tick = viewIndex === null ? liveTick : ticks[viewIndex];
  const liveEvents = eventsIn(ticks);
  const burst = customBurst ?? {
    fraction: settings.burst_fraction,
    duration: settings.burst_duration_s,
  };
  const bursts = burstPeriods(liveEvents, liveTick.t);
  const stuck = stuckPeriods(ticks);
  const markers = eventMarkers(liveEvents);
  const burstActive = bursts.length > 0 && liveTick.seconds_since_burst_end === null;
  const canInject =
    state.connection === "open" &&
    state.phase !== "finished" &&
    !state.burstRequested &&
    !burstActive;

  return (
    <>
      <div className="lab-main">
        <h1 className="visually-hidden">Lab</h1>
        <p className="inputs">{inputs(settings, liveEvents)}</p>
        <Playback
          state={state}
          settings={settings}
          tick={tick}
          playback={playback}
          send={send}
          view={view}
        />
        <div className="main-chart">
          <TimeChart
            title={`Goodput: completed tasks per second, ${settings.rolling_window_s} s average`}
            summary={goodputSummary(tick, bursts.length, stuck.length)}
            points={ticks.map((t) => ({
              time: t.t,
              value: t.goodput,
              reference: t.baseline,
              status: t.status,
            }))}
            viewedTime={viewIndex}
            bursts={bursts}
            stuck={stuck}
            markers={markers}
            referenceName="Baseline"
            normal={liveTick.baseline}
            format={(value) => `${value.toFixed(1)} tasks/s`}
            onSeek={playback.seek}
          />
        </div>
      </div>

      <Verdict state={state} tick={tick} events={eventsIn(ticks.slice(0, tick.t + 1))}>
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
      </Verdict>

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
            viewedTime={viewIndex}
            markers={markers}
            onSeek={playback.seek}
          />
        )}
      </div>

      <Setup
        dialog={setup}
        settings={settings}
        burst={burst}
        onBurstChange={setCustomBurst}
        send={send}
      />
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
    POLICIES[settings.policy],
    ...(effects.length > 0 ? effects : ["No sustaining effects"]),
    burst
      ? `Last burst: ${percent(burst.fraction)} capacity for ${burst.duration_s}\u00a0s`
      : "No burst yet",
  ].join(" · ");
}

function eventsIn(ticks: Tick[]): LiveEvent[] {
  return ticks.flatMap((tick) => tick.events);
}

function burstPeriods(events: LiveEvent[], now: number): Period[] {
  return events
    .filter((event) => event.type === "burst_start")
    .map((event) => [event.t, Math.min(now, event.t + event.duration_s)]);
}

/** A tick's status covers the second that ends at its time. */
function stuckPeriods(ticks: Tick[]): Period[] {
  const periods: Period[] = [];
  for (const { t, status } of ticks) {
    if (status !== "stuck") continue;
    const current = periods.at(-1);
    if (current?.[1] === t - 1) current[1] = t;
    else periods.push([t - 1, t]);
  }
  return periods;
}

/** Only the first burst and cooldown get a label; a policy change always has news. */
function eventMarkers(events: LiveEvent[]): Marker[] {
  const firstBurst = events.find((event) => event.type === "burst_start");
  const firstCooldown = events.find((event) => event.type === "cooldown_trigger");
  return events.flatMap((event, i): Marker[] => {
    const next = events[i + 1];
    switch (event.type) {
      case "burst_start":
        return [{ time: event.t, label: event === firstBurst ? "Burst" : undefined }];
      case "cooldown_trigger":
        return [{ time: event.t, label: event === firstCooldown ? "Cooldown" : undefined }];
      case "policy_switch":
        // Of several changes at the same moment, only the last one took effect.
        if (next?.type === "policy_switch" && next.t === event.t) return [];
        return [{ time: event.t, label: `→ ${POLICIES[event.policy]}` }];
      case "burst_end":
        return [];
    }
  });
}

function goodputSummary(tick: Tick, bursts: number, stuck: number): string {
  return (
    `Goodput is ${tick.goodput.toFixed(1)} tasks per second, ` +
    `baseline ${tick.baseline.toFixed(1)}, at ${tick.t} simulated seconds. ` +
    `Bursts: ${bursts}. Stuck periods: ${stuck}.`
  );
}
