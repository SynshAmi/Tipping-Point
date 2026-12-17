import { useCallback, useEffect, useReducer, useRef } from "react";
import { wsUrl } from "../api";

export type Status = "ready" | "healthy" | "degraded" | "stuck";
export type Speed = 1 | 5 | 20;
export type StepSize = 1 | 5 | 30;

/** Owned by the server (D36). Running is the automatic mode, paused the manual one. */
export type Mode = "ready" | "running" | "paused" | "finished";

export interface Settings {
  speed: Speed;
  seed: number;
  duration_s: number;
  rolling_window_s: number;
  metastable_timeout_s: number;
  policy: string;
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
type ServerMessage = { mode: Mode; t: number } & (
  | ({ type: "start"; tick: Tick } & Settings)
  | ({ type: "state" } & Settings)
  | ({ type: "tick" } & Tick)
  | { type: "error"; message: string }
);

type Command =
  | { type: "inject_burst"; fraction: number; duration: number }
  | { type: "set_policy"; name: string }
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

/** Show cold-start message if backend does not reply within 3 s. */
const COLD_START_MS = 3000;
const RETRY_MS = 3000;

export interface LiveState {
  connection: "connecting" | "open" | "lost";
  waking: boolean;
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
  | { type: "sent"; command: Command }
  | { type: "viewed"; index: number | null }
  | { type: "waking" }
  | { type: "lost" };

const INITIAL: LiveState = {
  connection: "connecting",
  waking: false,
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
    case "waking":
      return state.connection === "connecting" ? { ...state, waking: true } : state;
    case "lost":
      return { ...state, connection: "lost", waking: false };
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
        next.waking = false;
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
 * Connect to the live simulation; one run per page visit. The query string is empty
 * or `?replay=…`, which the server reads.
 */
export function useLiveRun(search: string) {
  const [state, dispatch] = useReducer(reduce, INITIAL);
  const socket = useRef<WebSocket | null>(null);
  const ackTimer = useRef(0);

  useEffect(() => {
    let closed = false;
    let retryTimer = 0;
    let frame = 0;
    let opened = false;
    const coldTimer = window.setTimeout(() => dispatch({ type: "waking" }), COLD_START_MS);

    function connect() {
      if (closed) return;
      const ws = new WebSocket(wsUrl(`/ws/live${search}`));
      socket.current = ws;

      // Render everything that lands in one frame together.
      let waiting: ServerMessage[] = [];
      ws.onmessage = (event) => {
        const message: ServerMessage = JSON.parse(event.data);
        if (message.type === "start") opened = true;
        if (message.type !== "tick") {
          clearTimeout(ackTimer.current);
          ackTimer.current = 0;
        }
        waiting.push(message);
        frame ||= requestAnimationFrame(() => {
          dispatch({ type: "received", messages: waiting });
          waiting = [];
          frame = 0;
        });
      };
      ws.onclose = (event) => {
        if (closed) return;
        // Retry cold-start drops before the first `start` message unless server said busy (1013).
        if (!opened && event.code !== 1013) {
          dispatch({ type: "waking" });
          retryTimer = window.setTimeout(connect, RETRY_MS);
          return;
        }
        dispatch({ type: "lost" });
      };
    }

    connect();

    return () => {
      closed = true;
      clearTimeout(coldTimer);
      clearTimeout(retryTimer);
      cancelAnimationFrame(frame);
      clearTimeout(ackTimer.current);
      if (socket.current) {
        socket.current.onmessage = null;
        socket.current.onclose = null;
        socket.current.close();
      }
    };
  }, [search]);

  const send = useCallback((command: Command) => {
    const ws = socket.current;
    if (ws?.readyState !== WebSocket.OPEN) return;
    ws.send(JSON.stringify(command));
    dispatch({ type: "sent", command });

    // Never wait silently: ask again, then give up with a message.
    ackTimer.current ||= window.setTimeout(() => {
      ws.send(JSON.stringify({ type: "sync" } satisfies Command));
      ackTimer.current = window.setTimeout(() => {
        ws.onmessage = null;
        ws.close();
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
