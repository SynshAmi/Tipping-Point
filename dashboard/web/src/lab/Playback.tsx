import { useState } from "react";
import { Icon } from "../Icon";
import { clock } from "./labels";
import type { LiveState, Send, Settings, Speed, StepSize, Tick } from "./useLiveRun";

const SPEEDS: Speed[] = [1, 5, 20];
const STEP_SIZES: StepSize[] = [1, 5];

interface Props {
  state: LiveState;
  settings: Settings;
  /** The tick being viewed. */
  tick: Tick;
  send: Send;
  view: (index: number | null) => void;
}

export function Playback({ state, settings, tick, send, view }: Props) {
  const [stepSize, setStepSize] = useState<StepSize>(1);
  const { ticks, viewIndex, paused, ended } = state;
  const open = state.connection === "open";
  const running = open && !paused && !ended;
  // Earlier ticks have no baseline to compare with.
  const first = ticks.findIndex((t) => t.baseline !== null);
  const current = viewIndex ?? ticks.length - 1;

  function stepForward() {
    if (viewIndex === null) {
      send({ type: "step", seconds: stepSize });
    } else {
      const next = viewIndex + stepSize;
      view(next < ticks.length - 1 ? next : null);
    }
  }

  return (
    <div className="playback" role="group" aria-label="Playback">
      <div className="playback-buttons">
        <IconButton
          label={running ? "Pause" : "Play"}
          icon={running ? "pause" : "play"}
          disabled={!open || ended}
          onClick={() => send({ type: "set_paused", paused: running })}
        />
        <IconButton
          label={`Step back ${stepSize} s`}
          icon="stepBack"
          disabled={current <= first}
          onClick={() => view(Math.max(first, current - stepSize))}
        />
        <IconButton
          label={`Step forward ${stepSize} s`}
          icon="stepForward"
          disabled={viewIndex === null && (!open || !paused || ended)}
          onClick={stepForward}
        />
        <IconButton
          label="Restart with the same seed"
          icon="restart"
          disabled={!open}
          onClick={() => send({ type: "reset", seed: settings.seed })}
        />
      </div>
      <p className="elapsed">
        <span className="visually-hidden">Simulated time </span>
        {clock(tick.t + 1)} / {clock(settings.duration_s)}
      </p>
      <Choice
        legend="Step"
        options={STEP_SIZES}
        unit=" s"
        value={stepSize}
        onChange={setStepSize}
      />
      <Choice
        legend="Speed"
        options={SPEEDS}
        unit="×"
        value={settings.speed}
        onChange={(speed) => send({ type: "set_speed", speed })}
      />
      {viewIndex !== null && (
        <button type="button" className="text-button" onClick={() => view(null)}>
          Back to live
        </button>
      )}
    </div>
  );
}

interface IconButtonProps {
  label: string;
  icon: Parameters<typeof Icon>[0]["name"];
  disabled: boolean;
  onClick: () => void;
}

/** Not `disabled`, which would drop keyboard focus when a step reaches either end. */
function IconButton({ label, icon, disabled, onClick }: IconButtonProps) {
  return (
    <button
      type="button"
      className="icon-button"
      aria-label={label}
      title={label}
      aria-disabled={disabled}
      onClick={() => !disabled && onClick()}
    >
      <Icon name={icon} />
    </button>
  );
}

interface ChoiceProps<T extends number> {
  legend: string;
  options: T[];
  unit: string;
  value: T;
  onChange: (value: T) => void;
}

function Choice<T extends number>({ legend, options, unit, value, onChange }: ChoiceProps<T>) {
  return (
    <fieldset className="choice">
      <legend>{legend}</legend>
      {options.map((option) => (
        <label key={option}>
          <input
            type="radio"
            className="visually-hidden"
            name={legend}
            checked={option === value}
            onChange={() => onChange(option)}
          />
          {option}
          {unit}
        </label>
      ))}
    </fieldset>
  );
}
