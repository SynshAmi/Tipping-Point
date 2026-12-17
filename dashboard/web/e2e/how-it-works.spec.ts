import { expect, test } from "@playwright/test";

test.beforeEach(async ({ page }) => {
  await page.goto("/how-it-works");
});

test("page loads with all seven sections in order", async ({ page }) => {
  await expect(page).toHaveTitle("How it works · Tipping point");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("How it works");
  await expect(page.getByRole("heading", { level: 2 })).toHaveText([
    "The loop",
    "What we model",
    "Retry policies",
    "What keeps it stuck",
    "How to read the lab",
    "Research basis",
    "Limitations",
  ]);
});

test("feedback loop diagram renders", async ({ page }) => {
  const diagram = page.getByRole("img", { name: "Feedback loop keeping the system stuck" });
  await expect(diagram).toBeVisible();
  const box = await diagram.boundingBox();
  expect(box).not.toBeNull();
  expect(box!.width).toBeGreaterThan(200);
  expect(box!.height).toBeGreaterThan(100);
  await expect(diagram.locator("text")).toContainText([
    "Agents send requests",
    "Provider rate limit",
    "429 rejected",
    "Retries",
    "Rejected requests",
    "Fewer requests",
    "Sustaining loop",
  ]);
});

test("all external links are valid", async ({ page }) => {
  const links = page.locator("main a");
  const count = await links.count();
  expect(count).toBe(6);

  const hrefs: string[] = [];
  for (let i = 0; i < count; i++) {
    const href = await links.nth(i).getAttribute("href");
    expect(href).toBeTruthy();
    expect(() => new URL(href!)).not.toThrow();
    expect(href).toMatch(/^https:\/\//);
    hrefs.push(href!);
  }

  expect(hrefs).toEqual([
    "https://help.openai.com/en/articles/5955598-api-rate-limits",
    "https://doi.org/10.1145/3458336.3465286",
    "https://www.usenix.org/conference/osdi22/presentation/huang-lexiang",
    "https://doi.org/10.1145/3713082.3730380",
    "https://arxiv.org/pdf/2611.13412",
    "https://arxiv.org/pdf/2608.25403",
  ]);
});

for (const width of [320, 1440]) {
  for (const theme of ["light", "dark"] as const) {
    test(`fits ${width}px viewport in ${theme} theme`, async ({ page }) => {
      await page.setViewportSize({ width, height: 900 });
      const toggle = page.getByRole("switch", { name: "Dark theme" });
      const isDark = (await toggle.getAttribute("aria-checked")) === "true";
      if ((theme === "dark") !== isDark) {
        await toggle.click();
      }
      await page.evaluate(() => document.fonts.ready);
      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
      );
      expect(overflow).toBe(0);
    });
  }
}
