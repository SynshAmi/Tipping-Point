import type { ReactNode } from "react";
import { Link, useLoaderData } from "react-router";
import { Icon } from "../Icon";
import { percent, POLICIES, TOGGLES } from "../lab/labels";
import { type BoundaryCell, type FindingsData, labPath, type Replay, totalRuns } from "./data";
import { Heatmap } from "./Heatmap";
import { ShareTable } from "./ShareTable";
import "./findings.css";

const EXPERIMENTS_URL = "https://github.com/SynshAmi/Tipping-Point/blob/main/EXPERIMENTS.md";

/** The claims in the copy are checked against the data in tests/test_findings.py. */
export function Findings() {
  const data: FindingsData = useLoaderData();

  return (
    <>
      <title>Findings · Tipping point</title>
      <h1 className="visually-hidden">Findings</h1>
      <Isolation {...data} />
      <Tipping {...data} />
      <Prediction {...data} />
      <Policies {...data} />
      <Validation />
    </>
  );
}

export function FindingsError() {
  return (
    <div className="finding-body">
      <title>Findings · Tipping point</title>
      <h1 className="visually-hidden">Findings</h1>
      <p role="alert">The results did not load. Reload the page to try again.</p>
    </div>
  );
}

function Isolation({ config, isolation }: FindingsData) {
  const effects = ["context_inflation", "key_cooldown", "failed_costs_quota"];
  return (
    <Finding
      number="01"
      headline="Retries alone don’t break it."
      sentence="Retries alone never kept the system stuck. Charging quota for rejected requests did every time, and a key cooldown did most of the time."
      replay={isolation.replay}
      replayLabel="Replay: SDK default with failed requests costing quota"
      method={
        <Method
          facts={[
            ["Load", percent(config.baseline_utilization)],
            ["Burst", burstText(config)],
            ["Seeds", seedText(isolation.seeds)],
            ["Runs", totalRuns(isolation.cells)],
          ]}
        >
          <p>{stuckRule(config)}</p>
          <p>
            Without retries nothing got stuck, so it takes both: retries, and an effect that
            feeds on them. Quota and context growth were tested in several variants, counted
            together here.
          </p>
        </Method>
      }
    >
      <ShareTable
        caption="Runs that stayed stuck, by sustaining effect and retry policy"
        rows={[
          ["none", "No effect"],
          ...effects.map((name): [string, string] => [name, TOGGLES[name].name]),
          ["all", "All three"],
        ]}
        columns={policyLabels(["no_retry", "naive", "sdk_default", "backoff_jitter"])}
        cellAt={(effect, policy) =>
          isolation.cells.find((c) => c.effect === effect && c.policy === policy)
        }
      />
    </Finding>
  );
}

function Tipping({ config, tipping }: FindingsData) {
  const { burst_capacity_fraction: fraction, burst_duration_s: duration } = tipping.replay;
  return (
    <Finding
      number="02"
      headline="Two seconds can be enough."
      sentence={
        `At ${percent(config.baseline_utilization)} load, a ${duration}\u00a0s burst that cut ` +
        `capacity to ${percent(fraction)} left the SDK default policy stuck in every run. ` +
        "Milder bursts had to last longer."
      }
      replay={tipping.replay}
      replayLabel={`Replay: ${duration}\u00a0s burst at ${percent(fraction)} capacity`}
      method={
        <Method
          facts={[
            ["Policy", POLICIES.sdk_default],
            ["Effect on", TOGGLES.failed_costs_quota.name],
            ["Load", percent(config.baseline_utilization)],
            ["Seeds", seedText(tipping.seeds)],
            ["Runs", totalRuns(tipping.cells)],
          ]}
        >
          <p>{stuckRule(config)}</p>
        </Method>
      }
    >
      <Heatmap
        caption="Share of runs that stayed stuck, by burst size and duration"
        cells={tipping.cells.map((cell) => ({
          ...cell,
          x: cell.burst_duration_s,
          y: cell.burst_capacity_fraction,
          name: `${cell.burst_duration_s} s at ${percent(cell.burst_capacity_fraction)} capacity`,
        }))}
        xTitle="Burst duration in seconds"
        yTitle="Capacity left during the burst"
        formatY={percent}
      />
    </Finding>
  );
}

