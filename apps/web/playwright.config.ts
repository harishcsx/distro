import { defineConfig } from "@playwright/test";

// Runs against a live network (scripts/run_local.py) through the Vite preview
// proxy. Set RADIOFED_WEB to test another deployment, e.g. the Compose nginx.
export default defineConfig({
  testDir: "e2e",
  timeout: 90_000,
  expect: { timeout: 20_000 },
  fullyParallel: false,
  workers: 1,
  reporter: [["list"]],
  use: {
    baseURL: process.env.RADIOFED_WEB ?? "http://127.0.0.1:5173",
    viewport: { width: 1440, height: 900 },
    trace: "off",
    // Use a pre-installed Chromium when the pinned Playwright's own build is absent.
    launchOptions: process.env.PW_CHROMIUM ? { executablePath: process.env.PW_CHROMIUM } : {},
  },
  webServer: process.env.RADIOFED_WEB
    ? undefined
    : { command: "npm run preview", url: "http://127.0.0.1:5173", reuseExistingServer: true, timeout: 60_000 },
});
