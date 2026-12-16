import { type CSSProperties, type KeyboardEvent, useRef, useState } from "react";
import { Link } from "react-router";
import { type Cell, labPath } from "./data";

export interface HeatmapCell extends Cell {
  x: number;
  y: number;
  /** What was run, such as "2 s at 10% capacity". */
  name: string;
}

export interface Boundary {
  label: string;
  dashed?: boolean;
  /** Per cell, whether it is on the stuck side. */
  stuckSide: boolean[];
}

interface Props {
  caption: string;
  cells: HeatmapCell[];
  xTitle: string;
  yTitle: string;
  formatY?: (value: number) => string;
  boundaries?: Boundary[];
}

const LEGEND_STEPS = [0, 0.25, 0.5, 0.75, 1];

/** Share of stuck runs over two settings. Each cell opens one of its runs in the Lab. */
export function Heatmap({
  caption,
  cells,
  xTitle,
  yTitle,
  formatY = String,
  boundaries = [],
}: Props) {
  // One cell is in the tab order; the arrow keys move between them.
  const [current, setCurrent] = useState(0);
  const [shown, setShown] = useState<number | null>(null);
  const plot = useRef<SVGSVGElement>(null);

  const xs = [...new Set(cells.map((cell) => cell.x))].sort((a, b) => a - b);
  const ys = [...new Set(cells.map((cell) => cell.y))].sort((a, b) => b - a);
  const columns = xs.length;
  // Cell numbers row by row, from the top left.
  const order = ys.flatMap((y) =>
    xs.map((x) => cells.findIndex((cell) => cell.x === x && cell.y === y)),
  );

  function onKeyDown(event: KeyboardEvent, i: number) {
    const column = i % columns;
    const next: Record<string, number> = {
      ArrowLeft: column > 0 ? i - 1 : i,
      ArrowRight: column < columns - 1 ? i + 1 : i,
      ArrowUp: i >= columns ? i - columns : i,
      ArrowDown: i + columns < order.length ? i + columns : i,
    };
    if (!(event.key in next)) return;
    event.preventDefault();
    plot.current!.querySelectorAll("a")[next[event.key]].focus();
  }

  return (
    <figure className="heatmap">
      <figcaption>{caption}</figcaption>
      <p className="axis-title">{yTitle}</p>
      <div className="heatmap-grid">
        <ol className="y-axis" aria-hidden="true">
          {ys.map((y) => (
            <li key={y}>{formatY(y)}</li>
          ))}
        </ol>
        <div className="heatmap-plot">
          <svg
            ref={plot}
            viewBox={`0 0 ${columns} ${ys.length}`}
            preserveAspectRatio="none"
            role="group"
            aria-label={`${caption}. Arrow keys move between cells`}
          >
            {order.map((index, i) => {
              const cell = cells[index];
              return (
                <Link
                  key={i}
                  to={labPath(cell.replay)}
                  tabIndex={i === current ? 0 : -1}
                  aria-label={`${describe(cell)}. Replay in lab`}
                  onMouseEnter={() => setShown(i)}
                  onMouseLeave={() => setShown(null)}
                  onFocus={() => {
                    setCurrent(i);
                    setShown(i);
                  }}
                  onBlur={() => setShown(null)}
                  onKeyDown={(event) => onKeyDown(event, i)}
                >
                  <rect
                    className="heat"
                    x={i % columns}
                    y={Math.floor(i / columns)}
                    width={1}
                    height={1}
                    style={stuckShare(cell.stuck / cell.runs)}
                  />
                </Link>
              );
            })}
            {boundaries.map(({ label, dashed, stuckSide }) => (
              <CasedLine
                key={label}
                d={boundaryPath(order.map((index) => stuckSide[index]), columns)}
                dashed={dashed}
              />
            ))}
            {shown !== null && (
              <CasedLine
                d={`M${shown % columns} ${Math.floor(shown / columns)}h1v1h-1z`}
              />
            )}
          </svg>
          {shown !== null && (
            <div
              className="chart-tooltip"
              aria-hidden="true"
              style={{
                left: `${(100 * ((shown % columns) + 0.5)) / columns}%`,
                top: `${(100 * Math.floor(shown / columns)) / ys.length}%`,
                // Leans inward, so it never leaves the plot.
                translate: `${(-100 * ((shown % columns) + 0.5)) / columns}% calc(-100% - 8px)`,
              }}
            >
              {describe(cells[order[shown]])}
              <br />
              Click to replay
            </div>
          )}
        </div>
        <ol className="x-axis" aria-hidden="true">
          {xs.map((x) => (
            <li key={x}>{x}</li>
          ))}
        </ol>
      </div>
      <p className="axis-title x-title">{xTitle}</p>
      <ul className="legend">
        <li>
          No runs stuck
          <svg
            className="scale"
            viewBox={`0 0 ${LEGEND_STEPS.length} 1`}
            preserveAspectRatio="none"
            aria-hidden="true"
          >
            {LEGEND_STEPS.map((share, i) => (
              <rect
                key={share}
                className="heat"
                x={i}
                width={1}
                height={1}
                style={stuckShare(share)}
              />
            ))}
          </svg>
          All runs stuck
        </li>
        {boundaries.map(({ label, dashed }) => (
          <li key={label}>
            <svg viewBox="0 0 40 16" aria-hidden="true">
              <CasedLine d="M0 8H40" dashed={dashed} />
            </svg>
            {label}
          </li>
        ))}
      </ul>
    </figure>
  );
}

/** A line that shows on both ends of the color scale: model boundaries and the cursor. */
function CasedLine({ d, dashed = false }: { d: string; dashed?: boolean }) {
  return (
    <g className="cased-line" data-dashed={dashed}>
      <path className="casing" d={d} />
      <path d={d} />
    </g>
  );
}

function describe({ name, stuck, runs }: HeatmapCell): string {
  return `${name}: stuck in ${stuck} of ${runs} runs`;
}

function stuckShare(share: number): CSSProperties {
  return { "--stuck": `${100 * share}%` } as CSSProperties;
}

/** The lower edge of the stuck side, which starts at the top of each column. */
function boundaryPath(stuckSide: boolean[], columns: number): string {
  let path = "";
  for (let column = 0; column < columns; column++) {
    const depth = stuckSide.filter((stuck, i) => stuck && i % columns === column).length;
    if (depth === 0) continue;
    path += `${path === "" ? `M${column} 0` : ""}V${depth}H${column + 1}`;
  }
  return path;
}
