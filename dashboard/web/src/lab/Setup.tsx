import type { RefObject, SubmitEvent } from "react";
import { percent, TOGGLES } from "./labels";
import type { Send, Settings, Speed } from "./useLiveRun";

const SPEEDS: Speed[] = [1, 5, 20];

export interface Burst {
  fraction: number;
  duration: number;
}

interface Props {
  dialog: RefObject<HTMLDialogElement | null>;
  settings: Settings;
  speed: Speed;
  burst: Burst;
  onBurstChange: (burst: Burst) => void;
  send: Send;
}

export function Setup({ dialog, settings, speed, burst, onBurstChange, send }: Props) {
  function reset(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const seed = Number(new FormData(event.currentTarget).get("seed"));
    send({ type: "reset", seed });
    dialog.current?.close();
  }

  return (
    <dialog ref={dialog} className="setup" aria-labelledby="setup-title" closedby="any">
      <header className="setup-header">
        <h2 id="setup-title">Setup</h2>
        <button type="button" className="text-button" onClick={() => dialog.current?.close()}>
          Close
        </button>
      </header>

      <fieldset>
        <legend>Sustaining effects</legend>
        {Object.entries(TOGGLES).map(([name, { name: label, help }]) => (
          <label key={name} className="option">
            <input
              type="checkbox"
              checked={settings.toggles[name]}
              onChange={(e) => send({ type: "set_toggle", name, value: e.target.checked })}
            />
            <span>
              {label}
              <small>{help}</small>
            </span>
          </label>
        ))}
      </fieldset>

      <fieldset>
        <legend>Next burst</legend>
        <label className="slider">
          <span>Capacity left</span>
          <output>{percent(burst.fraction)}</output>
          <input
            type="range"
            min={0}
            max={90}
            step={10}
            value={Math.round(burst.fraction * 100)}
            aria-valuetext={percent(burst.fraction)}
            onChange={(e) => onBurstChange({ ...burst, fraction: Number(e.target.value) / 100 })}
          />
        </label>
        <label className="slider">
          <span>Duration</span>
          <output>{burst.duration} s</output>
          <input
            type="range"
            min={2}
            max={60}
            value={burst.duration}
            aria-valuetext={`${burst.duration} seconds`}
            onChange={(e) => onBurstChange({ ...burst, duration: Number(e.target.value) })}
          />
        </label>
      </fieldset>

      <fieldset>
        <legend>Speed</legend>
        <div className="speeds">
          {SPEEDS.map((value) => (
            <label key={value} className="option">
              <input
                type="radio"
                name="speed"
                checked={speed === value}
                onChange={() => send({ type: "set_speed", speed: value })}
              />
              <span>{value}×</span>
            </label>
          ))}
        </div>
      </fieldset>

      <form className="reset" onSubmit={reset}>
        <label htmlFor="seed">Seed</label>
        <div className="reset-row">
          <input
            id="seed"
            name="seed"
            type="number"
            min={0}
            required
            key={settings.seed}
            defaultValue={settings.seed}
          />
          <button type="submit" className="outline-button">
            Reset run
          </button>
        </div>
        <p className="small">Starts a new run. Policy, effects and speed stay as they are.</p>
      </form>
    </dialog>
  );
}
