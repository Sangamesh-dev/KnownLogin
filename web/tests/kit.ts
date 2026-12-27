import { AxeBuilder } from "@axe-core/playwright";
import { test as base, expect, type Page } from "@playwright/test";

export { expect };

/** Every test: its own address on the network, and a check that the page kept the browser's rules. */
export const test = base.extend<{ rules: void }>({
  extraHTTPHeaders: async ({}, use) => {
    const part = () => 1 + Math.floor(Math.random() * 250);
    await use({ "X-Forwarded-For": `10.${part()}.${part()}.${part()}` }); // request limits are per address
  },
  // "/results" is below the path of the app: "/", or "/KnownLogin/" in the browser demo.
  page: async ({ page, baseURL }, use) => {
    const goto = page.goto.bind(page);
    const base = new URL(baseURL!).pathname;
    page.goto = (address, options) => goto(address.startsWith("/") && !address.startsWith(base) ? base + address.slice(1) : address, options);
    await use(page);
  },
  rules: [
    async ({ page, baseURL }, use) => {
      const wrong: string[] = [];
      let secret: string | undefined;
      page.on("pageerror", (error) => wrong.push(`crash: ${error}`));
      page.on("console", (line) => {
        // Refused answers are logged by the browser itself. Some tests ask for them.
        if (["error", "warning"].includes(line.type()) && !line.text().includes("Failed to load resource"))
          wrong.push(`console: ${line.text()}`);
      });
      page.on("request", (request) => {
        const url = new URL(request.url());
        if (url.origin !== new URL(baseURL!).origin) wrong.push(`outside request: ${url.origin}`);
        const login = request.url().endsWith("/auth/login") && request.postDataJSON();
        if (login) secret = login.password;
      });
      const addresses: string[] = [];
      page.on("framenavigated", (frame) => addresses.push(frame.url()));
      await use();
      const kept = await page.evaluate(() => JSON.stringify([{ ...localStorage }, { ...sessionStorage }, document.cookie]));
      expect(kept).toMatch(new RegExp(`^\\[\\{("${savedAs(page)}":"(light|dark)")?\\},\\{\\},""\\]$`)); // the colour theme and nothing else
      if (secret) expect(addresses.join() + page.url()).not.toContain(secret);
      expect(addresses.join()).not.toContain("?");
      expect(wrong).toEqual([]);
    },
    { auto: true },
  ],
});

/** The browser demo saves the theme under a name of its own, because other pages share its address. */
export const savedAs = (page: Page) => (page.url().includes("/KnownLogin/") ? "knownlogin-theme" : "theme");

export const heading = (page: Page, name: string | RegExp) => page.getByRole("heading", { name });

/** Pick a scenario and log in, as far as the first answer. */
export async function logIn(page: Page, scenario: RegExp) {
  await page.getByRole("radio", { name: scenario }).check();
  await page.getByRole("button", { name: "Log in" }).click();
}

export async function enterCode(page: Page) {
  await page.getByRole("button", { name: "Fill it in" }).click();
  await expect(page.getByRole("button", { name: "Finish login" })).toBeFocused();
  await page.getByRole("button", { name: "Finish login" }).click();
}

export async function openIncident(page: Page) {
  await page.getByRole("link", { name: "See the full incident" }).click();
  await heading(page, "Your verdict").waitFor();
  return Number(page.url().split("/").at(-1));
}

/** The automatic checks for WCAG 2.2 level A and AA in both themes, and no sideways scrolling. */
export async function accessible(page: Page) {
  const now = await page.evaluate(() => document.documentElement.dataset.theme!);
  for (const theme of [now === "dark" ? "light" : "dark", now]) {
    await page.evaluate((theme) => (document.documentElement.dataset.theme = theme), theme);
    // Not waiting for their end: a busy browser may never draw it.
    await page.evaluate(() => document.getAnimations().filter((one) => one.playState === "running").forEach((one) => one.finish()));
    const found = await new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa", "best-practice"])
      .analyze();
    expect(found.violations.map((one) => [theme, one.id, one.nodes.map((node) => node.target)])).toEqual([]);
  }
  expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0);
}

export const status = (page: Page, address: string, body?: unknown, csrf = "") =>
  page.evaluate(
    async ([address, body, csrf]) =>
      (
        await fetch(address as string, {
          method: body ? "POST" : "GET",
          headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf as string },
          body: body ? JSON.stringify(body) : undefined,
        })
      ).status,
    [address, body, csrf],
  );
