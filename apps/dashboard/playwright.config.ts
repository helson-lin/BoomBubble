import { defineConfig, devices } from "@playwright/test"

const dashboardPort = 5191
const apiPort = 18100
const executablePath = process.env.PLAYWRIGHT_EXECUTABLE_PATH

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  forbidOnly: Boolean(process.env.CI),
  retries: process.env.CI ? 1 : 0,
  workers: 1,
  reporter: process.env.CI ? [["line"], ["html", { open: "never" }]] : "list",
  outputDir: "test-results/e2e",
  use: {
    baseURL: `http://127.0.0.1:${dashboardPort}`,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
    video: "off",
  },
  projects: [
    {
      name: "chromium",
      use: {
        ...devices["Desktop Chrome"],
        viewport: { width: 1440, height: 1000 },
        channel: executablePath ? undefined : "chromium",
        launchOptions: executablePath ? { executablePath } : undefined,
      },
    },
  ],
  webServer: [
    {
      command: "node e2e/fake-api.mjs",
      url: `http://127.0.0.1:${apiPort}/healthz`,
      timeout: 30_000,
      reuseExistingServer: false,
      stdout: "pipe",
      stderr: "pipe",
    },
    {
      command: "npm run dev -- --host 127.0.0.1",
      url: `http://127.0.0.1:${dashboardPort}`,
      timeout: 60_000,
      reuseExistingServer: false,
      env: {
        VITE_DEV_PORT: String(dashboardPort),
        VITE_API_PROXY_TARGET: `http://127.0.0.1:${apiPort}`,
      },
      stdout: "pipe",
      stderr: "pipe",
    },
  ],
})
