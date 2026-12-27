// The finished browser demo for GitHub Pages: static files below /KnownLogin/, and no server behind them.
import { readdirSync, readFileSync } from "node:fs";
import type { Page } from "@playwright/test";
import { accessible, enterCode, expect, heading, logIn, openIncident, test } from "./kit";

const CODE = "https://github.com/Sangamesh-dev/KnownLogin";
const MAIN_PAGES = [
  ["", "Try a login"],
  ["how-it-works", "How it works"],
  ["how-it-works/system", "How it works"],
  ["how-it-works/rules", "How it works"],
  ["logins", "Live logins"],
  ["results", "Model results"],
  ["privacy", "Privacy"],
] as const;
const SCENARIOS = [
  { pick: /^New country/, title: "Let in after the code", points: 65, code: true },
  { pick: /^Usual login/, title: "Let in, no questions asked", points: 0, code: false },
  { pick: /^Copied device/, title: "We missed this one", points: 25, code: false },
  { pick: /^New device at home/, title: "Let in without a code", points: 35, code: false },
  { pick: /^Password guessing/, title: "Let in after the code", points: 50, code: true },
];
const label = (page: Page) => page.getByRole("button", { name: "Browser demo. No server or real accounts." });
const reset = (page: Page) => page.getByRole("button", { name: "Reset demo" });

for (const [path, title] of MAIN_PAGES) {
  test(`/${path} opens directly, reloads and keeps the label in view`, async ({ page }) => {
    const asked: string[] = [];
    page.on("request", (request) => asked.push(request.resourceType()));
    for (const address of [path, path && `${path}/`]) {
      const answer = await page.goto(`/${address}`);
      expect(answer!.status()).toBe(200);
      await expect(page.getByRole("heading", { level: 1 })).toHaveText(title);
      expect((await page.reload())!.status()).toBe(200);
      await expect(page.getByRole("heading", { level: 1 })).toHaveText(title);
    }
    for (const end of [0, 1e6]) {
      await page.evaluate((top) => window.scrollTo(0, top), end);
      await expect(label(page)).toBeInViewport({ ratio: 1 });
      await expect(reset(page)).toBeInViewport({ ratio: 1 });
    }
    // The end of the page is not below the label.
    const [end, bar] = [(await page.locator("footer").boundingBox())!, (await page.locator(".browser-demo").boundingBox())!];
    if (bar.x + bar.width > end.x) expect(end.y + end.height).toBeLessThanOrEqual(bar.y + 1);
    await accessible(page);
    expect(asked.filter((type) => ["fetch", "xhr", "websocket", "ping"].includes(type))).toEqual([]);
    await expect(page.getByText("Demo data")).toHaveCount(0);
  });
}

for (const one of SCENARIOS) {
  test(`from login to verdict: ${one.pick.source.slice(1)}`, async ({ page }) => {
    await page.goto("/");
    await logIn(page, one.pick);
    if (one.code) {
      await expect(heading(page, "Was this you?")).toBeFocused();
      await accessible(page);
      await enterCode(page);
    }
    await expect(heading(page, one.title)).toBeFocused();
    await openIncident(page);
    const panel = page.getByRole("complementary", { name: /^Incident/ });
    await expect(panel.getByText(`${one.points} points. We ask for a code at 45.`)).toBeVisible();
    await panel.getByRole("slider").press("Home");
    await expect(panel.locator(".what-if")).toContainText(`At 5, this login with ${one.points} points would be: ${one.points ? "Code needed" : "Allowed"}`);
    await expect(label(page)).toBeInViewport({ ratio: 1 });
    for (const verdict of ["Takeover", "Real user"]) {
      await expect(page.getByRole("button", { name: verdict })).toBeInViewport({ ratio: 1 });
      await page.getByRole("button", { name: verdict }).click();
      await expect(page.getByText(new RegExp(`^Saved as ${verdict.toLowerCase()}`))).toBeVisible();
    }
    await expect(page.locator(".history li")).toHaveCount(2);
    await accessible(page);
    await page.getByRole("button", { name: "Close" }).click();
    await expect(page.locator(".logins")).toContainText("Real user");
    await expect(page.locator(".logins")).toContainText("sample-emil");
  });
}

test("the intro and all five scenarios fit on a laptop without scrolling", async ({ page, isMobile }) => {
  if (!isMobile) await page.setViewportSize({ width: 1366, height: 650 });
  await page.goto("/");
  await expect(page.getByText("A stolen password shouldn't be enough.")).toBeInViewport({ ratio: 1 });
  await expect(page.locator(".intro a")).toHaveText(["See how it works", "View the code"]);
  await expect(page.getByRole("link", { name: "View the code" })).toHaveAttribute("href", CODE);
  await expect(page.locator(".choice")).toHaveCount(5);
  if (!isMobile) for (const choice of await page.locator(".choice").all()) await expect(choice).toBeInViewport({ ratio: 1 });
  await page.getByRole("link", { name: "See how it works" }).click();
  await expect(page).toHaveURL(/\/KnownLogin\/how-it-works$/);
  await expect(page.getByText("This describes the full app.")).toBeVisible();
  await page.goBack();
  await expect(heading(page, "Pick a login")).toBeVisible();
});

