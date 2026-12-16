import { useEffect, useEffectEvent, useState } from "react";
import type { LiveState, Send, Settings, StepSize } from "./useLiveRun";

/**
 * The playback actions, for the buttons, the chart and the keyboard (D34).
 *
 * The server owns the phase (ready, running, paused, finished). Viewing the past is a
 * cursor over recorded ticks, and always pauses a running simulation first.
 */
export function usePlayback(
  state: LiveState,
  settings: Settings,
  send: Send,
  view: (index: number | null) => void,
) {
  const [stepSize, setStepSize] = useState<StepSize>(1);
  const { phase, viewIndex } = state;
  const live = state.ticks.length - 1;
  const current = viewIndex ?? live;
  const canStepBack = current > 0;
  const canStepForward =
    viewIndex !== null || (state.connection === "open" && phase !== "finished");

  function reset() {
    send({ type: "reset", seed: settings.seed });
  }

  function toggle() {
    if (phase === "finished") reset();
    send({ type: phase === "running" ? "pause" : "play" });
  }

  function seek(time: number) {
    if (time >= live) return view(null);
    if (phase === "running") send({ type: "pause" });
    view(Math.max(0, time));
  }

  function stepBack() {
    if (canStepBack) seek(current - stepSize);
  }

  function stepForward() {
    if (!canStepForward) return;
    if (viewIndex === null) send({ type: "step", seconds: stepSize });
    else view(viewIndex + stepSize < live ? viewIndex + stepSize : null);
  }

  const onKeyDown = useEffectEvent((event: KeyboardEvent) => {
    const target = event.target as Element;
    if (event.ctrlKey || event.metaKey || event.altKey) return;
    if (target.closest("input, select, textarea")) return;
    if (document.querySelector("dialog[open]")) return;

    switch (event.key) {
      case " ":
        // Space already presses a focused button.
        if (target.closest("button, a")) return;
        if (!event.repeat) toggle();
        break;
      case "ArrowLeft":
        stepBack();
        break;
      case "ArrowRight":
        stepForward();
        break;
      case "r":
      case "R":
        if (!event.repeat) reset();
        break;
      default:
        return;
    }
    event.preventDefault();
  });

  useEffect(() => {
    const listener = (event: KeyboardEvent) => onKeyDown(event);
    window.addEventListener("keydown", listener);
    return () => window.removeEventListener("keydown", listener);
  }, []);

  return {
    stepSize,
    setStepSize,
    canStepBack,
    canStepForward,
    toggle,
    reset,
    seek,
    stepBack,
    stepForward,
  };
}
