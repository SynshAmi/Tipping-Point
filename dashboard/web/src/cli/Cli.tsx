import { useState } from "react";
import "../how-it-works/how-it-works.css";
import "./cli.css";

const PROBE_LINES = [
  "pip install -e .",
  "tippingpoint probe \\\n  --base-url https://api.groq.com/openai/v1 \\\n  --model qwen/qwen3.8-27b \\\n  --key-env GROQ_API_KEY \\\n  --out results/probe.csv",
];

const CHAOS_LINES = [
  "pip install -e .",
  "tippingpoint chaos \\\n  --mode openai-documented \\\n  --rpm 600 --port 8080 \\\n  --fault burst --at 60 --duration 10 --depth 0.1",
];

const GATEWAY_LINES = [
  "set GATEWAY_UPSTREAM_URL=http://127.0.0.1:8080",
  "python -m uvicorn gateway.app:app --port 8002 --workers 1",
];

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
            Measure your real provider’s rate-limit window, whether <code>429</code> rejections
            count against your rate limit, and its <code>Retry-After</code> and{" "}
            <code>x-ratelimit-*</code> headers.
          </p>
          <TerminalBlock commands={PROBE_LINES} />
        </section>

        <section aria-labelledby="sec-chaos">
          <h2 id="sec-chaos">tippingpoint chaos</h2>
          <p>
            Test your real app against a local OpenAI-compatible provider with presets (
            <code>openai-documented</code>, <code>groq-measured</code>, <code>gemini-measured</code>)
            and fault injection (<code>burst</code>, <code>spend-cap</code>,{" "}
            <code>missing-retry-after</code>). Prints a verdict on <code>Ctrl+C</code> or{" "}
            <code>GET /report</code>.
          </p>
          <TerminalBlock commands={CHAOS_LINES} />
        </section>

        <section aria-labelledby="sec-gateway">
          <h2 id="sec-gateway">Gateway</h2>
          <p>
            Run the OpenAI-compatible proxy in front of your provider to cap retries at 10% and stop
            wasted retries on non-retryable <code>429</code>s. Point your OpenAI SDK{" "}
            <code>base_url</code> at <code>http://127.0.0.1:8002/v1</code>.
          </p>
          <TerminalBlock commands={GATEWAY_LINES} />
        </section>

        <section aria-labelledby="sec-report">
          <h2 id="sec-report">Example /report output</h2>
          <TerminalBlock
            commands={[REPORT_CMD]}
            output={EXAMPLE_REPORT}
            label="Example chaos report"
          />
          <p className="cli-legacy">
            Simulation sweep CLI (legacy):{" "}
            <code>python -m tippingpoint.analyze examples/default_setup.yaml --out report.md</code>
          </p>
        </section>
      </article>
    </>
  );
}
