import type { Page } from "@playwright/test";
import { accessible, enterCode, expect, heading, logIn, openIncident, test } from "./kit";

test("everything works with only the keyboard", async ({ page }) => {
  const press = (key: string) => page.keyboard.press(key);
  const focused = page.locator(":focus");
  /** Tab on until the named control has the focus. It must be visible and not covered. */
  async function tabTo(name: string) {
    for (let steps = 0; steps < 15; steps++) {
      await press("Tab");
      const reached = await focused.evaluate(async (one) => {
        await Promise.allSettled(document.getAnimations().map((moving) => moving.finished));
        const box = one.getBoundingClientRect();
        const top = document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2);
        const seen = one.contains(top) || Boolean(top?.contains(one)) || one.className === "skip";
        const ring = getComputedStyle(one).outlineStyle !== "none" || one.closest(".logins") !== null;
        const label = (one as HTMLInputElement).labels?.[0]?.textContent ?? one.textContent;
        return { label: label ?? "", good: seen && ring };
      });
      expect(reached.good, `${reached.label} is visible and shows the focus`).toBe(true);
      if (reached.label.includes(name)) return;
    }
    throw new Error(`Tab never reached ${name}`);
  }

  await page.goto("/");
  await page.getByRole("button", { name: "Log in" }).waitFor();
  await tabTo("Skip to the page");
  await press("Enter");
  await tabTo("New country, known device");
  await press("ArrowDown");
  await press("ArrowDown");
  await press("ArrowUp");
  await press("ArrowUp");
  await tabTo("Log in");
  await press("Enter");
  await expect(heading(page, "Was this you?")).toBeFocused();
  await tabTo("Sign-in code");
  await page.keyboard.type((await page.locator(".big").textContent())!);
  await press("Enter");
  await expect(heading(page, "Let in after the code")).toBeFocused();
  await tabTo("See the full incident");
  await press("Enter");
  await expect(heading(page, /^Incident/)).toBeFocused();
  await heading(page, "Your verdict").waitFor();
  await tabTo("Close");
  await tabTo("Note");
  await page.keyboard.type(" It was me");
  await tabTo("Takeover");
  await tabTo("Real user");
  await press("Space");
  await expect(page.getByText(/^Saved as real user/)).toBeVisible();
  await press("Escape");
  await expect(page).toHaveURL("/logins");
  await expect(focused).toHaveAttribute("id", /^login-/);
  await press("Enter");
  await expect(heading(page, /^Incident/)).toBeFocused();
});

test("the panel has its own address: row, reload, Back, Esc and a kept draft", async ({ page }) => {
  await page.goto("/");
  await logIn(page, /^Usual login/);
  const id = await openIncident(page);
  await page.getByLabel("Note").fill("Half a note");
  await page.keyboard.press("Escape");
  const row = page.locator(`#login-${id}`);
  await expect(row).toBeFocused();

  await page.getByRole("row").filter({ has: row }).getByText("Norway").click({ force: true }); // the link covers its row
  await expect(page).toHaveURL(`/logins/${id}`);
  await expect(page.getByLabel("Note")).toHaveValue("Half a note");
  await expect(page).toHaveTitle(`Incident ${id} - KnownLogin`);
  const wide = page.viewportSize()!.width >= 1200;
  await expect(page.getByRole("table", { name: /^Logins/ })).toBeVisible({ visible: wide });
  if (wide) {
    // The table stays usable: open another login beside it.
    await page.getByRole("row", { name: /sample-chen.*Spain/ }).click();
    await expect(page.getByText("Sample data is read-only.")).toBeVisible();
    await expect(page.getByLabel("Note")).toHaveCount(0);
    await page.goBack();
  }
  await page.reload();
  await expect(heading(page, `Incident ${id}`)).toBeFocused();
  await page.goBack();
  await expect(page).toHaveURL("/logins");
  await expect(row).toBeFocused();
  await accessible(page);
});

const WAITING = ["Waiting for the sign-in code. Nobody is signed in yet.", "Waiting for the code"] as const;
const NEVER = ["Nobody got in. The code was never entered.", "Code never entered"] as const;

/** One tab waits for a code, the other has that login open. Both belong to the same visitor. */
async function watchWaitingLogin(page: Page) {
  const other = await page.context().newPage();
  await other.goto("/");
  await logIn(other, /^New country/);
  await other.getByRole("button", { name: "Fill it in" }).waitFor();
  await page.goto("/logins");
  await page.locator("table.logins tbody a").first().click();
  const says = async ([panel, table]: readonly [string, string]) => {
    await expect(page.locator(".investigation")).toContainText(panel, { timeout: 8000 });
    await expect(page.locator("tr.open td").last()).toContainText(table, { timeout: 200 }); // at the same moment
  };
  await says(WAITING);
  return { other, says };
}

