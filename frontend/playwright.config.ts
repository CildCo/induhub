import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  // The suite runs against a remote single-node cluster; a cold API call can
  // take longer than the 30s default and turns a slow answer into a failure.
  timeout: 60_000,
  retries: process.env.CI ? 1 : 0,
  workers: process.env.CI ? 2 : undefined,
  reporter: process.env.CI ? [["line"], ["html", { open: "never" }]] : "line",
  use: {
    baseURL: process.env.INDUHUB_WEB_URL ?? "http://127.0.0.1:5173",
    trace: "on-first-retry",
  },
  webServer: process.env.INDUHUB_WEB_URL
    ? undefined
    : {
        command: "npm run dev -- --host 127.0.0.1",
        port: 5173,
        reuseExistingServer: true,
      },
});
