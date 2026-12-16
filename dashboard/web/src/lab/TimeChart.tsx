import { useId } from "react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceArea,
  ReferenceDot,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

/** The time axis grows by this much when a run fills it, instead of sliding. */
const SPAN_S = 300;
/** Below this width the "Stuck" label could run into the "Burst" label before it. */
const MIN_STUCK_LABEL_PX = 72;

export interface Point {
  /** Simulated seconds. */
  time: number;
  value: number | null;
  reference: number | null;
}

export type Period = [start: number, end: number];

interface Props {
  title: string;
  /** One sentence for screen readers. */
  summary: string;
  points: Point[];
  startTime: number;
  bursts: Period[];
  stuck: Period[];
  referenceName: string;
  /** The value axis ends on a multiple of this. */
  axisStep: number;
  format: (value: number) => string;
}

/** One solid line against a dashed reference, with bursts and stuck periods as bands. */
export function TimeChart(props: Props) {
  const { title, summary, startTime, referenceName, axisStep, format } = props;
  const titleId = useId();
  const points = props.points.filter((point) => point.time >= startTime);
  const last = points.at(-1);
  if (!last) return null;

  const spans = Math.max(1, Math.ceil((last.time - startTime) / SPAN_S));
  const endTime = startTime + spans * SPAN_S;
  const highest = Math.max(...points.map((p) => Math.max(p.value ?? 0, p.reference ?? 0)));
  const top = Math.ceil(highest / axisStep) * axisStep;
  // Carry the reference on to the right edge, where its label is.
  const data = [...points, { time: endTime, value: null, reference: last.reference }];

  return (
    <figure className="chart" aria-labelledby={titleId}>
      <figcaption id={titleId}>{title}</figcaption>
      <p className="visually-hidden">{summary}</p>
      <div className="chart-plot">
        <ResponsiveContainer>
          <LineChart
            data={data}
            margin={{ top: 24, right: 64, bottom: 0, left: 0 }}
            aria-label={title}
          >
            <CartesianGrid vertical={false} stroke="var(--rule)" />
            {props.stuck.map(([start, end]) => (
              <ReferenceArea
                key={`stuck-${start}`}
                x1={start}
                x2={end}
                fill="var(--stuck-band)"
                fillOpacity={1}
                label={<StuckLabel />}
              />
            ))}
            {props.bursts.map(([start, end]) => (
              <ReferenceArea
                key={`burst-${start}`}
                x1={start}
                x2={end}
                fill="var(--burst-band)"
                fillOpacity={1}
                label={<BurstLabel />}
              />
            ))}
            <XAxis
              dataKey="time"
              type="number"
              domain={[startTime, endTime]}
              ticks={timeTicks(startTime, endTime)}
              stroke="var(--rule)"
              tickLine={false}
            />
            <YAxis
              domain={[0, top]}
              tickCount={3}
              width={32}
              axisLine={false}
              tickLine={false}
            />
            <Line
              dataKey="reference"
              type="stepBefore"
              stroke="var(--ink-muted)"
              strokeDasharray="4 4"
              strokeWidth={1.5}
              dot={false}
              activeDot={false}
              isAnimationActive={false}
            />
            <Line
              dataKey="value"
              type="linear"
              stroke="var(--ink)"
              strokeWidth={2}
              dot={false}
              activeDot={{ r: 4, fill: "var(--ink)", stroke: "var(--panel)" }}
              isAnimationActive={false}
            />
            {last.reference !== null && (
              <ReferenceDot
                x={endTime}
                y={last.reference}
                r={0}
                label={{ value: referenceName, position: "right" }}
              />
            )}
            <Tooltip
              isAnimationActive={false}
              cursor={{ stroke: "var(--ink-muted)" }}
              content={({ active, payload }) => {
                const point = payload?.[0]?.payload as Point | undefined;
                if (!active || !point || point.value === null) return null;
                return (
                  <div className="chart-tooltip">
                    {point.time} s: <strong>{format(point.value)}</strong>
                    {point.reference !== null && (
                      <div>
                        {referenceName} {format(point.reference)}
                      </div>
                    )}
                  </div>
                );
              }}
            />
          </LineChart>
        </ResponsiveContainer>
      </div>
      <p className="chart-axis-title">Simulated time, seconds</p>
    </figure>
  );
}

/** Six labels: enough to read times, few enough for a phone. */
function timeTicks(start: number, end: number): number[] {
  const step = (end - start) / 5;
  return Array.from({ length: 6 }, (_, i) => start + i * step);
}

interface BandLabelProps {
  /** Filled in by Recharts. */
  viewBox?: { x: number; y: number; width: number };
}

// Labels sit above their band, so the line never runs through them.

function BurstLabel({ viewBox }: BandLabelProps) {
  if (!viewBox) return null;
  return (
    <text x={viewBox.x} y={viewBox.y - 8}>
      Burst
    </text>
  );
}

function StuckLabel({ viewBox }: BandLabelProps) {
  if (!viewBox || viewBox.width < MIN_STUCK_LABEL_PX) return null;
  return (
    <text x={viewBox.x + viewBox.width - 8} y={viewBox.y - 8} textAnchor="end">
      Stuck
    </text>
  );
}
