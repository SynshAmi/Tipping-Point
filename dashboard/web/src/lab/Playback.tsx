import { useRef } from "react";
import { Icon } from "../Icon";
import { clock } from "./labels";
import type { LiveState, Phase, Send, Settings, Speed, StepSize, Tick } from "./useLiveRun";
import type { usePlayback } from "./usePlayback";

const SPEEDS: Speed[] = [1, 5, 20];
const STEP_SIZES: StepSize[] = [1, 5, 30];
const MAIN_LABELS: Record<Phase, string> = {
  ready: "Start",
  running: "Pause",
  paused: "Resume",
  finished: "Run again",
};

interface Props {
  state: LiveState;
  settings: Settings;
  /** The tick being viewed. */
  tick: Tick;
  playback: ReturnType<typeof usePlayback>;
  send: Send;
  view: (index: number | null) => void;
}

export function Playback({ state, settings, tick, playback, send, view }: Props) {
  const mainButton = useRef<HTMLButtonElement>(null);
  const { phase, viewIndex } = state;
  const { stepSize } = playback;
  const open = state.connection === "open";

  function backToLive() {
    view(null);
    // This button is about to disappear; keep the keyboard in the bar.
    mainButton.current?.focus();
  }

  return (
    <div className="playback" role="group" aria-label="Playback">
      <div className="transport">
        <div className="playback-buttons">
          <button
            ref={mainButton}
            type="button"
            className="main-button"
            title={`${MAIN_LABELS[phase]} (Space)`}
            aria-keyshortcuts="Space"
            aria-disabled={!open}
            onClick={playback.toggle}
          >
            <Icon name={phase === "running" ? "pause" : "play"} />
            {MAIN_LABELS[phase]}
          </button>
          <IconButton
            label={`Step back ${stepSize} s`}
            icon="stepBack"
            shortcut="ArrowLeft"
            keyName="←"
            disabled={!playback.canStepBack}
            onClick={playback.stepBack}
          />
          <IconButton
            label={`Step forward ${stepSize} s`}
            icon="stepForward"
            shortcut="ArrowRight"
            keyName="→"
            disabled={!playback.canStepForward}
            onClick={playback.stepForward}
          />
          <IconButton
            label="Reset"
            icon="restart"
            shortcut="R"
            keyName="R"
            disabled={!open}
            onClick={playback.reset}
          />
        </div>
        <p className="elapsed">
          <span className="visually-hidden">Simulated time </span>
          {clock(tick.t)} / {clock(settings.duration_s)}
        </p>
        {viewIndex !== null && (
          <button type="button" className="text-button" onClick={backToLive}>
            Back to live
          </button>
        )}
      </div>
      <div className="choices">
        <Choice
          name="Step"
          options={STEP_SIZES}
          unit=" s"
          value={stepSize}
          onChange={playback.setStepSize}
        />
        <Choice
          name="Speed"
          options={SPEEDS}
          unit="×"
          value={settings.speed}
          onChange={(speed) => send({ type: "set_speed", speed })}
        />
      </div>
    </div>
  );
}

interface IconButtonProps {
  label: string;
  icon: Parameters<typeof Icon>[0]["name"];
  shortcut: string;
  /** The shortcut as printed on the key. */
  keyName: string;
  disabled: boolean;
  onClick: () => void;
}

/**
 * Not `disabled`, which would drop keyboard focus when a step reaches either end.
 * The playback actions ignore calls that do not apply.
 */
function IconButton({ label, icon, shortcut, keyName, disabled, onClick }: IconButtonProps) {
  return (
    <button
      type="button"
      className="icon-button"
      aria-label={label}
      title={`${label} (${keyName})`}
      aria-keyshortcuts={shortcut}
      aria-disabled={disabled}
      onClick={onClick}
    >
      <Icon name={icon} />
    </button>
  );
}

interface ChoiceProps<T extends number> {
  name: string;
  options: T[];
  unit: string;
  value: T;
  onChange: (value: T) => void;
}

/** Buttons, not radios, because the arrow keys step through the run. */
function Choice<T extends number>({ name, options, unit, value, onChange }: ChoiceProps<T>) {
  return (
    <div className="choice" role="group" aria-label={name}>
      <span>{name}</span>
      {options.map((option) => (
        <button
          key={option}
          type="button"
          aria-pressed={option === value}
          onClick={() => onChange(option)}
        >
          <span>
            {option}
            {unit}
          </span>
        </button>
      ))}
    </div>
  );
}
