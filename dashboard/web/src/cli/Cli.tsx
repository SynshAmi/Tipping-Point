import { useState } from "react";
import "../how-it-works/how-it-works.css";
import "./cli.css";

const INSTALL_CMD =
  "git clone https://github.com/SynshAmi/Tipping-Point && cd Tipping-Point && pip install -e .";

const ENV_CMDS = [
  "export GROQ_API_KEY=your-key   # macOS / Linux",
  "set GROQ_API_KEY=your-key      # Windows",
];

const PROBE_CMD =
  "tippingpoint probe \\\n  --base-url https://api.groq.com/openai/v1 \\\n  --model qwen/qwen3.8-27b \\\n  --key-env GROQ_API_KEY \\\n  --out results/probe.csv";

const PROBE_OUTPUT = `P1: {'n_sent': 42, 'reqs_before_429': 13, 'first_429_at_s': 20.88, 'n_429': 22}
P2: {'idle_times_s': [3.52, 3.5, 3.52], 'hammer_times_s': [3.5, 3.53, 3.52],
     'hammer_200s': [1, 1, 1], 'hammer_s': 6.0} total_reqs: 135
Rejections count against the limit: no
Closest limiter mode: bucket_free`;

const CHAOS_CMD =
  "tippingpoint chaos \\\n  --mode openai-documented \\\n  --rpm 600 --port 8080 \\\n  --fault burst --at 60 --duration 10 --depth 0.1";

const CHAOS_CLIENT = 'OpenAI(base_url="http://localhost:8080/v1", api_key="test")';

const REPORT_CMD = "curl localhost:8080/report";
const EXAMPLE_REPORT = `{
  "elapsed_s": 180.0,
  "wire_attempts": 1344,
  "successes": 1222,
  "attempts_per_success": 1.1,
  "x_stainless_retry_count": { "0": 1180, "1": 140, "2": 24 },
  "retries_wasted_on_non_retryable_429s": 0,
  "baseline_goodput_rps": 8.0,
  "after_fault_goodput_rps": 7.9,
  "time_to_recover_s": 12.0,
  "verdict": "HEALTHY"
}`;

const GATEWAY_CMDS = [
  "set GATEWAY_UPSTREAM_URL=http://127.0.0.1:8080",
  "python -m uvicorn gateway.app:app --port 8002 --workers 1",
];

const GATEWAY_PROTECT_CMD =
  'curl -X POST http://127.0.0.1:8002/admin/policy -H "Content-Type: application/json" -d "{\\"name\\": \\"retry_budget\\"}"';

const GATEWAY_CLIENT = 'OpenAI(base_url="http://127.0.0.1:8002/v1", api_key="your-key")';
const GATEWAY_CHECK = "curl localhost:8002/admin/stats";

function TerminalBlock({
  commands,
  output,
  label,
}: {
  commands: string[];
  output?: string;
  label?: string;
}) {
  const [copied, setCopied] = useState(false);
  const copyText = commands.join("\n");

  function handleCopy() {
    navigator.clipboard?.writeText(copyText).then(() => {
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    });
  }

  return (
    <div className="cli-term">
      <div className="cli-term-bar">
        <span>terminal</span>
        <button type="button" className="cli-copy" onClick={handleCopy}>
          {copied ? "Copied" : "Copy"}
        </button>
      </div>
      <pre className="cli-term-body" aria-label={label}>
        <code>
          {commands.map((cmd, i) => (
            <span key={i}>
              <span className="cli-prompt" aria-hidden="true">
                {"$ "}
              </span>
              {cmd}
              {"\n"}
            </span>
          ))}
          {output && <span className="cli-output">{output}</span>}
        </code>
      </pre>
    </div>
  );
}

