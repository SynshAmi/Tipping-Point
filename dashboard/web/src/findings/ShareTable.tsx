import { Link } from "react-router";
import { type Cell, labPath } from "./data";

interface Props {
  caption: string;
  /** Name and label of each row and column. */
  rows: [string, string][];
  columns: [string, string][];
  cellAt: (row: string, column: string) => Cell | undefined;
  emptyLabel?: (row: string, column: string) => string;
  emptyTitle?: (row: string, column: string) => string | undefined;
}

/** One bar per cell: the share of runs that stayed stuck, over those that recovered. */
export function ShareTable({ caption, rows, columns, cellAt, emptyLabel, emptyTitle }: Props) {
  return (
    <table className="share-table">
      <caption>{caption}</caption>
      <thead>
        <tr>
          <td />
          {columns.map(([column, label]) => (
            <th key={column} scope="col">
              {label}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {rows.map(([row, rowLabel]) => (
          <tr key={row}>
            <th scope="row">{rowLabel}</th>
            {columns.map(([column, columnLabel]) => {
              const cell = cellAt(row, column);
              return (
                <td key={column}>
                  {cell ? (
                    <Link
                      to={labPath(cell.replay)}
                      aria-label={`${rowLabel}, ${columnLabel}: ${cell.stuck} of ${cell.runs} runs stuck. Replay in lab`}
                    >
                      <span className="share-bar">
                        <span style={{ width: `${(100 * cell.stuck) / cell.runs}%` }} />
                      </span>
                      {cell.stuck} of {cell.runs}
                    </Link>
                  ) : (
                    <span className="not-run" title={emptyTitle?.(row, column)}>
                      {emptyLabel ? emptyLabel(row, column) : "Not run"}
                    </span>
                  )}
                </td>
              );
            })}
          </tr>
        ))}
      </tbody>
    </table>
  );
}
