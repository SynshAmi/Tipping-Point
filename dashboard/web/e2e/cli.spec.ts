import { expect, test } from "@playwright/test";

test.beforeEach(async ({ page }) => {
  await page.goto("/cli");
});

test("page loads with all four sections and generated report", async ({ page }) => {
  await expect(page).toHaveTitle("CLI · Tipping point");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("CLI");
  await expect(page.getByRole("heading", { level: 2 })).toHaveText([
    "What it does",
    "Install and run",
    "The setup file",
    "Example report",
  ]);
  await expect(page.locator("main")).toContainText("rpm_limit: 6000");
  await expect(page.getByLabel("Generated CLI report")).toContainText("20/25");
  await expect(page.getByLabel("Generated CLI report")).toContainText("0/25");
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