export function Cli() {
  return (
    <>
      <title>Use it · Tipping point</title>
      <header className="hiw-band">
        <h1>Use it</h1>
      </header>

      <article className="hiw-body">
        <section aria-labelledby="sec-probe">
          <h2 id="sec-probe">tippingpoint probe</h2>
          <p>
            Find out how your provider&apos;s rate limit really works: how long its window is,
            whether rejected requests count against your limit, and what retry headers it sends.
          </p>
          <ol className="cli-steps">
            <li>
              <strong>Install.</strong> Clone the repository and install the package locally.
              <TerminalBlock commands={[INSTALL_CMD]} />
            </li>
            <li>
              <strong>Set your API key.</strong> Export it as an environment variable before running
              the probe.
              <TerminalBlock commands={ENV_CMDS} />
            </li>
            <li>
              <strong>Run the probe.</strong> Point it at your provider&apos;s base URL and model.
              <TerminalBlock commands={[PROBE_CMD]} />
            </li>
            <li>
              <strong>Read the result.</strong> The summary shows how many requests succeeded before
              throttling, whether rejections count, and the closest limiter mode. If the measurements
              disagree, it says inconclusive. This example ran against the groq-measured fake
              provider.
              <TerminalBlock commands={[]} output={PROBE_OUTPUT} label="Example probe output" />
            </li>
          </ol>
        </section>

        <section aria-labelledby="sec-chaos">
          <h2 id="sec-chaos">tippingpoint chaos</h2>
          <p>
            Run a fake LLM provider on your machine, point your real app at it, and hit it with a
            rate-limit burst. You get a verdict: did your app recover, how many retries it wasted,
            and how long it took.
          </p>
          <ol className="cli-steps">
            <li>
              <strong>Install.</strong> Clone and install if you haven&apos;t already.
              <TerminalBlock commands={[INSTALL_CMD]} />
            </li>
            <li>
              <strong>Start the fake provider.</strong> Pick a provider preset and a fault schedule.
              Other presets: groq-measured, gemini-measured. Other faults: spend-cap,
              missing-retry-after.
              <TerminalBlock commands={[CHAOS_CMD]} />
            </li>
            <li>
              <strong>Point your app at it.</strong> Change your OpenAI client base URL to the local
              proxy.
              <TerminalBlock commands={[CHAOS_CLIENT]} />
            </li>
            <li>
              <strong>Run your app as usual.</strong> The burst hits 60 s in.
            </li>
            <li>
              <strong>Get the verdict.</strong> Fetch the report endpoint (or stop the process) to
              see attempts, wasted retries, recovery time, and status.
              <TerminalBlock
                commands={[REPORT_CMD]}
                output={EXAMPLE_REPORT}
                label="Example chaos report"
              />
            </li>
          </ol>
        </section>

        <section aria-labelledby="sec-gateway">
          <h2 id="sec-gateway">Gateway</h2>
          <p>
            A small proxy between your app and your provider. It keeps retries to a fixed share of
            traffic and stops retrying errors that can never succeed, like an empty account. Your app
            only changes its base URL.
          </p>
          <ol className="cli-steps">
            <li>
              <strong>Start the gateway.</strong> Set your upstream URL and launch the proxy.
              <TerminalBlock commands={GATEWAY_CMDS} />
            </li>
            <li>
              <strong>Turn on the retry budget.</strong> The gateway starts by forwarding every
              request, so the budget is off until you run this. Until then it only stops retries of
              billing errors. Run it again after every restart.
              <TerminalBlock commands={[GATEWAY_PROTECT_CMD]} />
            </li>
            <li>
              <strong>Point your app at http://127.0.0.1:8002/v1.</strong> No other code changes are
              needed.
              <TerminalBlock commands={[GATEWAY_CLIENT]} />
            </li>
            <li>
              <strong>Check it&apos;s working.</strong> Query the stats endpoint for forwarded
              requests, shed retries, and upstream rejections.
              <TerminalBlock commands={[GATEWAY_CHECK]} />
            </li>
          </ol>
        </section>

        <section className="cli-legacy" aria-labelledby="sec-legacy">
          <p id="sec-legacy" className="cli-legacy-label">
            Simulation sweep CLI (legacy):
          </p>
          <pre className="cli-legacy-code">
            <code>python -m tippingpoint.analyze examples/default_setup.yaml --out report.md</code>
          </pre>
        </section>
      </article>
    </>
  );
}
