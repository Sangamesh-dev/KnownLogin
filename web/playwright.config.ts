import { defineConfig, devices } from "@playwright/test";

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
    { name: "laptop", use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } } },
    { name: "phone", use: { ...devices["Pixel 7"], viewport: { width: 390, height: 844 } } },
    { name: "firefox", use: { ...devices["Desktop Firefox"] } },
  ],
});
