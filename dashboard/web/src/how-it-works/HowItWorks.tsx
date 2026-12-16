import "./how-it-works.css";

export function HowItWorks() {
  return (
    <>
      <title>How it works · Tipping point</title>
      <header className="hiw-band">
        <h1>How it works</h1>
      </header>

      <article className="hiw-body">
        <section aria-labelledby="sec-loop">
          <h2 id="sec-loop">The loop</h2>
          <LoopDiagram />
          <p>
            Agents send requests to a rate-limited provider. When a brief capacity drop triggers
            429 rejections, retry policies send those requests again, adding to the arrival rate.
          </p>
          <p>
            When rejected requests still consume quota, fewer new requests succeed, which triggers
            more retries. That feedback loop keeps the system stuck even after the burst ends and
            normal capacity returns.
          </p>
        </section>

        <section aria-labelledby="sec-model">
          <h2 id="sec-model">What we model</h2>
          <dl className="hiw-list">
            <div>
              <dt>Provider</dt>
              <dd>
                6,000 RPM and 7,000,000 TPM limits enforced with 1 s token buckets; 429 responses
                take 0.05 s and return a 5 s <code>Retry-After</code>.
              </dd>
            </div>
            <div>
              <dt>Agents</dt>
              <dd>
                Poisson task arrivals at 80% baseline utilization; each task makes 5 calls with
                growing context (500 + 300 tokens per step) under a 60 s deadline.
              </dd>
            </div>
            <div>
              <dt>Bursts</dt>
              <dd>
                Provider capacity drops to a set fraction (default 20%) for a set duration (default
                30 s), then returns to 100%.
              </dd>
            </div>
          </dl>
        </section>

        <section aria-labelledby="sec-policies">
          <h2 id="sec-policies">Retry policies</h2>
          <dl className="hiw-list">
            <div>
              <dt>No retries</dt>
              <dd>Never retries a failed call.</dd>
            </div>
            <div>
              <dt>Immediate retries</dt>
              <dd>Retries at once (0 s delay) without limit until the 60 s task deadline.</dd>
            </div>
            <div>
              <dt>SDK default</dt>
              <dd>
                Up to 2 retries; honors <code>Retry-After</code> (5 s) or exponential backoff
                (0.5 s, 1 s, capped at 8 s).
              </dd>
            </div>
            <div>
              <dt>Backoff with jitter</dt>
              <dd>
                Up to 5 retries; uniform random delay up to min(2^(attempt − 1), 30) s, floored at{" "}
                <code>Retry-After</code>.
              </dd>
            </div>
            <div>
              <dt>Retry budget</dt>
              <dd>
                SDK default delays, but drops a retry if it would push retries above 10% of requests
                in the last 10 s.
              </dd>
            </div>
            <div>
              <dt>Circuit breaker</dt>
              <dd>
                SDK default delays; opens for 10 s when 10 s failures reach 50% (min 20 results),
                then probes 1 in 10 tasks.
              </dd>
            </div>
            <div>
              <dt>Admission control</dt>
              <dd>
                SDK default delays; sheds newly arrived tasks with probability equal to the 10 s 429
                rate.
              </dd>
            </div>
          </dl>
        </section>

        <section aria-labelledby="sec-stuck">
          <h2 id="sec-stuck">What keeps it stuck</h2>
          <dl className="hiw-list">
            <div>
              <dt>Failed requests cost quota</dt>
              <dd>
                Rejected 429 requests still deduct from RPM and TPM buckets (down to a 1-minute debt
                floor), as documented in{" "}
                <a
                  href="https://help.openai.com/en/articles/5955598-api-rate-limits"
                  target="_blank"
                  rel="noreferrer"
                >
                  OpenAI’s rate-limit guide
                </a>
                .
              </dd>
            </div>
            <div>
              <dt>Key cooldown</dt>
              <dd>
                When at least 50% of requests in a 10 s window return 429 (minimum 50 requests), the
                API key locks for 15 s.
              </dd>
            </div>
            <div>
              <dt>Context growth</dt>
              <dd>
                Each retry appends the error message (100 tokens by default) to the prompt, raising
                token consumption and latency.
              </dd>
            </div>
          </dl>
        </section>

        <section aria-labelledby="sec-lab">
          <h2 id="sec-lab">How to read the lab</h2>
          <dl className="hiw-list">
            <div>
              <dt>Goodput &amp; baseline</dt>
              <dd>
                Goodput is completed tasks per second. Baseline is the mean goodput over the 60 s
                before a burst; “% of normal” compares 30 s rolling goodput to that baseline.
              </dd>
            </div>
            <div>
              <dt>Live status</dt>
              <dd>
                <code>HEALTHY</code> at 90% or more of baseline (and always before the first burst);{" "}
                <code>STUCK</code> below 50% at least 30 s after burst end; <code>DEGRADED</code> in
                between.
              </dd>
            </div>
            <div>
              <dt>Research 300 s rule</dt>
              <dd>
                In Findings and <code>metastable_confirmed</code>, a run is metastable if rolling 10
                s goodput fails to reach 90% within 300 s after the burst ends (or ends below 50%
                over the last 120 s).
              </dd>
            </div>
          </dl>
        </section>

        <section aria-labelledby="sec-research">
          <h2 id="sec-research">Research basis</h2>
          <ul className="hiw-bullets">
            <li>
              <a
                href="https://doi.org/10.1145/3458336.3465286"
                target="_blank"
                rel="noreferrer"
              >
                Bronson et al., HotOS ’21
              </a>{" "}
              — The stable → vulnerable → metastable lifecycle and deadline-abandoned work.
            </li>
            <li>
              <a
                href="https://www.usenix.org/conference/osdi22/presentation/huang-lexiang"
                target="_blank"
                rel="noreferrer"
              >
                Huang et al., OSDI ’22
              </a>{" "}
              — Capacity-drop triggers and workload/capacity amplification taxonomy used in our
              effect isolation.
            </li>
            <li>
              <a
                href="https://doi.org/10.1145/3713082.3730380"
                target="_blank"
                rel="noreferrer"
              >
                Alvaro / Isaacs et al., HotOS ’25
              </a>{" "}
              — Combining discrete-event simulation with analytical models to bracket tipping
              thresholds.
            </li>
            <li>
              <a
                href="https://arxiv.org/pdf/2611.13412"
                target="_blank"
                rel="noreferrer"
              >
                “Bursts That Outlast Themselves” (2026)
              </a>{" "}
              — Metastability at the inference serving layer; we study the client and gateway layer
              instead.
            </li>
            <li>
              <a
                href="https://arxiv.org/pdf/2608.25403"
                target="_blank"
                rel="noreferrer"
              >
                “Retry Amplification in Distributed Systems” (2026)
              </a>{" "}
              — The retry amplification metric (requests sent ÷ unique requests) and retry
              budgeting.
            </li>
          </ul>
        </section>

        <section aria-labelledby="sec-limits">
          <h2 id="sec-limits">Limitations</h2>
          <ul className="hiw-bullets">
            <li>Simulation only: runs on a SimPy virtual clock, not live HTTP calls.</li>
            <li>Single provider: no multi-provider routing or failover.</li>
            <li>Output tokens are not modeled; only input/context tokens count toward TPM.</li>
            <li>
              1 s token buckets are documented as possible by OpenAI, but remain stricter than a
              60 s sliding window.
            </li>
            <li>
              The live <code>STUCK</code> badge triggers 30 s after a burst, faster than the 300 s
              research definition.
            </li>
            <li>
              Zero normal-load overhead was measured at 80% utilization and may differ closer to
              100% load.
            </li>
          </ul>
        </section>
      </article>
    </>
  );
}

