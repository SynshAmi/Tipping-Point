import { expect, type Page, test } from "@playwright/test";

const SPAN_S = 300;

const button = (page: Page, name: string) => page.getByRole("button", { name, exact: true });
const main = (page: Page) => page.locator(".main-button");
const speeds = (page: Page) => page.getByRole("group", { name: "Speed" });
const steps = (page: Page) => page.getByRole("group", { name: "Step" });
const forward = (page: Page) => page.getByRole("button", { name: /^Step forward/ });
const back = (page: Page) => page.getByRole("button", { name: /^Step back/ });

/** The clock in seconds. */
async function time(page: Page): Promise<number> {
  const text = (await page.locator(".elapsed").textContent()) ?? "";
  const [, minutes, seconds] = text.match(/(\d\d):(\d\d) \//)!;
  return Number(minutes) * 60 + Number(seconds);
}

async function expectStopped(page: Page) {
  const before = await time(page);
  await page.waitForTimeout(2000);
  expect(await time(page)).toBe(before);
}

async function runTo(page: Page, seconds: number) {
  await expect.poll(() => time(page), { timeout: 30_000 }).toBeGreaterThanOrEqual(seconds);
}

async function expectReady(page: Page) {
  await expect(main(page)).toHaveText("Start");
  expect(await time(page)).toBe(0);
  await expect(page.locator(".hero .recharts-line-curve, .burst-band, .stuck-band")).toHaveCount(0);
  await expectStopped(page);
}

/** Where the bands, lines and markers end, and the clock, in the same frame. */
async function drawnUntil(page: Page) {
  return page.evaluate(() => {
    const [, m, s] = document.querySelector(".elapsed")!.textContent!.match(/(\d\d):(\d\d) \//)!;
    const clock = Number(m) * 60 + Number(s);
    const plot = document.querySelector(".hero .click-target")!.getBoundingClientRect();
    const labels = [...document.querySelectorAll(".hero .recharts-xAxis-tick-labels text")];
    const last = labels.at(-1)!;
    const [lastM, lastS] = last.textContent!.split(":").map(Number);
    const box = last.getBoundingClientRect();
    const pxPerSecond = (box.x + box.width / 2 - plot.x) / (lastM * 60 + lastS);
    const drawn = [
      ...document.querySelectorAll(
        ".hero .stuck-band rect, .hero .burst-band path, .hero .recharts-line-curve, .hero .marker",
      ),
    ].map((el) => {
      const { right } = el.getBoundingClientRect();
      return (right - plot.x) / pxPerSecond;
    });
    return { clock, until: Math.max(...drawn) };
  });
}

async function expectClipped(page: Page) {
  const { clock, until } = await drawnUntil(page);
  expect(until).toBeLessThanOrEqual(clock + 1); // half a line width
}

/** Immediate retries with a deep burst: slow to simulate, and stuck for good. */
async function startStorm(page: Page) {
  await page.getByLabel("Retry policy").selectOption("naive");
  await button(page, "Inject burst").click();
  await main(page).click();
  await runTo(page, 3);
  await main(page).click();
  await expect(main(page)).toHaveText("Resume");
}

test.beforeEach(async ({ page }) => {
  await page.goto("/");
  await expect(main(page)).toHaveText("Start", { timeout: 30_000 });
});

test("waits for Start", async ({ page }) => {
  await expect(button(page, "Reset")).toHaveAttribute("aria-disabled", "true");
  await expect(speeds(page)).toBeHidden();
  await expect(steps(page)).toBeHidden();
  await expectReady(page);
  await main(page).click();
  await expect(main(page)).toHaveText("Pause");
  await runTo(page, 2);
});

test("pause stops the clock and resume goes on at the same speed", async ({ page }) => {
  await main(page).click();
  await button(page, "20×").click();
  await runTo(page, 10);
  await main(page).click();
  await expect(main(page)).toHaveText("Resume");
  await expectStopped(page);
  const paused = await time(page);
  await main(page).click();
  await expect(main(page)).toHaveText("Pause");
  await expect(button(page, "20×")).toHaveAttribute("aria-pressed", "true");
  await runTo(page, paused + 20);
});

for (const mode of ["running", "paused"]) {
  test(`reset while ${mode} goes to ready`, async ({ page }) => {
    await main(page).click();
    await button(page, "Inject burst").click();
    await runTo(page, 5);
    if (mode === "paused") {
      await main(page).click();
      await expect(main(page)).toHaveText("Resume");
    }
    await button(page, "Reset").click();
    await expectReady(page);
  });
}

test("speed and step controls swap without moving anything", async ({ page }) => {
  const places = () =>
    page.evaluate(() =>
      [".main-button", ".elapsed", ".mode-slot", "#policy", ".inject"].map((selector) => {
        const { x, y, width } = document.querySelector(selector)!.getBoundingClientRect();
        return [x, y, width];
      }),
    );
  // The text is wider in the fallback font.
  await page.evaluate(() => document.fonts.ready);
  const ready = await places();
  await main(page).click();
  await expect(speeds(page)).toBeVisible();
  await expect(steps(page)).toBeHidden();
  await expect(forward(page)).toBeHidden();
  await expect(back(page)).toBeHidden();
  expect(await places()).toEqual(ready);

  await main(page).click();
  await expect(steps(page)).toBeVisible();
  await expect(forward(page)).toBeVisible();
  await expect(back(page)).toBeVisible();
  await expect(speeds(page)).toBeHidden();
  expect(await places()).toEqual(ready);
});

test("steps by exactly 1, 5 and 30 seconds", async ({ page }) => {
  await main(page).click();
  await runTo(page, 2);
  await main(page).click();
  await expect(main(page)).toHaveText("Resume");
  let now = await time(page);
  for (const size of [1, 5, 30]) {
    await button(page, `${size} s`).click();
    await forward(page).click();
    now += size;
    await expect.poll(() => time(page)).toBe(now);
    await expectStopped(page);
  }
  await back(page).click();
  expect(await time(page)).toBe(now - 30);
  await button(page, "Back to live").click();
  expect(await time(page)).toBe(now);
  await expect(main(page)).toHaveText("Resume");
});

test("the keyboard follows the mode", async ({ page }) => {
  await page.keyboard.press("ArrowRight");
  await page.keyboard.press("r");
  await expectReady(page);

  await page.keyboard.press("Space");
  await expect(main(page)).toHaveText("Pause");
  await page.keyboard.press("ArrowLeft");
  await expect(main(page)).toHaveText("Pause");
  await runTo(page, 3);

  await page.keyboard.press("Space");
  await expect(main(page)).toHaveText("Resume");
  const now = await time(page);
  await page.keyboard.press("ArrowRight");
  await expect.poll(() => time(page)).toBe(now + 1);
  await page.keyboard.press("ArrowLeft");
  expect(await time(page)).toBe(now);

  await page.keyboard.press("r");
  await expectReady(page);
});

test("clicking Pause and Resume quickly ends in one consistent mode", async ({ page }) => {
  await main(page).click();
  for (let i = 0; i < 10; i++) await main(page).click({ delay: 0 });
  await page.waitForTimeout(500);
  if ((await main(page).textContent()) === "Pause") {
    const now = await time(page);
    await runTo(page, now + 3);
    await main(page).click();
  }
  await expect(main(page)).toHaveText("Resume");
  await expectStopped(page);
  await main(page).click();
  await runTo(page, (await time(page)) + 3);
});

test("Run again starts over at the end", async ({ page }) => {
  test.setTimeout(60_000);
  await main(page).click();
  await main(page).click();
  await button(page, "30 s").click();
  for (let i = 0; i < 40; i++) await forward(page).click();
  await expect(main(page)).toHaveText("Run again", { timeout: 30_000 });
  expect(await time(page)).toBe(1200);
  await expect(speeds(page)).toBeHidden();

  // The past stays open after the end.
  await expect(forward(page)).toHaveAttribute("aria-disabled", "true");
  await back(page).click();
  expect(await time(page)).toBe(1170);
  await page.keyboard.press("ArrowRight");
  expect(await time(page)).toBe(1200);
  const plot = page.locator(".hero .click-target");
  const { width } = (await plot.boundingBox())!;
  await plot.click({ position: { x: width / 2, y: 40 } });
  expect(await time(page)).toBe(600);
  await button(page, "Back to end").click();
  expect(await time(page)).toBe(1200);
  await expect(main(page)).toHaveText("Run again");

  await main(page).click();
  await expect(main(page)).toHaveText("Pause");
  await runTo(page, 2);
  expect(await time(page)).toBeLessThan(60);
});

test("resume and pause interrupt a slow step", async ({ page }) => {
  test.setTimeout(60_000);
  await startStorm(page);
  await button(page, "30 s").click();
  await forward(page).click();
  await main(page).click(); // used to be ignored until the step was done
  await expect(main(page)).toHaveText("Pause", { timeout: 1000 });
  await main(page).click();
  await expect(main(page)).toHaveText("Resume", { timeout: 1000 });
  await expectStopped(page);
});

test("nothing is drawn past the clock", async ({ page }) => {
  test.setTimeout(90_000);
  await startStorm(page);
  await button(page, "30 s").click();
  for (let i = 0; i < 4; i++) await forward(page).click();
  for (let i = 0; i < 10; i++) {
    await expectClipped(page); // while the steps run
    await page.waitForTimeout(100);
  }
  await runTo(page, 123);
  await expect(page.locator(".stuck-band")).not.toHaveCount(0);
  await expectClipped(page);

  await button(page, "5 s").click();
  for (let i = 0; i < 4; i++) {
    await back(page).click();
    await expectClipped(page);
  }
  const plot = page.locator(".hero .click-target");
  const { width } = (await plot.boundingBox())!;
  await plot.click({ position: { x: (width * 60) / SPAN_S, y: 40 } });
  expect(await time(page)).toBe(60);
  await expectClipped(page);

  await button(page, "Back to live").click();
  await main(page).click();
  await runTo(page, 125);
  await expectClipped(page);
});

test("controls used while viewing the past apply at the live time", async ({ page }) => {
  await main(page).click();
  await runTo(page, 10);
  await main(page).click();
  await expect(main(page)).toHaveText("Resume");
  const live = await time(page);
  await button(page, "5 s").click();
  await back(page).click();
  expect(await time(page)).toBe(live - 5);
  await page.getByLabel("Retry policy").selectOption("retry_budget");
  expect(await time(page)).toBe(live);
  await expect(page.getByLabel("Retry policy")).toHaveValue("retry_budget");
  await expect(main(page)).toHaveText("Resume");
});

test.describe("with a broken connection", () => {
  test.beforeEach(async ({ page }) => {
    await page.addInitScript(() => {
      const OrigWorker = window.Worker;
      (window as unknown as Record<string, unknown>).__dropCommand = null;
      (window as unknown as Record<string, unknown>).__injectTick = null;
      window.Worker = class extends OrigWorker {
        constructor(url: string | URL, opts?: WorkerOptions) {
          super(url, opts);
          const origPost = this.postMessage.bind(this);
          this.postMessage = (data: unknown) => {
            const filter = (window as unknown as Record<string, ((d: unknown) => boolean) | null>).__dropCommand;
            if (filter && !filter(data)) return;
            origPost(data);
          };
          (window as unknown as Record<string, unknown>).__injectTick = (msg: unknown) => {
            this.onmessage?.(new MessageEvent("message", { data: { type: "batch", messages: [msg] } }));
          };
        }
      };
    });
    await page.goto("/");
    await expect(main(page)).toHaveText("Start", { timeout: 30_000 });
  });

  test("a lost command ends in the state of the server", async ({ page }) => {
    await main(page).click();
    await runTo(page, 2);
    await page.evaluate(() => {
      (window as unknown as Record<string, unknown>).__dropCommand = (d: { raw?: string }) =>
        !String(d?.raw ?? "").includes("pause");
    });
    await main(page).click();
    await page.waitForTimeout(1500);
    await expect(main(page)).toHaveText("Pause");
    await page.evaluate(() => {
      (window as unknown as Record<string, unknown>).__dropCommand = null;
    });
    await main(page).click();
    await expect(main(page)).toHaveText("Resume");
    await expectStopped(page);
  });

  test("a silent server is reported", async ({ page }) => {
    await page.evaluate(() => {
      (window as unknown as Record<string, unknown>).__dropCommand = () => false;
    });
    await main(page).click();
    await expect(page.getByRole("alert")).toContainText("connection lost", { timeout: 8000 });
  });

  test("a second from before the pause is ignored", async ({ page }) => {
    await main(page).click();
    await runTo(page, 2);
    await main(page).click();
    await expect(main(page)).toHaveText("Resume");
    const now = await time(page);
    await page.evaluate((nextT) => {
      const inject = (window as unknown as Record<string, (m: unknown) => void>).__injectTick;
      inject({ type: "tick", mode: "running", t: nextT, events: [] });
    }, now + 1);
    await page.waitForTimeout(300);
    expect(await time(page)).toBe(now);
    await expect(main(page)).toHaveText("Resume");
  });
});

test("baseline dashed line stays static across frames", async ({ page }) => {
  await page.goto("/");
  await expect(page.locator(".main-button")).toHaveText("Start", { timeout: 30_000 });
  await page.locator(".main-button").click();
  await page.waitForTimeout(800);
  const baselineAttr = () =>
    page.evaluate(() => {
      const el = document.querySelector('.hero svg [stroke-dasharray="4 4"]');
      if (!el) return null;
      return {
        x1: el.getAttribute("x1"),
        x2: el.getAttribute("x2"),
        y1: el.getAttribute("y1"),
        y2: el.getAttribute("y2"),
        d: el.getAttribute("d"),
        dash: el.getAttribute("stroke-dasharray"),
      };
    });
  const before = await baselineAttr();
  expect(before).not.toBeNull();
  await page.waitForTimeout(1200);
  const after = await baselineAttr();
  expect(after).toEqual(before);
});
