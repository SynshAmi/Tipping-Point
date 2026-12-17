import { type MouseEvent, useRef, useState } from "react";
import { useLocation } from "react-router";
import { Icon } from "../Icon";
import { Details } from "./Details";
import { Hero } from "./Hero";
import { POLICIES } from "./labels";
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
import "./lab.css";

/** Opening a replay, or the Lab without one, always starts from scratch. */
export function Lab() {
  const { search } = useLocation();
  return <LabRun key={search} search={search} />;
}

function LabRun({ search }: { search: string }) {
  const { state, send: sendCommand, view } = useLiveRun(search);
  const [customBurst, setCustomBurst] = useState<Burst | null>(null);

  const send: Send = (command) => {
    // Resetting a replay brings its own burst back.
    if (command.type === "reset" && state.settings?.replay) setCustomBurst(null);
    sendCommand(command);
  };

  return (
    <div className="lab" onMouseDown={keepKeysGlobal}>
      <title>Lab · Tipping point</title>
      <h1 className="visually-hidden">Lab</h1>
      {state.settings ? (
        <LiveLab
          state={state}
          settings={state.settings}
          customBurst={customBurst}
          onBurstChange={setCustomBurst}
          send={send}
          view={view}
        />
      ) : (
        <div className="hero">
          <p role={state.connection === "lost" ? "alert" : undefined}>
            {state.connection === "lost"
              ? state.error ?? "No connection to the simulation. Reload the page to try again."
              : `${state.loading.downloading ? "Downloading" : "Starting"} the lab engine${state.loading.downloading ? " (~10 MB)" : ""} · ${state.loading.progress}% (${state.loading.label})`}
          </p>
        </div>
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
  /** The burst chosen in Setup, if any. */
  customBurst: Burst | null;
  onBurstChange: (burst: Burst) => void;
  send: Send;
  view: (index: number | null) => void;
}

function LiveLab({ state, settings, customBurst, onBurstChange, send, view }: Props) {
  const [detailsOpen, setDetailsOpen] = useState(false);
  const setup = useRef<HTMLDialogElement>(null);
  const playback = usePlayback(state, settings, send, view);

  const { ticks, viewIndex } = state;
  const liveTick = ticks[ticks.length - 1];
  const tick = viewIndex === null ? liveTick : ticks[viewIndex];
  // Nothing on screen is later than the clock.
  const seen = ticks.slice(0, tick.t + 1);
  const events = eventsIn(seen);
  const burst = customBurst ?? {
    fraction: settings.burst_fraction,
    duration: settings.burst_duration_s,
  };
  const bursts = burstPeriods(events, tick.t);
  const stuck = stuckPeriods(seen);
  const markers = eventMarkers(events);
  const stuckMarkers = stuck.slice(0, 1).map(([time]) => ({ time, label: "Stuck" }));
  const burstActive =
    liveTick.seconds_since_burst_end === null &&
    eventsIn(ticks).some((event) => event.type === "burst_start");
  const canInject =
    state.connection === "open" &&
    state.mode !== "finished" &&
    !state.burstPending &&
    !burstActive;

  return (
    <>
      <Hero
        state={state}
        settings={settings}
        burst={burst}
        tick={tick}
        events={events}
      >
        <TimeChart
          title={`Goodput: completed tasks per second, ${settings.rolling_window_s}\u00a0s average`}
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
          markers={[...markers, ...stuckMarkers].sort((a, b) => a.time - b.time)}
          referenceName="Baseline"
          normal={liveTick.baseline}
          format={(value) => `${value.toFixed(1)} tasks/s`}
          onSeek={playback.canView ? playback.seek : undefined}
        />
      </Hero>

      <div className="control-row">
        <Playback
          state={state}
          settings={settings}
          tick={tick}
          playback={playback}
          send={send}
          view={view}
        />
        <div className="controls">
          <label className="visually-hidden" htmlFor="policy">Retry policy</label>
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
        </div>
        {state.error && <p role="alert">{state.error}</p>}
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
            viewedTime={viewIndex}
            markers={markers}
            onSeek={playback.canView ? playback.seek : undefined}
          />
        )}
      </div>

      <Setup
        dialog={setup}
        settings={settings}
        burst={burst}
        onBurstChange={onBurstChange}
        send={send}
      />
    </>
  );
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
