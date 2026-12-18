import { useCallback, useEffect, useReducer, useRef } from "react";

export type Status = "ready" | "healthy" | "degraded" | "stuck";
export type Speed = 1 | 5 | 20;
export type StepSize = 1 | 5 | 30;

/** Owned by the worker session (D34, D36). Running is automatic, paused is manual. */
export type Mode = "ready" | "running" | "paused" | "finished";

export interface Settings {
  speed: Speed;
  seed: number;
  duration_s: number;
  rolling_window_s: number;
  metastable_timeout_s: number;
  policy: string;
  provider?: string;
  toggles: Record<string, boolean>;
  burst_fraction: number;
  burst_duration_s: number;
  /** A burst was injected, and starts with the next simulated second. */
  burst_pending: boolean;
  /** A policy change that a replay makes by itself, until it has happened. */
  scheduled_switch: { t: number; policy: string } | null;
  /** The run from the Findings page that is loaded; null for the default run. */
  replay: Replay | null;
}

/** The fields of a replay that the other settings don't report. */
interface Replay {
  baseline_utilization?: number;
  max_retries?: number;
}

export type LiveEvent = { t: number } & (
  | { type: "burst_start"; fraction: number; duration_s: number }
  | { type: "burst_end" }
  | { type: "policy_switch"; policy: string }
  | { type: "cooldown_trigger" }
);

export interface Tick {
  t: number;
  goodput: number;
  baseline: number;
  /** Goodput over the longer window of the status rule, against the baseline. */
  goodput_ratio: number;
  requests_sent: number;
  capacity: number;
  rate_429: number | null;
  amplification: number | null;
  wasted_request_share: number | null;
  status: Status;
  metastable_confirmed: boolean;
  seconds_since_burst_end: number | null;
  events: LiveEvent[];
}

/** Every message reports the mode and the time of the run. */
export type ServerMessage = { mode: Mode; t: number } & (
  | ({ type: "start"; tick: Tick } & Settings)
  | ({ type: "state" } & Settings)
  | ({ type: "tick" } & Tick)
  | { type: "error"; message: string }
);

type Command =
  | { type: "inject_burst"; fraction: number; duration: number }
  | { type: "set_policy"; name: string }
  | { type: "set_provider"; preset: string }
  | { type: "set_toggle"; name: string; value: boolean }
  | { type: "set_speed"; speed: Speed }
  | { type: "play" }
  | { type: "pause" }
  | { type: "step"; seconds: StepSize }
  | { type: "reset"; seed: number }
  | { type: "sync" };

/** A command without an answer for this long is followed by a sync. */
const ACK_MS = 1000;
/** And without an answer to that, the connection counts as lost. */
const LOST_MS = 5000;
/** Terminate the shared worker after 5 minutes away from the Lab. */
const IDLE_TERMINATE_MS = 5 * 60 * 1000;

let sharedWorker: Worker | null = null;
let idleTerminateTimer = 0;

function acquireWorker(): Worker {
  if (idleTerminateTimer) {
    window.clearTimeout(idleTerminateTimer);
    idleTerminateTimer = 0;
  }
  if (!sharedWorker) {
    sharedWorker = new Worker(new URL("./engine.worker.ts", import.meta.url), {
      type: "module",
    });
  }
  return sharedWorker;
}

function releaseWorker(): void {
  if (idleTerminateTimer) window.clearTimeout(idleTerminateTimer);
  idleTerminateTimer = window.setTimeout(() => {
    idleTerminateTimer = 0;
    sharedWorker?.terminate();
    sharedWorker = null;
  }, IDLE_TERMINATE_MS);
}

function discardWorker(): void {
  if (idleTerminateTimer) {
    window.clearTimeout(idleTerminateTimer);
    idleTerminateTimer = 0;
  }
  sharedWorker?.terminate();
  sharedWorker = null;
}

export interface LiveState {
  connection: "connecting" | "open" | "lost";
  loading: { progress: number; label: string; downloading: boolean };
  behind: number | null;
  settings: Settings | null;
  mode: Mode;
  /** ticks[i] is the state at i seconds, so an index is also a time. */
  ticks: Tick[];
  /** The past tick on screen, only while paused or finished; null follows the live edge. */
  viewIndex: number | null;
  /** True from the click until the burst starts or the server rejects it. */
  burstPending: boolean;
  error: string | null;
}

type Action =
  | { type: "received"; messages: ServerMessage[] }
  | { type: "loading"; progress: number; label: string; downloading: boolean }
  | { type: "behind"; speed: number | null }
  | { type: "sent"; command: Command }
  | { type: "viewed"; index: number | null }
  | { type: "lost"; message?: string };

