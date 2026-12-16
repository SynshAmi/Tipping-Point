import { defineConfig } from "@playwright/test";

/** Runs against the production preview, and uses the one that is already open. */
export default defineConfig({
  testDir: "e2e",
  use: { baseURL: "http://localhost:4173", viewport: { width: 1280, height: 900 } },
  webServer: {
    command: "npm start",
    url: "http://localhost:4173",
    reuseExistingServer: true,
  },
});