test("the label explains what is not real, by mouse and keyboard", async ({ page }) => {
  await page.goto("/");
  const about = page.getByRole("dialog", { name: "About this demo" });
  await expect(about).toBeHidden();
  await label(page).focus();
  await page.keyboard.press("Enter");
  await expect(heading(page, "About this demo")).toBeFocused();
  await expect(about).toContainText("This page simulates KnownLogin in your browser.");
  await expect(about).toContainText("The sign-in code is invented in the page too, so nothing is really protected here.");
  await expect(about.getByRole("link", { name: "KnownLogin on GitHub" })).toHaveAttribute("href", CODE);
  await accessible(page);
  await page.keyboard.press("Escape");
  await expect(about).toBeHidden();
  await expect(label(page)).toBeFocused();
  await label(page).click();
  await about.getByRole("button", { name: "Close" }).click();
  await expect(about).toBeHidden();
});

test("Reset demo clears logins, verdicts and codes, says so, and keeps the theme", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Switch to dark mode" }).click();
  await logIn(page, /^Copied device/);
  const before = await openIncident(page);
  await page.getByRole("button", { name: "Takeover" }).click();
  await expect(page.locator(".history li")).toHaveCount(1);
  const status = page.locator(".browser-demo [role=status]");
  for (let times = 0; times < 2; times++) {
    await reset(page).focus();
    await page.keyboard.press("Enter");
    await expect(status).toHaveText("Demo reset");
    await accessible(page);
    await expect(page).toHaveURL(/\/KnownLogin\/$/);
    await expect(heading(page, "Try a login")).toBeFocused();
    await expect(page.getByRole("radio", { name: /^New country/ })).toBeChecked();
    await expect(heading(page, "How this person usually logs in")).toBeVisible();
  }
  await expect(status).toBeEmpty({ timeout: 6000 });
  expect(await page.evaluate(() => document.documentElement.dataset.theme)).toBe("dark");
  await page.getByRole("link", { name: "Live logins" }).click();
  await expect(page.locator(".logins")).toContainText("sample-emil");
  await expect(page.locator(".logins")).not.toContainText("demo-");
  await page.goto(`/logins/${before}`);
  await expect(page.getByText("Your own logins are gone after a reload or a reset.")).toBeVisible();
});

test("the note about a reset moves nothing", async ({ page }) => {
  await page.goto("/");
  await label(page).waitFor();
  const before = [await label(page).boundingBox(), await reset(page).boundingBox()];
  await reset(page).click();
  await expect(page.locator(".browser-demo [role=status]")).toHaveText("Demo reset");
  expect([await label(page).boundingBox(), await reset(page).boundingBox()]).toEqual(before);
});

for (const path of ["/how-it-works", "/how-it-works/system", "/logins", "/results"])
  test(`the label never covers what has the keyboard's focus: ${path}`, async ({ page }) => {
    await page.goto(path);
    await page.locator("main :is(a, button, input, select)").first().waitFor();
    const reached: string[] = [];
    const covered: string[] = [];
    for (let presses = 0; presses < 60; presses++) {
      await page.keyboard.press("Tab");
      const [name, hidden] = await page.evaluate(() => {
        const one = document.activeElement!;
        const bar = document.querySelector(".browser-demo")!;
        const [box, cover] = [one.getBoundingClientRect(), bar.getBoundingClientRect()];
        const below = box.top >= cover.top && box.left < cover.right && !bar.contains(one);
        return [`${one.tagName} ${one.textContent}`, below && one !== document.body];
      });
      reached.push(name as string);
      if (hidden) covered.push(name as string);
    }
    expect(new Set(reached).size).toBeGreaterThan(10);
    expect(covered).toEqual([]);
  });

test("a reset ends a lock and a waiting code", async ({ page }) => {
  await page.goto("/");
  await logIn(page, /^New country/);
  const field = page.getByLabel("Sign-in code");
  await field.fill((await page.locator(".big").textContent()) === "000000" ? "000001" : "000000");
  for (let tries = 0; tries < 5; tries++) await page.getByRole("button", { name: "Finish login" }).click();
  await expect(heading(page, "This account is locked")).toBeFocused();
  await reset(page).click();
  await logIn(page, /^New country/);
  await enterCode(page);
  await expect(heading(page, "Let in after the code")).toBeVisible();
});