const INITIAL: LiveState = {
  connection: "connecting",
  loading: { progress: 0, label: "Loading Python runtime", downloading: false },
  behind: null,
  settings: null,
  mode: "ready",
  ticks: [],
  viewIndex: null,
  burstPending: false,
  error: null,
};

function reduce(state: LiveState, action: Action): LiveState {
  switch (action.type) {
    case "received":
      return receive(state, action.messages);
    case "loading":
      return {
        ...state,
        loading: {
          progress: action.progress,
          label: action.label,
          downloading: action.downloading,
        },
      };
    case "behind":
      return { ...state, behind: action.speed };
    case "sent":
      return {
        ...state,
        error: null,
        // Controls act on the live run, so using one leaves the past.
        viewIndex: null,
        burstPending: state.burstPending || action.command.type === "inject_burst",
      };
    case "viewed":
      return standsStill(state.mode) ? { ...state, viewIndex: action.index } : state;
    case "lost":
      return {
        ...state,
        connection: "lost",
        error: action.message ?? state.error,
      };
  }
}

function receive(state: LiveState, messages: ServerMessage[]): LiveState {
  const next = { ...state, ticks: [...state.ticks] };
  for (const message of messages) {
    // Once the run is paused, a second from before the pause must not move the clock.
    if (message.type === "tick" && message.mode === "running" && next.mode !== "running") {
      continue;
    }
    next.mode = message.mode;
    switch (message.type) {
      case "start":
        next.connection = "open";
        next.behind = null;
        next.settings = message;
        next.ticks = [message.tick];
        next.burstPending = message.burst_pending;
        break;
      case "state":
        next.settings = message;
        next.burstPending = message.burst_pending;
        break;
      case "tick":
        next.ticks.push(message);
        if (message.events.some((event) => event.type === "burst_start")) {
          next.burstPending = false;
        }
        break;
      case "error":
        next.burstPending = false;
        next.error = message.message;
        break;
    }
  }
  if (!standsStill(next.mode) || messages.some((m) => m.type === "start")) {
    next.viewIndex = null;
  }
  return next;
}

/** The modes in which the past can be viewed. */
export function standsStill(mode: Mode): boolean {
  return mode === "paused" || mode === "finished";
}

/**
 * Run the simulation in a Pyodide Web Worker; one run per page visit.
 */
export function useLiveRun(search: string) {
  const [state, dispatch] = useReducer(reduce, INITIAL);
  const workerRef = useRef<Worker | null>(null);
  const ackTimer = useRef(0);

  useEffect(() => {
    const worker = acquireWorker();
    workerRef.current = worker;

    let waiting: ServerMessage[] = [];
    let frame = 0;

    worker.onmessage = (event: MessageEvent) => {
      const data = event.data;
      if (data?.type === "loading") {
        dispatch({
          type: "loading",
          progress: data.progress,
          label: data.label,
          downloading: Boolean(data.downloading),
        });
        return;
      }
      if (data?.type === "behind") {
        dispatch({ type: "behind", speed: data.behind ? data.speed : null });
        return;
      }
      if (data?.type === "fatal") {
        dispatch({ type: "lost", message: data.message });
        return;
      }
      if (data?.type === "batch") {
        const messages = data.messages as ServerMessage[];
        if (messages.some((m) => m.type !== "tick")) {
          clearTimeout(ackTimer.current);
          ackTimer.current = 0;
        }
        waiting.push(...messages);
        frame ||= requestAnimationFrame(() => {
          dispatch({ type: "received", messages: waiting });
          waiting = [];
          frame = 0;
        });
      }
    };

    worker.onerror = (err) => {
      dispatch({ type: "lost", message: err.message });
    };

    worker.postMessage({ type: "init", search });

    return () => {
      worker.onmessage = null;
      worker.onerror = null;
      cancelAnimationFrame(frame);
      clearTimeout(ackTimer.current);
      releaseWorker();
    };
  }, [search]);

  const send = useCallback((command: Command) => {
    const worker = workerRef.current;
    if (!worker) return;
    worker.postMessage({ type: "command", raw: JSON.stringify(command) });
    dispatch({ type: "sent", command });

    ackTimer.current ||= window.setTimeout(() => {
      worker.postMessage({ type: "command", raw: JSON.stringify({ type: "sync" } satisfies Command) });
      ackTimer.current = window.setTimeout(() => {
        worker.onmessage = null;
        discardWorker();
        dispatch({ type: "lost" });
      }, LOST_MS);
    }, ACK_MS);
  }, []);

  const view = useCallback(
    (index: number | null) => dispatch({ type: "viewed", index }),
    [],
  );

  return { state, send, view };
}

export type Send = ReturnType<typeof useLiveRun>["send"];