test("while the panel is open, the right code changes it and the table together", async ({ page }) => {
  const { other, says } = await watchWaitingLogin(page);
  await page.getByLabel("Note").fill("Half a note");
  await enterCode(other);
  await says(["Let in after the right sign-in code.", "Signed in"]);
  await expect(page.locator(".investigation")).toContainText("Right code. Let in");
  await expect(page.getByLabel("Note")).toHaveValue("Half a note");
});

test("while the panel is open, a lock changes it and the table together", async ({ page }) => {
  const { other, says } = await watchWaitingLogin(page);
  const right = await other.locator(".big").textContent();
  await other.getByLabel("Sign-in code").fill(right === "000000" ? "000001" : "000000");
  for (let tries = 1; tries <= 5; tries++) {
    const answered = other.waitForResponse("**/auth/mfa");
    await other.getByRole("button", { name: "Finish login" }).click();
    await answered;
  }
  await says(["Too many wrong codes. This account was locked for a short time.", "Locked out"]);
  await expect(page.locator(".investigation .label").first()).toHaveText("Blocked");
});

test("a code that ran out changes the panel and the table together, also when the list is paused", async ({ page }) => {
  // tests_api checks when the server says so. Here nobody waits five minutes for it.
  let ranOut = false;
  await page.route("**/analyst/logins**", async (route) => {
    const reply = await route.fetch();
    const text = await reply.text();
    await route.fulfill({ response: reply, body: ranOut ? text.replaceAll('"waiting_for_code"', '"code_expired"') : text });
  });
  const { says } = await watchWaitingLogin(page);
  await page.getByRole("button", { name: "Pause", includeHidden: true }).dispatchEvent("click");
  ranOut = true;
  await says(NEVER);
  await accessible(page);
});

test("a takeover verdict ends the wait in the panel and the table", async ({ page }) => {
  const { says } = await watchWaitingLogin(page);
  await page.getByRole("button", { name: "Takeover" }).click();
  await says(NEVER);
});

test("new logins are counted, not pushed in, and Pause stops asking", async ({ page }) => {
  await page.clock.install();
  await page.goto("/logins");
  const rows = page.locator(".logins tbody tr");
  await expect(rows).toHaveCount(25);
  const first = await rows.first().textContent();
  await page.evaluate(async () => {
    const me = await (await fetch("/demo/visitor")).json();
    await fetch("/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: me.user, password: me.password, scenario: "copied_device" }),
    });
  });
  await page.clock.runFor(5000);
  const news = page.getByRole("button", { name: "Show 1 new login" });
  await expect(news).toBeVisible();
  expect(await rows.first().textContent()).toBe(first);
  await news.click();
  await expect(rows.first()).toContainText("demo-");
  await expect(news).toHaveCount(0);

  await page.getByRole("button", { name: "Pause" }).click();
  await expect(page.getByRole("button", { name: "Pause", pressed: true })).toBeVisible();
  let asked = 0;
  page.on("request", () => asked++);
  await page.clock.runFor(20000);
  expect(asked).toBe(0);
});

test("filters, pages and the empty list", async ({ page }) => {
  await page.goto("/logins");
  const rows = page.locator(".logins tbody tr");
  await expect(rows).toHaveCount(25);
  await page.getByRole("button", { name: "Older" }).click();
  await expect(page.getByText("Page 2")).toBeVisible();
  await expect(heading(page, "Live logins")).toBeFocused();
  await expect(rows).toHaveCount(7);
  await page.getByRole("button", { name: "Newer" }).click();
  await expect(rows).toHaveCount(25);

  await page.getByLabel("Decision").selectOption("Code needed");
  await expect(rows.filter({ hasNotText: "Code needed" })).toHaveCount(0);
  await expect(rows.first()).toBeVisible();
  await page.getByLabel("Rule that fired").selectOption("Many wrong passwords just before");
  await expect(rows).toHaveCount(1);
  await page.getByText("More filters").click();
  await accessible(page);
  await page.getByLabel("User name").fill("nobody");
  await expect(page.getByText("No login matches these filters.")).toBeVisible();
  await accessible(page);
  await page.getByRole("button", { name: "Clear filters" }).click();
  await expect(rows).toHaveCount(25);
  await expect(page.getByLabel("User name")).toHaveValue("");
  await expect(heading(page, "Live logins")).toBeFocused();
  await page.getByLabel(/^Show the 40 earlier logins/).check();
  await expect(rows.filter({ hasText: "demo-" }).first()).toBeVisible();
});

