import { useId } from "react";
import {
  Area,
  ComposedChart,
  Line,
  ReferenceArea,
  ReferenceLine,
  type RectangleProps,
  ResponsiveContainer,
  Tooltip,
  usePlotArea,
  useXAxisInverseDataSnapScale,
  useXAxisScale,
  XAxis,
  YAxis,
} from "recharts";
import { clock } from "./labels";
import type { Status } from "./useLiveRun";

/** The time axis grows by this much when a run fills it, instead of sliding. */
const SPAN_S = 300;
const TICK_S = 60;
/** The value axis ends this far above normal, which leaves room for the labels. */
const HEADROOM = 1.3;
const MARGIN = { top: 28, right: 64, bottom: 0, left: 0 };
/** An average character width at 12px plus a gap, to keep marker labels apart. */
const LABEL_CHAR_PX = 6.5;

export interface Point {
  /** Simulated seconds. */
  time: number;
  value: number;
  reference: number;
  status?: Status;
}

export type Period = [start: number, end: number];

export interface Marker {
  time: number;
  /** Left out for a repeat of something already labeled. */
  label?: string;
}

interface Props {
  title: string;
  /** One sentence for screen readers. */
  summary: string;
  points: Point[];
  /** The time on screen while that is in the past, marked by a cursor. */
  viewedTime: number | null;
  bursts?: Period[];
  stuck?: Period[];
  markers: Marker[];
  referenceName: string;
  /** The normal level: the only labeled value besides 0. */
  normal: number;
  /** Fills the part of the line that is above the reference. */
  shadeAbove?: boolean;
  format: (value: number) => string;
  onSeek?: (time: number) => void;
}

/**
 * One solid line against a dashed reference, up to the time on screen. The axes cover the
 * whole run, so they stay put while the past is viewed. A click moves to that time.
 */
export function TimeChart(props: Props) {
  const { title, points, bursts = [], stuck = [], normal, referenceName, format } = props;
  const id = useId();
  const last = points[points.length - 1];
  const now = points[props.viewedTime ?? last.time];
  const value = (point: Point) => (point.time <= now.time ? point.value : null);
  const level = (point: Point) => (point.time <= now.time ? point.reference : null);

  const endTime = Math.max(1, Math.ceil(last.time / SPAN_S)) * SPAN_S;
  const top = Math.max(HEADROOM * normal, ...points.map((point) => point.value));
  const reference = {
    stroke: "var(--chart-reference)",
    strokeDasharray: "4 4",
    strokeWidth: 1.5,
    strokeOpacity: props.shadeAbove ? 1 : 0.45,
  };
  // Crisp, so that the covered lemon leaves no hairline at the edges.
  const fill = { stroke: "none", fillOpacity: 1, shapeRendering: "crispEdges" };
  // Recharts would draw a single point as a dot, and a ready chart is empty.
  const started = points.length > 1;
  const still = { dot: false, activeDot: false, isAnimationActive: false };

  return (
    <figure className="chart" aria-labelledby={`${id}-title`}>
      <figcaption id={`${id}-title`}>{title}</figcaption>
      <p className="visually-hidden">{props.summary}</p>
      <div className="chart-plot">
        <ResponsiveContainer>
          {/* Recharts' own arrow keys would compete with stepping. */}
          <ComposedChart data={points} margin={MARGIN} accessibilityLayer={false}>
            <defs>
              <pattern
                id={`${id}-hatch`}
                width="8"
                height="8"
                patternUnits="userSpaceOnUse"
                patternTransform="rotate(45)"
              >
                <path className="hatch-line" d="M4 0v8" />
              </pattern>
            </defs>
            {stuck.map(([start, end]) => (
              <ReferenceArea
                key={`stuck-${start}`}
                x1={start}
                x2={end}
                shape={<StuckBand hatch={`url(#${id}-hatch)`} />}
              />
            ))}
            {bursts.map(([start, end]) => (
              <ReferenceArea
                key={`burst-${start}`}
                className="burst-band"
                x1={start}
                x2={end}
                fill="var(--accent)"
                fillOpacity={1}
                stroke="var(--chart-edge)"
              />
            ))}
            <XAxis
              dataKey="time"
              type="number"
              domain={[0, endTime]}
              ticks={Array.from({ length: endTime / TICK_S + 1 }, (_, i) => i * TICK_S)}
              interval="equidistantPreserveStart"
              minTickGap={16}
              tickFormatter={clock}
              stroke="var(--chart-text)"
            />
            <YAxis
              domain={[0, top]}
              ticks={[0, normal]}
              tickFormatter={(value: number) => String(Math.round(value * 10) / 10)}
              width={40}
              axisLine={false}
              tickLine={false}
            />
            {/* Everything below the line, then the panel color again up to the reference. */}
            {props.shadeAbove && (
              <>
                <Area {...still} {...fill} dataKey={value} fill="var(--accent)" />
                <Area
                  {...still}
                  {...fill}
                  dataKey={level}
                  type="stepBefore"
                  fill="var(--panel)"
                />
              </>
            )}
            {props.shadeAbove ? (
              <>
                <Line {...still} {...reference} dataKey={level} type="stepBefore" />
                {/* Carries the reference on to its label at the right edge. */}
                <ReferenceLine
                  {...reference}
                  segment={[
                    { x: now.time, y: now.reference },
                    { x: endTime, y: now.reference },
                  ]}
                />
                <ReferenceLine
                  y={now.reference}
                  stroke="none"
                  label={{ value: referenceName, position: "right" }}
                />
              </>
            ) : (
              <>
                <ReferenceLine
                  {...reference}
                  segment={[
                    { x: 0, y: normal },
                    { x: endTime, y: normal },
                  ]}
                />
                <ReferenceLine
                  y={normal}
                  stroke="none"
                  label={{ value: referenceName, position: "right" }}
                />
              </>
            )}
            {/* An edge in the background color keeps the line readable on the lemon bands. */}
            {started && !props.shadeAbove && (
              <Line {...still} dataKey={value} stroke="var(--chart-bg)" strokeWidth={6} />
            )}
            {started && (
              <Line
                {...still}
                dataKey={value}
                stroke="var(--strong)"
                strokeWidth={props.shadeAbove ? 1.5 : 2.5}
                activeDot={{ r: 4, fill: "var(--strong)", stroke: "var(--chart-bg)" }}
              />
            )}
            {props.viewedTime !== null && (
              <ReferenceLine x={props.viewedTime} stroke="var(--strong)" strokeWidth={2} />
            )}
            <Markers markers={props.markers} />
            <ClickTarget onSeek={props.onSeek} />
            <Tooltip
              isAnimationActive={false}
              cursor={{ stroke: "var(--chart-text)" }}
              content={({ active, payload }) => {
                const point = payload?.[0]?.payload as Point | undefined;
                if (!active || !point || point.time > now.time) return null;
                return (
                  <div className="chart-tooltip">
                    {clock(point.time)} <strong>{format(point.value)}</strong>
                    <div>
                      {point.status
                        ? `Status: ${point.status}`
                        : `${referenceName} ${format(point.reference)}`}
                    </div>
                  </div>
                );
              }}
            />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
      <p className="chart-axis-title">Simulated time, minutes and seconds</p>
    </figure>
  );
}