test("sample logins have an address of their own, and an unknown address says so", async ({ page }) => {
  await page.goto("/logins");
  await page.locator(".logins").getByRole("row", { name: /sample-chen/ }).first().getByRole("link").click();
  await heading(page, "Your verdict").waitFor();
  await page.reload();
  await expect(page.locator(".investigation")).toContainText("sample-chen");
  expect((await page.goto("/nothing/here"))!.status()).toBe(404);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Page not found");
  await expect(label(page)).toBeVisible();
});

test("notes are only text", async ({ page }) => {
  const EVIL = `<script>window.hacked=1</script><img src=x onerror="window.hacked=1">`;
  await page.goto("/");
  await logIn(page, /^Usual login/);
  await openIncident(page);
  await page.getByLabel("Note").fill(EVIL);
  await page.getByRole("button", { name: "Real user" }).click();
  await expect(page.locator(".note").filter({ hasText: "script" })).toHaveText(EVIL);
  expect(await page.evaluate(() => (window as any).hacked)).toBeUndefined();
});

test("privacy says what this version does", async ({ page, context }) => {
  await page.goto("/privacy");
  const text = page.locator(".privacy");
  await expect(text).toContainText("There are no accounts, no cookies, no analytics and no ads.");
  await expect(text).toContainText("GitHub hosts these pages.");
  await expect(text).toContainText("IP address");
  await page.getByRole("button", { name: /^Switch to/ }).click();
  expect(await page.evaluate(() => Object.keys(localStorage))).toEqual(["knownlogin-theme"]);
  expect(await context.cookies()).toEqual([]);
});

test("the browser enforces the policy, and shared links have a title and a picture", async ({ page, request, baseURL }) => {
  await page.goto("/");
  const other = await page.context().newPage(); // the checks after every test would count these as faults
  await other.goto(page.url());
  const blocked = await other.evaluate(async () => {
    const broken: string[] = [];
    document.addEventListener("securitypolicyviolation", (event) => broken.push(event.effectiveDirective));
    await fetch("social-preview.png").catch(() => undefined);
    const button = document.createElement("button");
    try {
      button.setAttribute("onclick", "window.hacked = 1");
    } catch {
      // Refused by trusted-types already. Older browsers get as far as script-src.
    }
    document.body.append(button);
    button.click();
    button.remove();
    await new Promise((resolve) => setTimeout(resolve, 100));
    return [broken, (window as any).hacked];
  });
  expect(blocked[0]).toContain("connect-src");
  expect(blocked[1]).toBeUndefined();

  const html = await (await request.get(baseURL!)).text();
  const content = (name: string) => new RegExp(`(?:name|property)="${name}" content="([^"]*)"`).exec(html)?.[1]?.replaceAll("&#39;", "'");
  expect(html.indexOf("Content-Security-Policy")).toBeLessThan(html.indexOf("<script"));
  expect(html).not.toContain("unsafe-");
  expect(content("og:title")).toBe("KnownLogin: a stolen password shouldn't be enough");
  expect(content("og:description")).toBe(content("description"));
  expect(content("og:url")).toBe("https://sangamesh.is-a.dev/KnownLogin/");
  expect(content("og:image")).toBe("https://sangamesh.is-a.dev/KnownLogin/social-preview.png");
  const picture = await (await request.get(`${baseURL}social-preview.png`)).body();
  expect([picture.readUInt32BE(16), picture.readUInt32BE(20)]).toEqual([1280, 640]);
  expect([content("og:image:width"), content("og:image:height")]).toEqual(["1280", "640"]);
});

test("each build has only its own code", async ({ page, request }) => {
  await page.goto("/"); // for the checks that run after every test
  const read = async (address: string) => {
    const html = await (await request.get(address)).text();
    const files = [...html.matchAll(/(?:src|href)="([^"]+\.(?:js|css))"/g)].map(([, file]) => new URL(file!, address).href);
    expect(files.length).toBeGreaterThan(2);
    return html + (await Promise.all(files.map(async (file) => (await request.get(file)).text()))).join();
  };
  const demo = ["Reset demo", "No server or real accounts", "Testfjord Broadband", "browser-demo", "knownlogin-theme", "fails_24h >= 10"];
  const full = ["/auth/login", "/account/delete", "X-CSRF-Token", "__Host-session"];
  const [inDemo, inFull] = [await read("http://localhost:8080/KnownLogin/"), await read("http://localhost:8000/")];
  for (const text of demo) expect([text, inDemo.includes(text), inFull.includes(text)]).toEqual([text, true, false]);
  for (const text of full) expect([text, inDemo.includes(text), inFull.includes(text)]).toEqual([text, false, true]);
  // Nothing in the finished files names a computer or a folder of the person who built them.
  for (const file of readdirSync("dist-pages", { recursive: true, encoding: "utf8" }).filter((name) => /\.(html|js|css)$/.test(name)))
    expect(readFileSync(`dist-pages/${file}`, "utf8"), file).not.toMatch(/[A-Z]:[\\/]Users|localhost:\d/);
});
