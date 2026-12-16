import { clock, describeEvent, percent } from "./labels";
import { type Period, TimeChart } from "./TimeChart";
import type { LiveEvent, Settings, Tick } from "./useLiveRun";

interface Props {
  settings: Settings;
  ticks: Tick[];
  /** The tick being viewed, and its time when that is not the live edge. */
  tick: Tick;
  viewedTime: number | null;
  events: LiveEvent[];
  bursts: Period[];
  stuck: Period[];
}

export function Details(props: Props) {
  const { settings, ticks, tick, viewedTime, events, bursts, stuck } = props;
  const period = `last ${settings.rolling_window_s} s`;
  const sinceBurst = tick.seconds_since_burst_end;

  return (
    <>
      <div>
        <dl className="detail-list">
          <div>
            <dt>Requests rejected with a 429, {period}</dt>
            <dd>{share(tick.rate_429)}</dd>
          </div>
          <div>
            <dt>Amplification: requests sent per unique request, {period}</dt>
            <dd>{tick.amplification === null ? "No requests" : tick.amplification.toFixed(2)}</dd>
          </div>
          <div>
            <dt>Wasted requests, {period}</dt>
            <dd>{share(tick.wasted_request_share)}</dd>
          </div>
          <div>
            <dt>Time since burst end</dt>
            <dd>{sinceBurst === null ? "No burst has ended" : `${sinceBurst} s`}</dd>
          </div>
          <div>
            <dt>
              Metastable by the research definition: no recovery within{" "}
              {settings.metastable_timeout_s} s of burst end
            </dt>
            <dd>{tick.metastable_confirmed ? "Confirmed" : "Not confirmed"}</dd>
          </div>
        </dl>
        <TimeChart
          title="Load: requests sent per second"
          summary={`${tick.requests_sent} requests sent in the last second, with capacity for ${Math.round(tick.capacity)}.`}
          points={ticks.map((t) => ({
            time: t.t + 1,
            value: t.requests_sent,
            reference: t.capacity,
          }))}
          startTime={settings.warmup_s}
          viewedTime={viewedTime}
          bursts={bursts}
          stuck={stuck}
          referenceName="Capacity"
          axisStep={100}
          format={(value) => `${Math.round(value)} requests/s`}
        />
      </div>
      <section>
        <h2 className="events-heading">Last 5 events</h2>
        {events.length === 0 ? (
          <p className="small">Nothing yet. Bursts and policy changes appear here.</p>
        ) : (
          <ol className="event-list">
            {events
              .slice(-5)
              .reverse()
              .map((event, i) => (
                <li key={events.length - i}>
                  <span>{clock(event.t)}</span>
                  {describeEvent(event)}
                </li>
              ))}
          </ol>
        )}
      </section>
    </>
  );
}

function share(value: number | null): string {
  return value === null ? "No requests" : percent(value);
}
