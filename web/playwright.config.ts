import { defineConfig, devices } from "@playwright/test";

// Normal mode is a second server, because the mode is set at its start.
const normal = "http://localhost:8001";
const laptop = { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } };
const phone = { ...devices["Pixel 7"], viewport: { width: 390, height: 844 } };
const demoOnly = { testIgnore: "normal.spec.ts" };
const normalOnly = { testMatch: "normal.spec.ts" };

export default defineConfig({
  testDir: "tests",
  outputDir: "/tmp/test-results",
  fullyParallel: true,
  workers: 4,
  forbidOnly: true,
  reporter: [["list"]],
  use: { baseURL: "http://localhost:8000" },
  // Not Safari: it refuses secure cookies on plain http://localhost.
  projects: [
    { name: "laptop", ...demoOnly, use: laptop },
    { name: "phone", ...demoOnly, use: phone },
    { name: "firefox", ...demoOnly, use: devices["Desktop Firefox"] },
    { name: "normal laptop", ...normalOnly, use: { ...laptop, baseURL: normal } },
    { name: "normal phone", ...normalOnly, use: { ...phone, baseURL: normal } },
    { name: "normal firefox", ...normalOnly, use: { ...devices["Desktop Firefox"], baseURL: normal } },
  ],
});
