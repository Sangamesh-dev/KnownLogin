import { defineConfig, devices } from "@playwright/test";

// Normal mode is a second server, because the mode is set at its start.
const normal = "http://localhost:8001";
const laptop = { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } };
const phone = { ...devices["Pixel 7"], viewport: { width: 390, height: 844 } };
const demoOnly = { testIgnore: /(normal|pages|parity)\.spec/ };
const normalOnly = { testMatch: "normal.spec.ts" };
// @server marks a test that talks to the API or needs a login to outlive a reload. The demo has pages.spec.ts for that.
// The finished browser demo for GitHub Pages, below the same path as there. The tests of these pages run on it too.
const pages = "http://localhost:8080/KnownLogin/";
const pagesOnly = { testMatch: /(pages|how-it-works|results|theme)\.spec/, grepInvert: /@server/ };

export default defineConfig({
  testDir: "tests",
  outputDir: "/tmp/test-results",
  fullyParallel: true,
  workers: 4,
  forbidOnly: true,
  reporter: [["list"]],
  use: { baseURL: "http://localhost:8000" },
  webServer: { command: "node serve-pages.mjs", url: pages, reuseExistingServer: true },
  // Not Safari: it refuses secure cookies on plain http://localhost.
  projects: [
    { name: "laptop", ...demoOnly, use: laptop },
    { name: "phone", ...demoOnly, use: phone },
    { name: "firefox", ...demoOnly, use: devices["Desktop Firefox"] },
    { name: "normal laptop", ...normalOnly, use: { ...laptop, baseURL: normal } },
    { name: "normal phone", ...normalOnly, use: { ...phone, baseURL: normal } },
    { name: "normal firefox", ...normalOnly, use: { ...devices["Desktop Firefox"], baseURL: normal } },
    { name: "parity", testMatch: "parity.spec.ts" }, // needs no browser
    { name: "browser demo laptop", ...pagesOnly, use: { ...laptop, baseURL: pages } },
    { name: "browser demo phone", ...pagesOnly, use: { ...phone, baseURL: pages } },
    { name: "browser demo firefox", ...pagesOnly, use: { ...devices["Desktop Firefox"], baseURL: pages } },
  ],
});