test("a server that is down, busy or broken, and a user that ran out", async ({ page }) => {
  const alert = page.getByRole("alert");
  await page.route("**/mode", (route) => route.abort());
  await page.goto("/");
  await expect(alert).toContainText("The server is not answering.");
  await accessible(page);
  await page.unroute("**/mode");
  await page.route("**/demo/visitor", (route) => route.fulfill({ status: 503, json: {} })); // too many visitors
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(alert).toContainText("The server is full or not ready.");
  await page.unroute("**/demo/visitor");
  await page.getByRole("button", { name: "Try again" }).click();

  await page.route("**/auth/login", (route) => route.fulfill({ status: 429, headers: { "Retry-After": "7" }, json: {} }));
  await logIn(page, /^Usual login/);
  await expect(alert).toHaveText("Too many tries. Wait 7 seconds, then try again.");
  await page.unroute("**/auth/login");

  await page.route("**/analyst/logins?**", (route) => route.fulfill({ status: 500, json: {} }));
  await page.getByRole("link", { name: "Live logins" }).click();
  await expect(alert).toContainText("Something went wrong on the server.");
  await accessible(page);
  await page.unroute("**/analyst/logins?**");
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.locator(".logins")).toBeVisible();

  await page.context().clearCookies(); // what is left after the hour
  await page.locator(".logins tbody tr").first().click();
  await expect(alert).toContainText("deleted after an hour");
  await accessible(page);
  await page.getByRole("button", { name: "Start again" }).click();
  await expect(heading(page, "Your verdict")).toBeVisible();
});

test("motion is short, and off for people who ask for less", async ({ page }) => {
  const running = () => page.evaluate(() => document.getAnimations().map((one) => one.effect?.getTiming().duration));
  await page.goto("/logins");
  await page.locator(".logins a").first().click();
  expect(await running()).toContain(220);
  await page.keyboard.press("Escape");
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.locator(".logins a").first().click();
  await heading(page, /^Incident/).waitFor();
  expect(await running()).toEqual([]);
});

test("the list fits at every width, also beside the panel", async ({ page }) => {
  await page.goto("/");
  await logIn(page, /^Usual login/); // the demo name is the longest one
  await expect(heading(page, "Let in, no questions asked")).toBeVisible();
  await page.goto("/logins");
  const list = page.locator(".logins");
  await list.waitFor();
  for (const open of [false, true]) {
    if (open) await page.getByRole("row", { name: /sample-chen.*Spain/ }).getByRole("link").click();
    for (const width of [320, 600, 899, 900, 1000, 1100, 1199, 1200, 1280, 1366, 1440, 1920]) {
      await page.setViewportSize({ width, height: 800 });
      if (open && width < 1200) continue; // the panel takes the whole page
      const [box, room] = [(await list.boundingBox())!, (await page.locator(".list").boundingBox())!];
      expect(box.width, `${width} px, panel ${open}`).toBeLessThanOrEqual(room.width + 1);
      const panel = open ? (await page.locator(".investigation").boundingBox())!.x : width;
      expect(box.x + box.width, `${width} px, panel ${open}`).toBeLessThanOrEqual(panel);
      if (open) await expect(page.locator("html")).toHaveCSS("scrollbar-width", "none"); // only the panel's is left
      for (const name of await page.locator(".logins .name").all()) expect((await name.boundingBox())!.height).toBeLessThan(30);
      const device = page.getByRole("cell", { name: "Phone, Android, Chrome Mobile" }).first();
      if (await device.isVisible()) expect((await device.boundingBox())!.width).toBeGreaterThan(90);
    }
  }
});

test("at 200% and 400% zoom and with forced colours nothing is lost", async ({ page }) => {
  await page.goto("/");
  await logIn(page, /^New country/);
  for (const [width, height] of [[720, 450], [320, 256]]) {
    await page.setViewportSize({ width: width!, height: height! });
    await accessible(page);
  }
  await enterCode(page);
  await heading(page, "Let in after the code").waitFor();
  await openIncident(page);
  await accessible(page);
  await page.getByRole("button", { name: "Close" }).click();
  await accessible(page);
  await page.emulateMedia({ forcedColors: "active" });
  await expect(page.locator(".logins")).toContainText("Code needed");
});

