/** What /static/findings.json returns; every number on the page comes from here. */

/** Config fields of one saved run, as the server accepts them. */
export interface Replay {
  seed: number;
  policy: string;
  baseline_utilization?: number;
  max_retries?: number;
}

/** How many of the runs with one setup stayed stuck, and one of them to replay. */
export interface Cell {
  runs: number;
  stuck: number;
  replay: Replay;
}

export type IsolationCell = Cell & { effect: string; policy: string };
export type TippingCell = Cell & { burst_capacity_fraction: number; burst_duration_s: number };
export type BoundaryCell = Cell & {
  baseline_utilization: number;
  max_retries: number;
  /** Whether each model expects this cell to get stuck. */
  simple_formula: boolean;
  fluid_model: boolean;
};
export type PolicyCell = Cell & { test: "prevent" | "rescue"; policy: string };

export interface FindingsData {
  /** What every run used unless a figure says otherwise. */
  config: {
    baseline_utilization: number;
    burst_capacity_fraction: number;
    burst_duration_s: number;
    metastable_timeout_s: number;
    recovered_threshold: number;
    retry_after_s: number;
  };
  isolation: { seeds: number[]; cells: IsolationCell[]; replay: Replay };
  tipping: {
    seeds: number[];
    cells: TippingCell[];
    replay: Replay & { burst_capacity_fraction: number; burst_duration_s: number };
  };
  boundary: { seeds: number[]; cells: BoundaryCell[]; replay: Replay };
  policies: {
    prevent_seeds: number[];
    rescue_seeds: number[];
    switch_after_burst_end_s: number;
    rescue_window_s: number;
    cells: PolicyCell[];
    replay: Replay;
  };
  validation?: {
    e9: {
      floor60_2s_tipped: [number, number];
      floor0_2s_tipped: [number, number];
      floor0_10s_tipped: [number, number];
      free_all_tipped: [number, number];
      sliding60_all_tipped: [number, number];
      drain_release_25_rescued: [number, number];
    };
    e10: { groq_reqs: number; gemini_reqs: number };
    e11: {
      openai_documented: Record<string, { completed: number; verdict: string }>;
      spend_cap_wasted: Record<string, number>;
    };
    e12: { hours: number; false_alarms: number };
    e13: {
      fixed_all_tipped: [number, number];
      random_2s_tipped: [number, number];
      missing_all_tipped: [number, number];
    };
    e8_split: { detect_s: number; recover_s: number };
    bracket_misses: { simple_fp: number; simple_fn: number; fluid_fp: number; fluid_fn: number };
  };
}

export async function loadFindings(): Promise<FindingsData> {
  const response = await fetch("/static/findings.json");
  if (!response.ok) throw new Error(`/static/findings.json: ${response.status}`);
  return response.json();
}

/** The Lab with this run loaded, waiting for Start. */
export function labPath(replay: Replay): string {
  return `/?replay=${encodeURIComponent(JSON.stringify(replay))}`;
}

export function totalRuns(cells: Cell[]): number {
  return cells.reduce((sum, cell) => sum + cell.runs, 0);
}
