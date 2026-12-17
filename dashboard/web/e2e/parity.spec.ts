import { expect, test } from "@playwright/test";
import rawFixtures from "./fixtures/parity.json" with { type: "json" };

interface Tick {
  t: number;
  goodput: number;
  baseline: number;
  goodput_ratio: number;
  requests_sent: number;
  capacity: number;
  rate_429: number | null;
  amplification: number | null;
  wasted_request_share: number | null;
  status: string;
  metastable_confirmed: boolean;
  seconds_since_burst_end: number | null;
  events: unknown[];
}

interface Scenario {
  name: string;
  replay: Record<string, unknown>;
  burst_at: number;
  burst_fraction: number;
  burst_duration: number;
  switch_at: number | null;
  switch_policy: string | null;
  ticks: Tick[];
}

const fixtures = rawFixtures as Scenario[];

for (const sc of fixtures) {
  test(`browser worker matches Python engine for ${sc.name}`, async ({ page }) => {
    test.setTimeout(90_000);
    await page.addInitScript(() => {
      const OrigWorker = window.Worker;
      const captured: Tick[] = [];
      (window as unknown as Record<string, unknown>).__parityTicks = captured;
      window.Worker = class extends OrigWorker {
        constructor(url: string | URL, opts?: WorkerOptions) {
          super(url, opts);
          (window as unknown as Record<string, unknown>).__parityWorker = this;
          this.addEventListener("message", (ev: MessageEvent) => {
            if (ev.data?.type === "batch") {
              for (const m of ev.data.messages) {
                if (m.type === "start") captured.push(m.tick);
                else if (m.type === "tick") captured.push(m);
              }
            }
          });
        }
      };
    });

    const replayParam = encodeURIComponent(JSON.stringify(sc.replay));
    await page.goto(`/?replay=${replayParam}`);
    await expect(page.locator(".main-button")).toHaveText("Start", { timeout: 30_000 });

    const totalSteps = sc.ticks.length - 1;
    for (let s = 0; s < totalSteps; s++) {
      if (s === sc.burst_at) {
        await page.evaluate(
          ({ fraction, duration }) => {
            const w = (window as unknown as Record<string, Worker>).__parityWorker;
            w.postMessage({
              type: "command",
              raw: JSON.stringify({ type: "inject_burst", fraction, duration }),
            });
          },
          { fraction: sc.burst_fraction, duration: sc.burst_duration },
        );
      }
      if (sc.switch_at !== null && s === sc.switch_at) {
        await page.evaluate((name) => {
          const w = (window as unknown as Record<string, Worker>).__parityWorker;
          w.postMessage({
            type: "command",
            raw: JSON.stringify({ type: "set_policy", name }),
          });
        }, sc.switch_policy);
      }
      await page.evaluate(() => {
        const w = (window as unknown as Record<string, Worker>).__parityWorker;
        w.postMessage({
          type: "command",
          raw: JSON.stringify({ type: "step", seconds: 1 }),
        });
      });
      await page.waitForFunction(
        (expectedLen) =>
          ((window as unknown as Record<string, Tick[]>).__parityTicks?.length ?? 0) >= expectedLen,
        s + 2,
      );
    }

    const browserTicks = await page.evaluate(
      () => (window as unknown as Record<string, Tick[]>).__parityTicks,
    );
    expect(browserTicks.length).toBe(sc.ticks.length);

    for (let i = 0; i < sc.ticks.length; i++) {
      const py = sc.ticks[i];
      const br = browserTicks[i];
      expect(br.t).toBe(py.t);
      expect(br.status).toBe(py.status);
      expect(br.metastable_confirmed).toBe(py.metastable_confirmed);
      expect(br.requests_sent).toBe(py.requests_sent);
      expect(br.goodput).toBe(py.goodput);
      expect(br.baseline).toBe(py.baseline);
      expect(br.goodput_ratio).toBe(py.goodput_ratio);
      expect(br.capacity).toBe(py.capacity);
      expect(br.rate_429).toBe(py.rate_429);
      expect(br.amplification).toBe(py.amplification);
      expect(br.wasted_request_share).toBe(py.wasted_request_share);
      expect(br.seconds_since_burst_end).toBe(py.seconds_since_burst_end);
      expect(br.events).toEqual(py.events);
    }
  });
}
