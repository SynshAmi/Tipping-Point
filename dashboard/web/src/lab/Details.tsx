import { percent } from "./labels";
import { type Marker, TimeChart } from "./TimeChart";
import type { Settings, Tick } from "./useLiveRun";

interface Props {
  settings: Settings;
  ticks: Tick[];
  /** The tick being viewed, and its time when that is not the live edge. */
  tick: Tick;
  viewedTime: number | null;
  markers: Marker[];
  onSeek?: (time: number) => void;
}

export function Details({ settings, ticks, tick, viewedTime, markers, onSeek }: Props) {
  const { amplification, seconds_since_burst_end: sinceBurst } = tick;
  const rows = {
    "Rejected (429)": share(tick.rate_429),
    "Retry amplification": amplification === null ? "No requests" : `${amplification.toFixed(2)}×`,
    "Wasted requests": share(tick.wasted_request_share),
    "Since burst ended": sinceBurst === null ? "Not yet" : `${sinceBurst} s`,
    [`Research verdict (${settings.metastable_timeout_s} s)`]: tick.metastable_confirmed
      ? "Metastable"
      : "Not confirmed",
  };

  return (
    <>
      <dl className="detail-list">
        {Object.entries(rows).map(([label, value]) => (
          <div key={label}>
            <dt>{label}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
      <TimeChart
        title="Load: requests sent per second"
        summary={`${tick.requests_sent} requests sent in the last second, with capacity for ${Math.round(tick.capacity)}.`}
        points={ticks.map((t) => ({ time: t.t, value: t.requests_sent, reference: t.capacity }))}
        viewedTime={viewedTime}
        markers={markers}
        referenceName="Capacity"
        normal={Math.max(...ticks.map((t) => t.capacity))}
        shadeAbove
        format={(value) => `${Math.round(value)} requests/s`}
        onSeek={onSeek}
      />
    </>
  );
}

function share(value: number | null): string {
  return value === null ? "No requests" : percent(value);
}
