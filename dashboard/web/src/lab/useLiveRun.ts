import { useCallback, useEffect, useReducer, useRef } from "react";

export type Status = "healthy" | "degraded" | "stuck";
export type Speed = 1 | 5 | 20;

export interface Settings {
  speed: Speed;
  seed: number;
  duration_s: number;
  warmup_s: number;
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
  baseline: number | null;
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
  | ({ type: "start" } & Settings)
  | ({ type: "tick" } & Tick)
  | { type: "error"; message: string }
  | { type: "end" };

type Command =
  | { type: "inject_burst"; fraction: number; duration: number }
  | { type: "set_policy"; name: string }
  | { type: "set_toggle"; name: string; value: boolean }
  | { type: "set_speed"; speed: Speed }
  | { type: "reset"; seed: number };

export interface LiveState {
  connection: "connecting" | "open" | "lost";
  settings: Settings | null;
  ticks: Tick[];
  events: LiveEvent[];
  /** True from the click until the server reports the burst or rejects it. */
  burstRequested: boolean;
  ended: boolean;
  error: string | null;
}

type Action =
  | { type: "received"; messages: ServerMessage[] }
  | { type: "sent"; command: Command }
  | { type: "lost" };

const INITIAL: LiveState = {
  connection: "connecting",
  settings: null,
  ticks: [],
  events: [],
  burstRequested: false,
  ended: false,
  error: null,
};

function reduce(state: LiveState, action: Action): LiveState {
  switch (action.type) {
    case "received":
      return receive(state, action.messages);
    case "sent":
      return applyCommand({ ...state, error: null }, action.command);
    case "lost":
      return { ...state, connection: "lost" };
  }
}

function receive(state: LiveState, messages: ServerMessage[]): LiveState {
  const next = { ...state, ticks: [...state.ticks], events: [...state.events] };
  for (const message of messages) {
    switch (message.type) {
      case "start":
        next.connection = "open";
        next.settings = message;
        next.ticks = [];
        next.events = [];
        next.burstRequested = false;
        next.ended = false;
        break;
      case "tick":
        next.ticks.push(message);
        next.events.push(...message.events);
        if (message.events.some((event) => event.type === "burst_start")) {
          next.burstRequested = false;
        }
        break;
      case "error":
        next.burstRequested = false;
        next.error = message.message;
        break;
      case "end":
        next.ended = true;
        break;
    }
  }
  return next;
}

/** Show a control's new value at once; the server applies it between ticks. */
function applyCommand(state: LiveState, command: Command): LiveState {
  const { settings } = state;
  if (!settings) return state;
  switch (command.type) {
    case "inject_burst":
      return { ...state, burstRequested: true };
    case "set_policy":
      return { ...state, settings: { ...settings, policy: command.name } };
    case "set_toggle": {
      const toggles = { ...settings.toggles, [command.name]: command.value };
      return { ...state, settings: { ...settings, toggles } };
    }
    case "set_speed":
      return { ...state, settings: { ...settings, speed: command.speed } };
    case "reset":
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

    // Render everything that lands in one frame together. A new run starts with a
    // burst of warmup ticks; keep showing the old run until they are all in.
    let waiting: ServerMessage[] = [];
    let frame = 0;
    ws.onmessage = (event) => {
      const message: ServerMessage = JSON.parse(event.data);
      if (message.type === "start") {
        cancelAnimationFrame(frame);
        frame = 0;
        waiting = [];
      }
      waiting.push(message);
      const warmingUp =
        message.type === "start" || (message.type === "tick" && message.baseline === null);
      if (warmingUp) return;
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

  return { state, send };
}

export type Send = ReturnType<typeof useLiveRun>["send"];
