import { expect, test } from "@playwright/test";

test.beforeEach(async ({ page }) => {
  await page.goto("/use-it");
});

test("page loads with all three tool guides and example report", async ({ page }) => {
  await expect(page).toHaveTitle("Use it · Tipping point");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Use it");
  await expect(page.getByRole("heading", { level: 2 })).toHaveText([
    "tippingpoint probe",
    "tippingpoint chaos",
    "Gateway",
  ]);
  await expect(page.locator("main")).toContainText("tippingpoint.analyze");
  await expect(page.locator("main")).toContainText('-d "{\\"name\\": \\"retry_budget\\"}"');
  await expect(page.getByLabel("Example probe output")).toContainText("bucket_free");
  await expect(page.getByLabel("Example chaos report")).toContainText('"verdict": "HEALTHY"');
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
