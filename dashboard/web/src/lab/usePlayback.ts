import { useEffect, useEffectEvent, useState } from "react";
import { type LiveState, type Send, type Settings, type StepSize, standsStill } from "./useLiveRun";

/**
 * The playback actions, for the buttons, the chart and the keyboard (D34, D36).
 *
 * Each one is a command to the server, which owns the mode. Only viewing the past is
 * local: a cursor over recorded ticks, while the run stands still.
 */
export function usePlayback(
  state: LiveState,
  settings: Settings,
  send: Send,
  view: (index: number | null) => void,
) {
  const [stepSize, setStepSize] = useState<StepSize>(1);
  const { mode, viewIndex } = state;
  const live = state.ticks.length - 1;
  const current = viewIndex ?? live;
  const canView = standsStill(mode);
  const canStepBack = canView && current > 0;
  const canStepForward =
    state.connection === "open" && (mode === "paused" || (mode === "finished" && current < live));
  const canReset = state.connection === "open" && mode !== "ready";

  function reset() {
    if (canReset) send({ type: "reset", seed: settings.seed });
  }

  function toggle() {
    if (mode === "finished") reset();
    send({ type: mode === "running" ? "pause" : "play" });
  }

  function seek(time: number) {
    if (!canView) return;
    // Stops a step that is still running.
    if (mode === "paused" && viewIndex === null) send({ type: "pause" });
    view(time < live ? Math.max(0, time) : null);
  }

  function stepBack() {
    if (canStepBack) seek(current - stepSize);
  }

  function stepForward() {
    if (!canStepForward) return;
    if (viewIndex === null) send({ type: "step", seconds: stepSize });
    else seek(viewIndex + stepSize);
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
    canReset,
    canView,
    toggle,
    reset,
    seek,
    stepBack,
    stepForward,
  };
}