/** Recharts' own click knows the time only after a hover, which a tap does not have. */
function ClickTarget({ onSeek }: { onSeek?: (time: number) => void }) {
  const plot = usePlotArea();
  const timeAt = useXAxisInverseDataSnapScale();
  if (!plot || !timeAt) return null;

  return (
    <rect
      {...plot}
      className="click-target"
      data-active={onSeek !== undefined}
      onClick={(event) => {
        const { left } = event.currentTarget.getBoundingClientRect();
        onSeek?.(Number(timeAt(plot.x + event.clientX - left)));
      }}
    />
  );
}

/** Ticks along the top edge. A label that would run into the one before is left out. */
function Markers({ markers }: { markers: Marker[] }) {
  const plot = usePlotArea();
  const scale = useXAxisScale();
  if (!plot || !scale) return null;

  const right = plot.x + plot.width + MARGIN.right;
  let free = 0;
  return markers.map(({ time, label = "" }, i) => {
    const x = scale(time) ?? 0;
    const width = label.length * LABEL_CHAR_PX;
    const labelX = Math.min(x, right - width);
    const fits = label !== "" && labelX >= free;
    if (fits) free = labelX + width;
    return (
      <g key={i}>
        <path className="marker" d={`M${x} ${plot.y - 6}v6`} stroke="var(--ink)" strokeWidth={1.5} />
        {fits && (
          <text className="marker-label" x={labelX} y={plot.y - 12}>
            {label}
          </text>
        )}
      </g>
    );
  });
}

/** Hatching with a solid strip along the top. The place and size come from Recharts. */
function StuckBand({ hatch, x, y, width, height }: RectangleProps & { hatch: string }) {
  return (
    <g className="stuck-band">
      <rect {...{ x, y, width, height }} fill={hatch} />
      <rect {...{ x, y, width }} height={3} fill="var(--accent)" />
    </g>
  );
}
