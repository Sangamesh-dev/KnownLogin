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
      await expect(page.getByText(`${one.rules[0]}, new internet provider, new IP address.`)).toBeVisible();
      await accessible(page);
      expect(await status(page, "/auth/me")).toBe(401);
      await enterCode(page);
    }
    await expect(heading(page, one.title)).toBeFocused();
    await expect(page.getByText("Let in", { exact: true })).toHaveCount(one.code ? 1 : 0);
    expect(await status(page, "/auth/me")).toBe(200);
    await accessible(page);

    await openIncident(page);
    const panel = page.getByRole("complementary", { name: /^Incident/ });
    await expect(panel.getByText(`${one.points} points. We ask for a code at 45.`)).toBeVisible();
    for (const rule of one.rules) await expect(panel.getByRole("cell", { name: rule })).toBeVisible();
    await expect(panel.getByText("Let in", { exact: true })).toHaveCount(one.code ? 1 : 0);
    if (one.rules.includes("New internet provider")) {
      const provider = one.pick.test("New country") ? /^Exemplo Telecom New AS64498$/ : /^Demohavn Mobile New AS64497$/;
      await expect(panel.getByRole("cell", { name: provider })).toBeVisible();
    }
    if (!one.rules.length) await expect(panel.getByText("No rule fired")).toBeVisible();
    if (one.pick.test("Password guessing")) await expect(panel.getByText(/^5 wrong passwords/)).toBeVisible();
    await expect(panel).not.toContainText(/out of 100|probab/i);
    // Points are never a percentage. Only the measured shares in "What if?" are.
    for (const part of await panel.locator("section:not(:has(.what-if))").all()) await expect(part).not.toContainText("%");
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

  await page.getByLabel("Note").fill(" ");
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

test("one click gives a verdict, and the buttons are always in view", async ({ page }) => {
  await page.goto("/");
  await logIn(page, /^Copied device/);
  await openIncident(page);
  const takeover = page.getByRole("button", { name: "Takeover" });
  for (const height of [640, 900]) {
    await page.setViewportSize({ width: page.viewportSize()!.width, height });
    for (const end of [0, 1e6]) {
      await page.evaluate((top) => [window, document.querySelector(".investigation")!].forEach((one) => one.scrollTo(0, top)), end);
      await expect(takeover).toBeInViewport({ ratio: 1 });
      await expect(page.getByRole("button", { name: "Real user" })).toBeInViewport({ ratio: 1 });
    }
  }
  await takeover.click();
  await expect(page.getByText(/^Saved as takeover/)).toBeInViewport();
  await expect(page.locator(".history")).toContainText("Marked during the demo");
  await page.getByRole("button", { name: "Real user" }).click();
  await expect(page.getByText(/^Saved as real user/)).toBeVisible();
  await expect(page.locator(".history li")).toHaveCount(2);
});

test("on a small laptop the points, the reason and the code box fit without scrolling", async ({ page }) => {
  await page.setViewportSize({ width: 1024, height: 768 });
  await page.goto("/");
  await logIn(page, /^New country/);
  const parts = [
    page.getByText("65 points. We ask for a code at 45."),
    page.getByText("New country, new internet provider, new IP address."),
    page.getByLabel("Sign-in code"),
    page.getByRole("button", { name: "Finish login" }),
  ];
  let last = 0;
  for (const part of parts) {
    await expect(part).toBeInViewport({ ratio: 1 });
    const top = (await part.boundingBox())!.y;
    expect(top).toBeGreaterThan(last);
    last = top;
  }
  const [field, code] = [(await parts[2]!.boundingBox())!, (await page.locator(".demo-code").boundingBox())!];
  expect(code.y - (field.y + field.height)).toBeLessThan(20); // beside the box or right under it
  await expect(page.locator(".demo-code")).toBeInViewport({ ratio: 1 });
});

test.describe("in India", () => {
  test.use({ timezoneId: "Asia/Kolkata" });
  test("the time of day is local, with UTC in small text", async ({ page }) => {
    await page.goto("/");
    await logIn(page, /^Usual login/);
    await openIncident(page);
    const cell = page.getByRole("row", { name: /^Time of day/ }).getByRole("cell").last();
    await expect(cell).toHaveText(
      /^(05:30-11:30 {1,2}00:00-06:00|11:30-17:30 {1,2}06:00-12:00|17:30-23:30 {1,2}12:00-18:00|23:30-05:30 {1,2}18:00-24:00) UTC$/,
    );
  });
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
  expect(await page.evaluate(() => [(window as any).hacked, document.querySelectorAll("img:not(.brand img)").length])).toEqual([undefined, 0]);
  await page.unrouteAll({ behavior: "ignoreErrors" }); // the list may be asking again right now
});

test("the privacy page is one click away and says what is stored", async ({ page, context }) => {
  await page.goto("/");
  await page.getByRole("link", { name: "Privacy" }).click();
  await expect(page).toHaveURL(/\/privacy$/);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Privacy");
  await expect(page).toHaveTitle("Privacy - KnownLogin");
  await expect(page.getByRole("row", { name: /^Each login/ })).toContainText("90 days");
  await expect(page.getByRole("row", { name: /^What analysts decided/ })).toContainText("365 days");
  // Every cookie of this browser is explained.
  const cookies = await context.cookies();
  expect(cookies.length).toBeGreaterThan(0);
  for (const { name } of cookies) await expect(page.getByRole("rowheader", { name, exact: true })).toBeVisible();
  await accessible(page);
  await page.goBack();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Try a login");
});