function Prediction({ config, boundary }: FindingsData) {
  const { cells } = boundary;
  return (
    <Finding
      number="03"
      headline="We can predict the range."
      sentence="The simple formula warns too early and the fluid model too late. The measured tipping point falls between the two."
      replay={boundary.replay}
      replayLabel={`Replay: ${percent(boundary.replay.baseline_utilization ?? 0.7)} load, max retries ${boundary.replay.max_retries ?? 2}`}
      method={
        <Method
          facts={[
            ["Policy", POLICIES.sdk_default],
            ["Effect on", TOGGLES.failed_costs_quota.name],
            ["Burst", burstText(config)],
            ["Seeds", seedText(boundary.seeds)],
            ["Runs", totalRuns(cells)],
            ["Simple formula correct", correctText(cells, "simple_formula")],
            ["Fluid model correct", correctText(cells, "fluid_model")],
          ]}
        >
          <p>{stuckRule(config)}</p>
          <p>
            The simple formula expects trouble when load × (1&nbsp;+&nbsp;max&nbsp;retries) is above 1
            and had 0 false negatives (misses are on the conservative side: 8 false positives).
            The fluid model treats requests as a steady flow and had 0 false positives (misses are on
            the optimistic side: 5 false negatives).
          </p>
          <p>
            A larger token bucket or 2&nbsp;s jitter on Retry-After moved the measured boundary
            toward the fluid model, though +10&nbsp;s jitter still fails when rejected requests carry
            debt.
          </p>
        </Method>
      }
    >
      <Heatmap
        caption="Share of runs that stayed stuck, by load and retries"
        cells={cells.map((cell) => ({
          ...cell,
          x: Math.round(100 * cell.baseline_utilization),
          y: cell.max_retries,
          name: `${percent(cell.baseline_utilization)} load, max retries ${cell.max_retries}`,
        }))}
        xTitle="Load before the burst, % of capacity"
        yTitle="Max retries"
        boundaries={[
          { label: "Simple formula", stuckSide: cells.map((cell) => cell.simple_formula) },
          { label: "Fluid model", dashed: true, stuckSide: cells.map((cell) => cell.fluid_model) },
        ]}
      />
    </Finding>
  );
}

function Policies({ config, policies }: FindingsData) {
  const { cells } = policies;
  const runs = (test: string) => totalRuns(cells.filter((cell) => cell.test === test));
  return (
    <Finding
      number="04"
      headline="Preventing is not rescuing."
      sentence={
        "Retry budget and circuit breaker do both. Unbounded admission control prevents the collapse " +
        `but, with a fixed Retry-After of ${config.retry_after_s}\u00a0s, never rescued a stuck system.`
      }
      replay={policies.replay}
      replayLabel="Replay: stuck on SDK default → switch to retry budget"
      method={
        <Method
          facts={[
            ["Load", percent(config.baseline_utilization)],
            ["Burst", burstText(config)],
            ["Preventing: effects on", TOGGLES.failed_costs_quota.name],
            ["Preventing: seeds", seedText(policies.prevent_seeds)],
            ["Preventing: runs", runs("prevent")],
            ["Rescuing: effect on", TOGGLES.failed_costs_quota.name],
            ["Rescuing: seeds", seedText(policies.rescue_seeds)],
            ["Rescuing: runs", runs("rescue")],
          ]}
        >
          <p>{stuckRule(config)}</p>
          <p>
            In the rescue runs, the run starts with the SDK default and gets stuck. The policy changes{" "}
            {policies.switch_after_burst_end_s} s after the burst ends, and has{" "}
            {policies.rescue_window_s} s to recover.
          </p>
          <p>
            Random 5&nbsp;s Retry-After jitter let admission control rescue the system, while
            static caps (10% to 50%) stayed below normal throughput; a temporary 25% cap for
            30&nbsp;s that is then released rescued 4 of 5 runs.
          </p>
        </Method>
      }
    >
      <ShareTable
        caption="Runs that stayed stuck, by retry policy"
        rows={policyLabels([
          "retry_budget",
          "circuit_breaker",
          "admission_control",
          "no_retry",
          "backoff_jitter",
          "sdk_default",
        ])}
        columns={[
          ["prevent", "Preventing: in place before the burst"],
          ["rescue", "Rescuing: switched to while stuck"],
        ]}
        cellAt={(policy, test) => cells.find((c) => c.policy === policy && c.test === test)}
        emptyLabel={(policy, test) =>
          policy === "sdk_default" && test === "rescue" ? "Starts here" : "Not run"
        }
        emptyTitle={(policy, test) =>
          policy === "sdk_default" && test === "rescue"
            ? "Every run starts stuck on this policy."
            : undefined
        }
      />
    </Finding>
  );
}