test("an IP address can be copied, and the tick goes after 2 seconds", async ({ page, context, browserName }) => {
  if (browserName === "chromium") await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await page.clock.install();
  await page.goto("/logins");
  await page.getByRole("row", { name: /sample-chen.*Spain/ }).click();
  const button = page.getByRole("row", { name: /^IP address/ }).getByRole("button").last();
  const address = (await button.getAttribute("aria-label"))!.replace("Copy IP address ", "");
  expect(address).toMatch(/^[\d.]+$/);
  const box = (await button.boundingBox())!;
  expect(Math.min(box.width, box.height)).toBeGreaterThanOrEqual(24);
  await page.clock.pauseAt(Date.now() + 60_000);
  await button.focus();
  await page.keyboard.press("Enter");
  const said = page.locator(".compared [role=status]").last();
  await expect(said).toHaveText("Copied");
  await expect(button).toHaveAttribute("data-said", "Copied");
  if (browserName === "chromium") expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(address);
  await page.clock.runFor(1900);
  await expect(said).toHaveText("Copied");
  await page.clock.runFor(200);
  await expect(said).toHaveText("");
  await expect(button).not.toHaveAttribute("data-said");
  await page.evaluate(() => (navigator.clipboard.writeText = () => Promise.reject(new Error("no"))));
  await button.click();
  await expect(said).toHaveText("Not copied");
  await page.clock.resume(); // the checker needs a running clock
  await accessible(page);
});

test("the list says how old it is, when the connection is lost and when it returns", async ({ page }) => {
  await page.clock.install();
  await page.goto("/logins");
  const [age, alert, list] = [page.locator(".ago"), page.getByRole("alert"), page.locator(".logins")];
  await expect(list.locator("tbody tr")).toHaveCount(25);
  await page.clock.pauseAt(Date.now() + 60_000); // from here only runFor moves the time
  await expect(age).toHaveText("Last updated 0 seconds ago.");
  await page.clock.runFor(3000);
  await expect(age).toHaveText("Last updated 3 seconds ago.");
  await page.clock.runFor(2000);
  await expect(age).toHaveText("Last updated 0 seconds ago.");

  await page.route("**/analyst/logins?**", (route) => route.abort());
  await page.clock.runFor(5000);
  await expect(alert).toHaveText(/^Connection lost. The logins below may be out of date. We try again every 5 seconds./);
  await page.clock.runFor(125_000);
  await expect(age).toHaveText("Last updated 2 minutes ago.");
  await expect(page.getByText("Not live.")).toBeVisible();
  await expect(page.getByText("Checked every 5 seconds.")).toHaveCount(0);
  await expect(list).toHaveCSS("filter", "grayscale(1)");
  await page.clock.resume(); // the checker needs a running clock
  await accessible(page);
  await page.evaluate(() => window.scrollTo(0, 600));
  await expect(alert).toBeInViewport({ ratio: 1 });

  // Rows of other filters are never shown for the new ones.
  await page.getByLabel("Decision").selectOption("Code needed");
  await expect(list).toHaveCount(0);
  await expect(alert).toContainText("The server is not answering.");
  await expect(age).toHaveCount(0);

  await page.unroute("**/analyst/logins?**");
  await page.clock.runFor(5000);
  await expect(page.getByRole("status").filter({ hasText: "Connected again. The list is live." })).toBeVisible();
  await expect(alert).toHaveCount(0);
  await accessible(page);
  await expect(list.locator("tbody tr").filter({ hasNotText: "Code needed" })).toHaveCount(0);
  await expect(page.getByText("Checked every 5 seconds.")).toBeVisible();
  await page.clock.runFor(10_000);
  await expect(page.getByText("Connected again.")).toHaveCount(0);

  await page.getByRole("button", { name: "Pause" }).click();
  await page.clock.runFor(60_000);
  await expect(page.locator(".list .bar-row p")).toContainText(/Paused. Last updated 6\d seconds ago./);
});

test("older pages are kept up to date too", async ({ page }) => {
  await page.clock.install();
  await page.goto("/logins");
  await page.getByRole("button", { name: "Older" }).click();
  await expect(page.locator(".logins tbody tr")).toHaveCount(7);
  await page.route("**/analyst/logins?**before=**", async (route) => {
    const reply = await route.fetch();
    await route.fulfill({ response: reply, body: (await reply.text()).replaceAll('"verdict":null', '"verdict":"takeover"') });
  });
  await page.clock.runFor(5000);
  await expect(page.locator(".logins tbody tr").filter({ hasText: "Takeover" }).first()).toBeVisible();
});

test("an unknown address has its own page with a way back", async ({ page }) => {
  for (const path of ["/nothing", "/logins/x", "/how-it-works/nothing"]) {
    const reply = await page.goto(path);
    expect(reply!.status()).toBe(404);
    await expect(heading(page, "Page not found")).toBeVisible();
    await expect(page).toHaveTitle("Page not found - KnownLogin");
  }
  await accessible(page);
  await page.locator("main").getByRole("link", { name: "Try a login" }).click();
  await expect(page).toHaveURL("/");
  await expect(heading(page, "Try a login")).toBeFocused();
  await expect(page.getByRole("button", { name: "Log in" })).toBeVisible();
});
