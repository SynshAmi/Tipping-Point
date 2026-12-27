import { expect, type Page, test } from "@playwright/test";

function trackConsoleErrors(page: Page): string[] {
  const errors: string[] = [];
  page.on("console", (msg) => {
    if (msg.type() === "error") errors.push(msg.text());
  });
  page.on("pageerror", (err) => errors.push(err.message));
  return errors;
}

test("plain Lab loads READY with no error text and no console errors", async ({ page }) => {
  const errors = trackConsoleErrors(page);
  await page.goto("/");
  await expect(page.locator(".main-button")).toHaveText("Start", { timeout: 30_000 });
  await expect(page.locator(".elapsed")).toContainText("00:00 /");
  await expect(page.locator(".error, [role='alert']")).toHaveCount(0);
  expect(errors).toEqual([]);
});

test("invalid replay falls back to plain Lab with short message", async ({ page }) => {
  const errors = trackConsoleErrors(page);
  await page.goto("/?replay=not-json");
  await expect(page.locator(".main-button")).toHaveText("Start", { timeout: 30_000 });
  await expect(page.locator("[role='alert']")).toContainText("Replay not loaded.");
  expect(errors).toEqual([]);
});

test("all Findings side replay links and heatmap cell replay load READY without errors", async ({
  page,
}) => {
  const errors = trackConsoleErrors(page);

  for (const { headline, policy, label } of [
    { headline: "Retries alone", policy: "sdk_default", label: "Quota on" },
    { headline: "Two seconds", policy: "sdk_default", label: "Burst 10% capacity · 2 s" },
    { headline: "We can predict", policy: "sdk_default", label: "Load 70% · Max retries 2" },
    { headline: "Preventing", policy: "sdk_default", label: "Retry budget from 01:30" },
  ]) {
    await page.goto("/findings");
    await page
      .getByRole("region", { name: headline })
      .getByRole("link", { name: /^Replay:/ })
      .click();
    await expect(page.locator(".main-button")).toHaveText("Start", { timeout: 30_000 });
    await expect(page.locator("#policy")).toHaveValue(policy);
    await expect(page.locator(".hero li").filter({ hasText: label })).toHaveCount(1);
    await expect(page.locator(".error, [role='alert']")).toHaveCount(0);
  }

  await page.goto("/findings");
  await page
    .getByRole("region", { name: "Two seconds" })
    .getByRole("link", { name: /^5 s at 60% capacity/ })
    .click();
  await expect(page.locator(".main-button")).toHaveText("Start", { timeout: 30_000 });
  await expect(
    page.locator(".hero li").filter({ hasText: "Burst 60% capacity · 5 s" }),
  ).toHaveCount(1);
  await expect(page.locator(".error, [role='alert']")).toHaveCount(0);

  expect(errors).toEqual([]);
});

test("navigating Lab -> Findings -> Lab keeps worker alive and restarts READY", async ({ page }) => {
  const errors = trackConsoleErrors(page);
  await page.addInitScript(() => {
    const origTerm = Worker.prototype.terminate;
    (window as unknown as Record<string, number>).__workerTerminated = 0;
    Worker.prototype.terminate = function () {
      (window as unknown as Record<string, number>).__workerTerminated += 1;
      return origTerm.call(this);
    };
  });

  await page.goto("/");
  await expect(page.locator(".main-button")).toHaveText("Start", { timeout: 30_000 });
  await page.locator(".main-button").click();
  await expect(page.locator(".main-button")).toHaveText("Pause");

  await page.getByRole("link", { name: "Findings", exact: true }).click();
  await expect(page.getByRole("heading", { level: 2 }).first()).toBeVisible();
  const terminated = await page.evaluate(
    () => (window as unknown as Record<string, number>).__workerTerminated,
  );
  expect(terminated).toBe(0);

  await page.getByRole("link", { name: "Lab", exact: true }).click();
  await expect(page.locator(".main-button")).toHaveText("Start", { timeout: 30_000 });
  await expect(page.locator(".elapsed")).toContainText("00:00 /");
  await expect(page.locator(".error, [role='alert']")).toHaveCount(0);
  expect(errors).toEqual([]);
});

test("second load fetches no Pyodide assets over the network", async ({ page }) => {
  await page.goto("/");
  await expect(page.locator(".main-button")).toHaveText("Start", { timeout: 30_000 });
  // Ensure the service worker is active before reloading.
  await page.evaluate(async () => {
    if ("serviceWorker" in navigator) {
      await navigator.serviceWorker.ready;
    }
  });

  const networkFetches: string[] = [];
  page.on("response", (res) => {
    const url = res.url();
    if (
      (url.includes("cdn.jsdelivr.net/pyodide/") || url.includes("/wheels/")) &&
      !res.fromServiceWorker()
    ) {
      networkFetches.push(url);
    }
  });

  await page.reload();
  await expect(page.locator(".main-button")).toHaveText("Start", { timeout: 30_000 });
  expect(networkFetches).toEqual([]);
});

test("Provider selector switches presets and updates note", async ({ page }) => {
  await page.goto("/");
  await expect(page.locator(".main-button")).toHaveText("Start", { timeout: 30_000 });
  await page.getByRole("button", { name: "Setup" }).click();
  const select = page.getByLabel("Provider");
  await expect(select).toHaveValue("openai-documented");
  await expect(page.locator(".setup")).toContainText("From OpenAI docs, not measured");

  await select.selectOption("groq-measured");
  await expect(page.locator(".setup")).toContainText("Measured on the free tier, Dec 2026");
  await expect(page.locator(".main-button")).toHaveText("Start", { timeout: 10_000 });

  await select.selectOption("gemini-measured");
  await expect(page.locator(".setup")).toContainText("It kept accepting requests while we stayed over its limit");
  await expect(page.locator(".main-button")).toHaveText("Start", { timeout: 10_000 });
});
