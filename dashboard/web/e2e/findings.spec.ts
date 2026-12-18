import { expect, type Page, test } from "@playwright/test";

const finding = (page: Page, headline: string) => page.getByRole("region", { name: headline });
const context = (page: Page) => page.locator(".hero li");

/** The Lab has loaded a replay and waits for Start. */
async function expectReplayReady(page: Page, policy: string, labels: string[]) {
  await expect(page.locator(".main-button")).toHaveText("Start", { timeout: 30_000 });
  await expect(page.locator("#policy")).toHaveValue(policy);
  for (const label of labels) {
    await expect(context(page).filter({ hasText: label })).toHaveCount(1);
  }
  await page.waitForTimeout(1500);
  await expect(page.locator(".elapsed")).toContainText("00:00 /");
  await expect(page.locator(".main-button")).toHaveText("Start");
}

test.beforeEach(async ({ page }) => {
  await page.goto("/findings");
});

test("the page shows four findings and their figures", async ({ page }) => {
  await expect(page.getByRole("heading", { level: 2 })).toHaveText([
    "Retries alone don’t break it.",
    "Two seconds can be enough.",
    "We can predict the range.",
    "Preventing is not rescuing.",
    "What changed after testing real providers",
  ]);
  const isolation = finding(page, "Retries alone").getByRole("table");
  await expect(isolation.getByRole("row")).toHaveCount(6);
  await expect(isolation.getByRole("link", { name: /^Key cooldown, SDK default: 3 of 5/ })).toBeVisible();

  const tipping = finding(page, "Two seconds").locator(".heatmap-plot");
  await expect(tipping.getByRole("link")).toHaveCount(64);

  const prediction = finding(page, "We can predict").locator(".heatmap-plot");
  await expect(prediction.getByRole("link")).toHaveCount(40);
  await expect(prediction.locator(".cased-line")).toHaveCount(2);

  const policies = finding(page, "Preventing").getByRole("table");
  await expect(policies.getByRole("row")).toHaveCount(7);
});

for (const { headline, policy, labels } of [
  {
    headline: "Retries alone",
    policy: "sdk_default",
    labels: ["Quota on", "Burst 20% capacity · 30 s", "Replay · Seed 1"],
  },
  {
    headline: "Two seconds",
    policy: "sdk_default",
    labels: ["Quota on", "Burst 10% capacity · 2 s", "Replay · Seed 1"],
  },
  {
    headline: "We can predict",
    policy: "sdk_default",
    labels: ["Quota on", "Load 70% · Max retries 2", "Replay · Seed 1"],
  },
  {
    headline: "Preventing",
    policy: "sdk_default",
    labels: ["Quota on", "Retry budget from 01:30", "Replay · Seed 1"],
  },
]) {
  test(`"${headline}" replays in the Lab, waiting in Ready`, async ({ page }) => {
    await finding(page, headline).getByRole("link", { name: /^Replay:/ }).click();
    await expectReplayReady(page, policy, labels);
  });
}

test("a heatmap cell shows its numbers and replays", async ({ page }) => {
  const section = finding(page, "Two seconds");
  const cell = section.getByRole("link", { name: /^5 s at 60% capacity/ });
  await cell.hover();
  await expect(section.locator(".chart-tooltip")).toContainText("stuck in 2 of 3 runs");
  await cell.click();
  await expectReplayReady(page, "sdk_default", ["Burst 60% capacity · 5 s"]);
});

test("arrow keys move between heatmap cells", async ({ page }) => {
  const section = finding(page, "Two seconds");
  await section.getByRole("link", { name: /^2 s at 80% capacity/ }).focus();
  await page.keyboard.press("ArrowRight");
  await page.keyboard.press("ArrowDown");
  await expect(section.getByRole("link", { name: /^5 s at 70% capacity/ })).toBeFocused();
  await page.keyboard.press("Enter");
  await expectReplayReady(page, "sdk_default", ["Burst 70% capacity · 5 s"]);
});

test("a replay runs its scheduled switch, and reset brings it back", async ({ page }) => {
  await finding(page, "Preventing").getByRole("link", { name: /^Replay:/ }).click();
  await page.locator(".main-button").click();
  await page.getByRole("button", { name: "20×" }).click();
  await expect(page.locator("#policy")).toHaveValue("retry_budget", { timeout: 20_000 });
  await expect(context(page).filter({ hasText: "from 01:30" })).toHaveCount(0);

  await page.getByRole("button", { name: /^Reset/ }).first().click();
  await expectReplayReady(page, "sdk_default", ["Retry budget from 01:30"]);
});

test("the Lab link leaves the replay", async ({ page }) => {
  await finding(page, "Two seconds").getByRole("link", { name: /^Replay:/ }).click();
  await expect(context(page).filter({ hasText: "Replay" })).toHaveCount(1, { timeout: 30_000 });
  await page.getByRole("link", { name: "Lab", exact: true }).click();
  await expect(page.locator(".main-button")).toHaveText("Start", { timeout: 30_000 });
  await expect(context(page).filter({ hasText: "Replay" })).toHaveCount(0);
});

test("the page fits a narrow screen", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 800 });
  await page.evaluate(() => document.fonts.ready);
  const overflow = () =>
    page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(await overflow()).toBe(0);
  await page.getByText("How we measured").first().click();
  await expect(page.getByRole("link", { name: "All experiments on GitHub" }).first()).toBeVisible();
  expect(await overflow()).toBe(0);
});
