import type { RefObject, SubmitEvent } from "react";
import { percent, TOGGLES } from "./labels";
import type { Send, Settings } from "./useLiveRun";

export interface Burst {
  fraction: number;
  duration: number;
}

interface Props {
  dialog: RefObject<HTMLDialogElement | null>;
  settings: Settings;
  burst: Burst;
  onBurstChange: (burst: Burst) => void;
  send: Send;
}

const PROVIDER_NOTES: Record<string, string> = {
  "openai-documented": "From OpenAI docs, not measured",
  "groq-measured": "Measured on the free tier, Dec 2026",
  "gemini-measured":
    "Limits measured on the free tier, Dec 2026. It kept accepting requests while we stayed over its limit, so this preset treats rejections as free.",
};

export function Setup({ dialog, settings, burst, onBurstChange, send }: Props) {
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
        <legend>Provider</legend>
        <label className="option">
          <select
            aria-label="Provider"
            value={settings.provider ?? "openai-documented"}
            onChange={(e) => send({ type: "set_provider", preset: e.target.value })}
          >
            <option value="openai-documented">openai-documented</option>
            <option value="groq-measured">groq-measured</option>
            <option value="gemini-measured">gemini-measured</option>
          </select>
          <small>{PROVIDER_NOTES[settings.provider ?? "openai-documented"]}</small>
        </label>
      </fieldset>

      <fieldset>
        <legend>Sustaining effects</legend>
        {Object.entries(TOGGLES).map(([name, { name: label, note }]) => (
          <label key={name} className="option">
            <input
              type="checkbox"
              checked={settings.toggles[name]}
              onChange={(e) => send({ type: "set_toggle", name, value: e.target.checked })}
            />
            <span>
              {label}
              <small>{note}</small>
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
        <p className="small">
          {settings.replay
            ? "Goes back to 00:00 and waits, with the replay as it was loaded. Speed stays as it is."
            : "Goes back to 00:00 and waits. Policy, effects and speed stay as they are."}
        </p>
      </form>
    </dialog>
  );
}
