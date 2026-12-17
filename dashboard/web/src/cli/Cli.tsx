import { useState } from "react";
import { useLoaderData } from "react-router";
import "../how-it-works/how-it-works.css";
import "./cli.css";

interface CliExampleData {
  setup_yaml: string;
  markdown: string;
}

export async function loadCliExample(): Promise<CliExampleData> {
  const res = await fetch("/static/cli-example.json");
  if (!res.ok) throw new Error(`/static/cli-example.json: ${res.status}`);
  return res.json();
}

const INSTALL_CMD = "pip install -e .";
const RUN_CMD = "python -m tippingpoint.analyze examples/default_setup.yaml --out report.md";

const SETUP_FIELDS: [string, string][] = [
  ["rpm_limit", "Provider request-per-minute limit (6,000 RPM = 100 req/s)."],
  ["tpm_limit", "Provider token-per-minute limit (7,000,000 TPM)."],
  ["utilization", "Baseline load as a fraction of capacity (0.8 = 80%)."],
  ["calls_per_task", "Sequential LLM calls made by each agent task (5)."],
  ["base_context_tokens", "Prompt size on the first call of a task (500 tokens)."],
  ["context_tokens_per_step", "Tokens added to the prompt on each subsequent call (300)."],
  ["policy", "Retry policy to test against the burst grid (sdk_default)."],
  ["max_retries", "Maximum retries per call allowed by the policy (2)."],
  ["retry_after_s", "Server Retry-After delay in seconds on a 429 response (5.0)."],
  ["failed_costs_quota", "Whether rejected 429 requests still consume quota (true, matching OpenAI)."],
];

const REPORT_GUIDE: [string, string][] = [
  ["1. Tipping point", "Shortest burst duration at each capacity drop where at least 2 of 3 seeds stayed stuck."],
  ["2. Model bracket", "Verdicts from the simple utilization formula and the analytical fluid model, plus whether they agree."],
  ["3. Recommendation", "How retry_budget performed on the exact same 25-cell burst grid."],
  ["4. Validation note & limitations", "Real-HTTP validation summary (E5, E7b/E7c) and modeling assumptions."],
];

export function Cli() {
  const { setup_yaml, markdown } = useLoaderData() as CliExampleData;

  return (
    <>
      <title>CLI · Tipping point</title>
      <header className="hiw-band">
        <h1>CLI</h1>
      </header>

      <article className="hiw-body">
        <section aria-labelledby="sec-what">
          <h2 id="sec-what">What it does</h2>
          <p>
            <code>tippingpoint.analyze</code> takes a YAML description of your workload and provider
            limits and sweeps a 25-cell burst grid in parallel. It reports where your current retry
            policy tips into metastable failure and whether <code>retry_budget</code> prevents it.
          </p>
        </section>

        <section aria-labelledby="sec-install">
          <h2 id="sec-install">Install and run</h2>
          <CommandBlock label="Install package" command={INSTALL_CMD} />
          <CommandBlock label="Run analysis" command={RUN_CMD} />
        </section>

        <section aria-labelledby="sec-setup">
          <h2 id="sec-setup">The setup file</h2>
          <pre className="cli-code">
            <code>{setup_yaml.trimEnd()}</code>
          </pre>
          <dl className="hiw-list cli-fields">
            {SETUP_FIELDS.map(([field, desc]) => (
              <div key={field}>
                <dt>
                  <code>{field}</code>
                </dt>
                <dd>{desc}</dd>
              </div>
            ))}
          </dl>
        </section>

        <section aria-labelledby="sec-report">
          <h2 id="sec-report">Example report</h2>
          <dl className="hiw-list cli-guide">
            {REPORT_GUIDE.map(([part, desc]) => (
              <div key={part}>
                <dt>{part}</dt>
                <dd>{desc}</dd>
              </div>
            ))}
          </dl>
          <pre className="cli-report" aria-label="Generated CLI report">
            <code>{markdown.trimEnd()}</code>
          </pre>
        </section>
      </article>
    </>
  );
}

function CommandBlock({ label, command }: { label: string; command: string }) {
  const [copied, setCopied] = useState(false);

  async function handleCopy() {
    try {
      await navigator.clipboard.writeText(command);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      setCopied(false);
    }
  }

  return (
    <div className="cli-cmd">
      <div className="cli-cmd-head">
        <span>{label}</span>
        <button type="button" className="cli-copy" onClick={handleCopy}>
          {copied ? "Copied" : "Copy"}
        </button>
      </div>
      <pre className="cli-code">
        <code>{command}</code>
      </pre>
    </div>
  );
}
