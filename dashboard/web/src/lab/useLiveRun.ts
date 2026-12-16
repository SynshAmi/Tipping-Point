import { useCallback, useEffect, useReducer, useRef } from "react";

export type Status = "ready" | "healthy" | "degraded" | "stuck";
export type Speed = 1 | 5 | 20;
export type StepSize = 1 | 5 | 30;

/** The server's playback state. Viewing the past is local, see `viewIndex`. */
export type Phase = "ready" | "running" | "paused" | "finished";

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

type ServerMessage =
  | ({ type: "start"; state: Phase; tick: Tick } & Settings)
  | ({ type: "tick" } & Tick)
  | { type: "state"; state: Phase }
  | { type: "error"; message: string };

type Command =
  | { type: "inject_burst"; fraction: number; duration: number }
  | { type: "set_policy"; name: string }
  | { type: "set_toggle"; name: string; value: boolean }
  | { type: "set_speed"; speed: Speed }
  | { type: "play" }
  | { type: "pause" }
  | { type: "step"; seconds: StepSize }
  | { type: "reset"; seed: number };

export interface LiveState {
  connection: "connecting" | "open" | "lost";
  settings: Settings | null;
  phase: Phase;
  /** ticks[i] is the state at i seconds, so an index is also a time. */
  ticks: Tick[];
  /** The past tick on screen; null follows the live edge. */
  viewIndex: number | null;
  /** True from the click until the server reports the burst or rejects it. */
  burstRequested: boolean;
  error: string | null;
}

type Action =
  | { type: "received"; messages: ServerMessage[] }
  | { type: "sent"; command: Command }
  | { type: "viewed"; index: number | null }
  | { type: "lost" };

const INITIAL: LiveState = {
  connection: "connecting",
  settings: null,
  phase: "ready",
  ticks: [],
  viewIndex: null,
  burstRequested: false,
  error: null,
};

function reduce(state: LiveState, action: Action): LiveState {
  switch (action.type) {
    case "received":
      return receive(state, action.messages);
    case "sent":
      return applyCommand({ ...state, error: null }, action.command);
    case "viewed":
      return { ...state, viewIndex: action.index };
    case "lost":
      return { ...state, connection: "lost" };
  }
}

function receive(state: LiveState, messages: ServerMessage[]): LiveState {
  const next = { ...state, ticks: [...state.ticks] };
  for (const message of messages) {
    switch (message.type) {
      case "start":
        next.connection = "open";
        next.settings = message;
        next.phase = message.state;
        next.ticks = [message.tick];
        next.viewIndex = null;
        next.burstRequested = false;
        break;
      case "tick":
        next.ticks.push(message);
        if (message.events.some((event) => event.type === "burst_start")) {
          next.burstRequested = false;
        }
        break;
      case "error":
        next.burstRequested = false;
        next.error = message.message;
        break;
      case "state":
        next.phase = message.state;
        break;
    }
  }
  return next;
}

/**
 * Show a control's new value at once; the server applies it between ticks.
 * Controls act on the live run, so using one leaves the past.
 */
function applyCommand(state: LiveState, command: Command): LiveState {
  const { settings } = state;
  if (!settings) return state;
  switch (command.type) {
    case "inject_burst":
      return { ...state, viewIndex: null, burstRequested: true };
    case "set_policy":
      return { ...state, viewIndex: null, settings: { ...settings, policy: command.name } };
    case "set_toggle": {
      const toggles = { ...settings.toggles, [command.name]: command.value };
      return { ...state, viewIndex: null, settings: { ...settings, toggles } };
    }
    case "set_speed":
      return { ...state, settings: { ...settings, speed: command.speed } };
    case "play":
    case "step":
    case "reset":
      return { ...state, viewIndex: null };
    case "pause":
      return state;
  }
}

/** Connect to the live simulation; one run per page visit. */
export function useLiveRun() {
  const [state, dispatch] = useReducer(reduce, INITIAL);
  const socket = useRef<WebSocket | null>(null);

  useEffect(() => {
    const scheme = location.protocol === "https:" ? "wss" : "ws";
    const ws = new WebSocket(`${scheme}://${location.host}/ws/live`);
    socket.current = ws;

    // Render everything that lands in one frame together.
    let waiting: ServerMessage[] = [];
    let frame = 0;
    ws.onmessage = (event) => {
      waiting.push(JSON.parse(event.data));
      frame ||= requestAnimationFrame(() => {
        dispatch({ type: "received", messages: waiting });
        waiting = [];
        frame = 0;
      });
    };
    ws.onclose = () => dispatch({ type: "lost" });

    return () => {
      ws.onmessage = null;
      ws.onclose = null;
      cancelAnimationFrame(frame);
      ws.close();
    };
  }, []);

  const send = useCallback((command: Command) => {
    if (socket.current?.readyState !== WebSocket.OPEN) return;
    socket.current.send(JSON.stringify(command));
    dispatch({ type: "sent", command });
  }, []);

  const view = useCallback(
    (index: number | null) => dispatch({ type: "viewed", index }),
    [],
  );

  return { state, send, view };
}

export type Send = ReturnType<typeof useLiveRun>["send"];