interface FindingProps {
  number: string;
  headline: string;
  sentence: string;
  replay: Replay;
  replayLabel: string;
  method: ReactNode;
  /** The figure. */
  children: ReactNode;
}

function Finding({ number, headline, sentence, replay, replayLabel, method, children }: FindingProps) {
  const id = `finding-${number}`;
  return (
    <section aria-labelledby={id}>
      <header className="finding-band">
        <p aria-hidden="true">{number}</p>
        <h2 id={id}>{headline}</h2>
      </header>
      <div className="finding-body">
        {children}
        <div className="finding-text">
          <p>{sentence}</p>
          <Link className="replay-link" to={labPath(replay)}>
            {replayLabel} →
          </Link>
          <p className="small">or click any cell to replay that case.</p>
          <details>
            <summary className="disclosure">
              How we measured
              <Icon name="chevronDown" />
            </summary>
            {method}
          </details>
        </div>
      </div>
    </section>
  );
}

function Method({ facts, children }: { facts: [string, ReactNode][]; children: ReactNode }) {
  return (
    <div className="method">
      <dl className="detail-list">
        {facts.map(([name, value]) => (
          <div key={name}>
            <dt>{name}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
      {children}
      <p>
        <a href={EXPERIMENTS_URL}>All experiments on GitHub</a>
      </p>
    </div>
  );
}

function Validation() {
  return (
    <section className="finding" aria-labelledby="finding-05">
      <header className="finding-band">
        <div className="finding-head">
          <p className="label">Finding 05</p>
          <h2 id="finding-05">What changed after testing real providers</h2>
        </div>
      </header>
      <div className="finding-body">
        <div className="finding-figure">
          <ul>
            <li>
              Rejected requests that still count against your rate limit are the main cause of
              collapse. A key cooldown, where the provider locks your API key after too many
              rejections, can also cause it. With neither, the system recovered on its own.
            </li>
            <li>
              We measured Groq&apos;s free tier, and it doesn&apos;t count rejections. OpenAI&apos;s
              docs say OpenAI does. Gemini&apos;s free tier kept accepting requests even while we
              stayed over its limit.
            </li>
            <li>
              The danger is retries that land after capacity comes back. A fixed Retry-After keeps
              sending retry waves; retries that give up early don&apos;t.
            </li>
            <li>
              Stacking retry layers (the SDK plus your own retry loop) was the worst setup we
              tested. Pacing requests or a shared retry budget kept things healthy.
            </li>
            <li>
              Once stuck, a shared retry budget recovers fully. Cutting traffic hard and then
              letting go is another way out. A circuit breaker, and load shedding with jittered
              retry delays, also rescued every stuck run we tested.
            </li>
          </ul>
        </div>
        <div className="finding-copy">
          <p className="finding-sentence">
            Retry storms can keep an LLM app stuck long after the provider recovers, especially
            when rejected requests still count against your rate limit. OpenAI says they do. Groq
            doesn&apos;t count them, and Gemini kept accepting requests even while we stayed over
            its limit. Check your provider, and test your app.
          </p>
          <p>
            Full numbers and methods are on <a href={EXPERIMENTS_URL}>GitHub</a>.
          </p>
        </div>
      </div>
    </section>
  );
}

function policyLabels(names: string[]): [string, string][] {
  return names.map((name) => [name, POLICIES[name]]);
}

function burstText(config: FindingsData["config"]): string {
  return `${percent(config.burst_capacity_fraction)} capacity for ${config.burst_duration_s} s`;
}

function seedText(seeds: number[]): string {
  return `${seeds[0]} to ${seeds[seeds.length - 1]}`;
}

function stuckRule(config: FindingsData["config"]): string {
  return (
    `Stuck means that goodput did not get back to ${percent(config.recovered_threshold)} ` +
    `of normal within ${config.metastable_timeout_s} s after the burst.`
  );
}

/** Cells where a model and at least half of the runs agree. */
function correctText(cells: BoundaryCell[], model: "simple_formula" | "fluid_model"): string {
  const correct = cells.filter((cell) => cell[model] === cell.stuck / cell.runs >= 0.5);
  return `${correct.length} of ${cells.length} cells`;
}
