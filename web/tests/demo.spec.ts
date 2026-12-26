import { accessible, enterCode, expect, heading, logIn, openIncident, status, test } from "./kit";

const SCENARIOS = [
  { pick: /^New country/, code: true, title: "Let in after the code", points: 65, rules: ["New country", "New internet provider", "New IP address"] },
  { pick: /^Usual login/, code: false, title: "Let in, no questions asked", points: 0, rules: [] },
  { pick: /^Copied device/, code: false, title: "We missed this one", points: 25, rules: ["New internet provider", "New IP address"] },
  { pick: /^New device at home/, code: false, title: "Let in without a code", points: 35, rules: ["New kind of device", "New operating system or browser"] },
  { pick: /^Password guessing/, code: true, title: "Let in after the code", points: 50, rules: ["Many wrong passwords just before", "New internet provider", "New IP address"] },
];

for (const one of SCENARIOS) {
  test(`from login to incident: ${one.pick.source.slice(1)}`, async ({ page }) => {
    await page.goto("/");
    await accessible(page);
    await logIn(page, one.pick);
    if (one.code) {
      await expect(heading(page, "Was this you?")).toBeFocused();
      await expect(page.getByText("Not you? Don't enter the code. This login can't finish without it.")).toBeVisible();
      await page.getByRole("button", { name: "Fill it in" }).waitFor();
      await accessible(page);
      expect(await status(page, "/auth/me")).toBe(401);
      await enterCode(page);
    }
    await expect(heading(page, one.title)).toBeFocused();
    expect(await status(page, "/auth/me")).toBe(200);
    await accessible(page);

    await openIncident(page);
    const panel = page.getByRole("complementary", { name: /^Incident/ });
    await expect(panel.getByText(`${one.points} points. We ask for a code at 45.`)).toBeVisible();
    for (const rule of one.rules) await expect(panel.getByRole("cell", { name: rule })).toBeVisible();
    if (!one.rules.length) await expect(panel.getByText("No rule fired")).toBeVisible();
    if (one.pick.test("Password guessing")) await expect(panel.getByText(/^5 wrong passwords/)).toBeVisible();
    await expect(panel).not.toContainText(/%|out of 100|probab/i);
    await expect(page.getByText("Demo data").filter({ visible: true })).toHaveCount(1);
    await expect(page.getByText("Built by Sangamesh Dandin.")).toBeVisible();
    await accessible(page);
  });
}

test("a wrong code says so, and five lock the account", async ({ page }) => {
  await page.goto("/");
  await logIn(page, /^New country/);
  const field = page.getByLabel("Sign-in code");
  await field.fill("12");
  await page.getByRole("button", { name: "Finish login" }).click();
  await expect(page.getByRole("alert")).toHaveText("The code has 6 digits.");
  const right = await page.locator(".big").textContent();
  await field.fill(right === "000000" ? "000001" : "000000");
  for (let tries = 1; tries <= 4; tries++) {
    const answered = page.waitForResponse("**/auth/mfa");
    await page.getByRole("button", { name: "Finish login" }).click();
    await answered;
    await expect(page.getByRole("alert")).toContainText("wrong or too old");
  }
  await accessible(page);
  await page.getByRole("button", { name: "Finish login" }).click();
  await expect(heading(page, "This account is locked")).toBeFocused();
  await accessible(page);
  await page.getByRole("button", { name: "Use a new temporary user" }).click();
  await expect(heading(page, "Try a login")).toBeFocused();
  await logIn(page, /^Usual login/);
  await expect(heading(page, "Let in, no questions asked")).toBeVisible();
});

// That the login also leaves the user's history is tested in tests_api/test_analyst.py. It cannot be
// seen here, because the demo starts every scenario from the same history.
test("a takeover ends the session and is kept with its note", async ({ page }) => {
  await page.goto("/");
  await logIn(page, /^Copied device/);
  await openIncident(page);
  expect(await status(page, "/auth/me")).toBe(200);

  await page.getByRole("button", { name: "Takeover" }).click();
  await expect(page.getByRole("alert")).toContainText("Write a short note first");
  await expect(page.getByLabel("Note")).toBeFocused();
  await page.getByLabel("Note").fill("Called them. It was not them.");
  await page.getByRole("button", { name: "Takeover" }).click();
  await expect(page.getByText(/^Saved as takeover/)).toBeVisible();
  await expect(page.getByText("Marked as takeover by you")).toBeVisible();
  await expect(page.locator(".history")).toContainText("Called them. It was not them.");
  expect(await status(page, "/auth/me")).toBe(401);
  await accessible(page);

  await page.reload();
  await expect(page.locator(".history")).toContainText("Called them. It was not them.");

  await page.goto("/");
  await logIn(page, /^Copied device/);
  await page.getByRole("button", { name: "Next: New device at home" }).click();
  await expect(page.getByRole("button", { name: "Log in" })).toBeFocused();
});

test("another visitor's login cannot be seen or judged, also not through the address", async ({ page, browser }) => {
  await page.goto("/");
  await logIn(page, /^Usual login/);
  const theirs = await openIncident(page);
  const name = await page.locator(".investigation .name").textContent();

  const other = await (await browser.newContext({ extraHTTPHeaders: { "X-Forwarded-For": "10.251.1.1" } })).newPage();
  await other.goto(`/logins/${theirs}`);
  await expect(other.getByText("There is no such login here.")).toBeVisible();
  await accessible(other);
  const csrf = await other.evaluate(async () => (await (await fetch("/demo/visitor")).json()).csrf_token);
  expect(await status(other, `/analyst/logins/${theirs}`)).toBe(404);
  expect(await status(other, `/analyst/logins/${theirs}/verdict`, { verdict: "takeover", note: "mine now" }, csrf)).toBe(404);
  await other.goto("/logins");
  await expect(other.getByText("sample-emil").first()).toBeVisible();
  await expect(other.getByText(name!)).toHaveCount(0);
  await other.context().close();
  expect(await status(page, "/auth/me")).toBe(200);
});

test("script tags in notes and device names are only text", async ({ page }) => {
  const EVIL = `<script>window.hacked=1</script><img src=x onerror="window.hacked=1">${"long".repeat(60)}`;
  await page.goto("/");
  await logIn(page, /^Usual login/);
  await openIncident(page);
  await page.getByLabel("Note").fill(EVIL);
  await page.getByRole("button", { name: "Real user" }).click();
  await expect(page.locator(".note")).toHaveText(EVIL);

  // The demo never takes a device name from the browser, so put one in the server's answer.
  await page.route("**/analyst/logins**", async (route) => {
    const text = await (await route.fetch()).text();
    await route.fulfill({ contentType: "application/json", body: text.replaceAll('"Chrome"', JSON.stringify(EVIL)) });
  });
  await page.reload();
  await expect(page.locator(".compared")).toContainText(EVIL);
  await accessible(page);
  await page.getByRole("button", { name: "Close" }).click();
  await expect(page.locator(".logins")).toContainText(EVIL);
  await accessible(page);
  expect(await page.evaluate(() => [(window as any).hacked, document.querySelectorAll("img").length])).toEqual([undefined, 0]);
});