function LoopDiagram() {
  return (
    <figure className="hiw-diagram">
      <svg
        viewBox="0 0 640 310"
        role="img"
        aria-labelledby="loop-diagram-title loop-diagram-desc"
      >
        <title id="loop-diagram-title">Feedback loop keeping the system stuck</title>
        <desc id="loop-diagram-desc">
          Agents send requests to the provider rate limit, which returns 429. Retries feed a lemon
          loop: rejected requests still cost quota, fewer requests succeed, causing more retries.
        </desc>

        <defs>
          <marker
            id="arrow-ink"
            viewBox="0 0 10 10"
            refX="8"
            refY="5"
            markerWidth="6"
            markerHeight="6"
            orient="auto-start-reverse"
          >
            <path d="M 0 1 L 10 5 L 0 9 z" className="diag-arrow-ink" />
          </marker>
          <marker
            id="arrow-lemon"
            viewBox="0 0 10 10"
            refX="8"
            refY="5"
            markerWidth="6"
            markerHeight="6"
            orient="auto-start-reverse"
          >
            <path d="M 0 1 L 10 5 L 0 9 z" className="diag-arrow-lemon" />
          </marker>
        </defs>

        {/* Top row: Agents -> Provider rate limit -> 429 */}
        <rect x="12" y="20" width="164" height="52" className="diag-box" />
        <text x="94" y="51" textAnchor="middle" className="diag-label">
          Agents send requests
        </text>

        <line x1="176" y1="46" x2="228" y2="46" className="diag-line" markerEnd="url(#arrow-ink)" />

        <rect x="234" y="20" width="184" height="52" className="diag-box" />
        <text x="326" y="51" textAnchor="middle" className="diag-label">
          Provider rate limit
        </text>

        <line x1="418" y1="46" x2="470" y2="46" className="diag-line" markerEnd="url(#arrow-ink)" />

        <rect x="476" y="20" width="152" height="52" className="diag-box diag-lemon" />
        <text x="552" y="51" textAnchor="middle" className="diag-label diag-label-lemon">
          429 rejected
        </text>

        {/* Down to Retries */}
        <line
          x1="552"
          y1="72"
          x2="552"
          y2="122"
          className="diag-line-lemon"
          markerEnd="url(#arrow-lemon)"
        />

        {/* Lemon feedback loop region */}
        <rect x="12" y="128" width="616" height="164" className="diag-loop-frame" />
        <text x="24" y="150" className="diag-tag">
          Sustaining loop
        </text>

        {/* Retries -> Rejected requests still cost quota -> Fewer requests succeed -> More retries */}
        <rect x="476" y="164" width="136" height="52" className="diag-box diag-lemon" />
        <text x="544" y="195" textAnchor="middle" className="diag-label diag-label-lemon">
          Retries
        </text>

        <line
          x1="476"
          y1="190"
          x2="424"
          y2="190"
          className="diag-line-lemon"
          markerEnd="url(#arrow-lemon)"
        />

        <rect x="216" y="164" width="202" height="52" className="diag-box diag-lemon" />
        <text x="317" y="186" textAnchor="middle" className="diag-label diag-label-lemon">
          Rejected requests
        </text>
        <text x="317" y="204" textAnchor="middle" className="diag-label diag-label-lemon">
          still cost quota
        </text>

        <line
          x1="216"
          y1="190"
          x2="164"
          y2="190"
          className="diag-line-lemon"
          markerEnd="url(#arrow-lemon)"
        />

        <rect x="24" y="164" width="134" height="52" className="diag-box diag-lemon" />
        <text x="91" y="186" textAnchor="middle" className="diag-label diag-label-lemon">
          Fewer requests
        </text>
        <text x="91" y="204" textAnchor="middle" className="diag-label diag-label-lemon">
          succeed
        </text>

        {/* Bottom return path: Fewer requests succeed -> More retries -> back to Provider */}
        <path
          d="M 91 216 L 91 262 L 544 262 L 544 222"
          fill="none"
          className="diag-line-lemon"
          markerEnd="url(#arrow-lemon)"
        />
        <rect x="252" y="244" width="136" height="32" className="diag-box diag-lemon" />
        <text x="320" y="265" textAnchor="middle" className="diag-label diag-label-lemon">
          More retries
        </text>

        {/* Retries back up to Provider rate limit */}
        <path
          d="M 510 164 L 510 104 L 326 104 L 326 78"
          fill="none"
          className="diag-line"
          markerEnd="url(#arrow-ink)"
        />
      </svg>
    </figure>
  );
}
