import type { BrowserContext, Page } from "@playwright/test";
import { accessible, expect, heading, status, test } from "./kit";

interface User {
  name: string;
  password: string;
}

const newUser = async (page: Page, role = "user"): Promise<User> => (await page.request.get(`/test/new/${role}`)).json();
const nextCode = async (page: Page, { name }: User): Promise<string> =>
  (await (await page.request.get(`/test/code/${name}`)).json()).code;

function from(context: BrowserContext, network: "10" | "20") {
  const part = () => 1 + Math.floor(Math.random() * 250);
  return context.setExtraHTTPHeaders({ "X-Forwarded-For": `${network}.${part()}.${part()}.${part()}` });
}

async function logIn(page: Page, { name, password }: User) {
  await page.getByLabel("Name", { exact: true }).fill(name);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Log in" }).click();
}

async function enterCode(page: Page, code: string) {
  await expect(heading(page, "Was this you?")).toBeFocused();
  await page.getByLabel("Sign-in code").fill(code);
  await page.getByRole("button", { name: "Finish login" }).click();
}

const logOut = (page: Page) => page.getByRole("button", { name: "Log out" }).click();
const signedInAs = (page: Page, { name }: User) => expect(page.getByText(`You are signed in as ${name}.`)).toBeVisible();

async function analyst(page: Page): Promise<User> {
  const eva = await newUser(page, "analyst");
  await page.goto("/");
  await logIn(page, eva);
  await enterCode(page, await nextCode(page, eva));
  await signedInAs(page, eva);
  return eva;
}

/** A second person with their own browser. */
async function another(page: Page): Promise<Page> {
  const context = await page.context().browser()!.newContext({ baseURL: new URL(page.url()).origin });
  await from(context, "10");
  return context.newPage();
}

test("a normal user logs in and out, and sees nothing of the demo or of the analyst pages", async ({ page, context }) => {
  const ann = await newUser(page);
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Log in");
  await expect(page.getByRole("navigation")).toHaveCount(0);
  await accessible(page);

  await page.getByRole("link", { name: "Privacy" }).click(); // for everyone, before any login
  await expect(page.getByText("What is stored, why and for how long")).toBeVisible();
  await page.goBack();

  await page.getByRole("button", { name: "Log in" }).click();
  await expect(page.getByRole("alert")).toHaveText("Enter your name and your password.");
  await expect(page.getByLabel("Name", { exact: true })).toBeFocused();
  for (const name of [ann.name, "nobody-has-this-name"]) {
    await logIn(page, { name, password: "not the password" });
    await expect(page.getByRole("alert")).toHaveText("Wrong name or password.");
    await expect(page.getByLabel("Password", { exact: true })).toBeFocused();
    await expect(page.getByLabel("Password", { exact: true })).toHaveValue("");
  }
  await accessible(page);

  await logIn(page, ann);
  await signedInAs(page, ann);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Your account");
  await expect(page.getByRole("heading", { level: 1 })).toBeFocused();
  await expect(page.locator("body")).not.toContainText(/Demo data|Try a login|Live logins|Model results|How it works|sample/i);
  await accessible(page);
  for (const cookie of await context.cookies())
    expect([cookie.httpOnly, cookie.secure, cookie.sameSite]).toEqual([true, true, "Strict"]);

  for (const address of ["/logins", "/logins/1", "/results", "/how-it-works"]) {
    await page.goto(address);
    await expect(page.getByText("Only analysts can see this page.")).toBeVisible();
  }
  for (const address of ["/analyst/logins", "/analyst/logins/1", "/analyst/results/week3", "/analyst/results/cutoffs"])
    expect(await status(page, address)).toBe(403);

  await logOut(page);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Log in");
  await expect(page.getByRole("heading", { level: 1 })).toBeFocused();
  expect(await status(page, "/auth/me")).toBe(401);
});

test("a new country needs a code, and the page never says why", async ({ page, context }) => {
  const ann = await newUser(page);
  await page.goto("/");
  await from(context, "10");
  await logIn(page, ann);
  await signedInAs(page, ann); // the first login ever is allowed
  await logOut(page);

  await from(context, "20");
  await logIn(page, ann);
  await expect(heading(page, "Was this you?")).toBeFocused();
  await expect(page.locator("main")).not.toContainText(/points|country|provider|demo/i);
  await accessible(page);
  expect(await status(page, "/auth/me")).toBe(401);
  await page.getByRole("button", { name: "Finish login" }).click();
  await expect(page.getByRole("alert")).toHaveText("The code has 6 digits.");
  const code = await nextCode(page, ann);
  await enterCodeAgain(page, code === "000000" ? "000001" : "000000");
  await expect(page.getByRole("alert")).toContainText("That code is wrong or too old.");
  await expect(page.getByLabel("Sign-in code")).toBeFocused();
  await enterCodeAgain(page, code);
  await signedInAs(page, ann);
});

async function enterCodeAgain(page: Page, code: string) {
  await page.getByLabel("Sign-in code").fill(code);
  await page.getByLabel("Sign-in code").press("Enter");
}

test("five wrong codes lock the account until an analyst unlocks it", async ({ page, context }) => {
  const ann = await newUser(page);
  await page.goto("/");
  await from(context, "10");
  await logIn(page, ann);
  await signedInAs(page, ann);
  await logOut(page);
  await from(context, "20");
  await logIn(page, ann);
  await expect(heading(page, "Was this you?")).toBeFocused();
  const right = await nextCode(page, ann);
  for (let i = 0; i < 5; i++) {
    const answer = page.waitForResponse("**/auth/mfa");
    await enterCodeAgain(page, right.startsWith("1") ? "000000" : "111111");
    await answer;
  }
  await expect(heading(page, "This account is locked for now")).toBeFocused();
  await accessible(page);
  await page.getByRole("button", { name: "Back to login" }).click();
  await expect(heading(page, "Name and password")).toBeFocused();
  await logIn(page, ann);
  await expect(heading(page, "This account is locked for now")).toBeFocused(); // also with the right password

  const desk = await another(page);
  await analyst(desk);
  await desk.goto("/logins");
  await expect(desk.getByText("The logins of all users.")).toBeVisible();
  await expect(desk.locator("body")).not.toContainText(/Demo data|sample|earlier logins/i);
  await desk.getByText("More filters").click();
  await desk.getByLabel("User name").fill(ann.name);
  await expect(desk.locator(".logins tbody tr")).toHaveCount(3);
  await desk.locator(".logins a").first().click();
  await expect(desk.getByText(/^Locked until /)).toBeVisible();
  await expect(desk.getByText(/^Without the lock, at 45, this login with 65 points would be: Code needed/)).toBeVisible();
  await expect(desk.getByText("Compared with 1 earlier login that counts as usual.")).toBeVisible();
  await expect(desk.getByLabel("Note")).toHaveValue("");
  await accessible(desk);
  await desk.getByRole("button", { name: "Unlock account" }).click();
  await expect(desk.getByRole("alert")).toContainText("Write a short note first");
  await desk.getByLabel("Note").fill("<script>alert(1)</script> Ann called.");
  await desk.getByRole("button", { name: "Unlock account" }).click();
  await expect(desk.getByText(`Unlocked. ${ann.name} can log in again.`)).toBeVisible();
  await expect(desk.getByLabel("Note")).toBeFocused();
  await expect(desk.getByLabel("Note")).toHaveValue("");
  await expect(desk.getByRole("button", { name: "Unlock account" })).toHaveCount(0);
  await expect(desk.locator(".timeline")).toContainText("Account unlocked by you");
  await expect(desk.locator(".history")).toContainText(/Unlocked .* by you/);
  await expect(desk.locator(".history")).toContainText("<script>alert(1)</script> Ann called."); // plain text
  await desk.context().close();

  await page.getByRole("button", { name: "Back to login" }).click();
  await logIn(page, ann);
  await enterCode(page, await nextCode(page, ann));
  await signedInAs(page, ann);
});

test("an analyst writes a note, and a takeover signs the user out", async ({ page, context }) => {
  const ann = await newUser(page);
  await page.goto("/");
  await from(context, "20");
  await logIn(page, ann);
  await signedInAs(page, ann);

  const desk = await another(page);
  const eva = await analyst(desk);
  await desk.getByRole("link", { name: "Live logins" }).click();
  await desk.getByRole("row", { name: new RegExp(eva.name) }).getByRole("link").click();
  await expect(desk.getByText("This is an analyst, and analysts always need a code.")).toBeVisible();
  await expect(desk.getByText("This is an analyst, who always needs a code. The cutoff changes nothing here.")).toBeVisible();
  await expect(desk.getByText("This is your own login. Another analyst has to judge it.")).toBeVisible();
  await expect(desk.getByRole("button", { name: "Takeover" })).toHaveCount(0);
  await desk.keyboard.press("Escape");
  await desk.getByRole("row", { name: new RegExp(ann.name) }).getByRole("link").click();
  await expect(desk.getByText("This was the first login ever", { exact: false }).first()).toBeVisible();
  await expect(desk.getByRole("cell", { name: "<b>Abroad</b> Net" })).toBeVisible(); // plain text
  await expect(desk.getByText("Preview only. The live cutoff stays at 45.")).toBeVisible();
  await desk.getByRole("button", { name: "Takeover" }).click();
  await expect(desk.getByRole("alert")).toContainText("Write a short note first");
  await desk.getByLabel("Note").fill("Ann was on holiday.");
  await desk.getByRole("button", { name: "Takeover" }).click();
  await expect(desk.getByText(/^Saved as takeover/)).toBeVisible();
  await expect(desk.locator(".history")).toContainText("Ann was on holiday.");
  await expect(desk.locator(".timeline")).toContainText("Marked as takeover by you");

  // A half-written note belongs to this analyst, not to the next one in the same browser.
  await desk.getByLabel("Note").fill("Half a note");
  const incident = new URL(desk.url()).pathname;
  await desk.context().clearCookies();
  await expect(desk.getByText(/^You are signed out/)).toBeVisible({ timeout: 10_000 });
  await desk.getByRole("button", { name: "Log in again" }).click();
  await logIn(desk, eva);
  await enterCode(desk, await nextCode(desk, eva));
  await expect(desk.getByLabel("Note")).toHaveValue("Half a note");
  expect(new URL(desk.url()).pathname).toBe(incident);
  await desk.context().close();

  await page.reload();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Log in");
});

test("the model results are for analysts", async ({ page }) => {
  await analyst(page);
  await page.getByRole("link", { name: "Model results" }).click();
  await expect(heading(page, /^XGBoost won/)).toBeVisible();
  await expect(page.locator("body")).not.toContainText("Demo data");
  await accessible(page);
});

test("the login page works with the keyboard, at 320 pixels and in trouble", async ({ page }) => {
  const ann = await newUser(page);
  await page.setViewportSize({ width: 320, height: 256 });
  await page.goto("/");
  await accessible(page);
  const answers: [object | "abort", string][] = [
    [{ status: 429, headers: { "Retry-After": "42" }, json: {} }, "Too many tries. Wait 42 seconds, then try again."],
    [{ status: 503, json: {} }, "The server is full or not ready. Try again later."],
    ["abort", "The server is not answering. Check that it is running, then try again."],
  ];
  for (const [answer, words] of answers) {
    await page.route("**/auth/login", (route) => (answer === "abort" ? route.abort() : route.fulfill(answer)), { times: 1 });
    await logIn(page, { ...ann, password: "x" });
    await expect(page.getByRole("alert")).toHaveText(words);
  }
  await page.reload();
  await expect(page.getByLabel("Name", { exact: true })).toBeVisible();
  for (const [field, text] of [["Name", ann.name], ["Password", ann.password]] as const) {
    for (let i = 0; i < 6 && !(await page.getByLabel(field, { exact: true }).evaluate((one) => one === document.activeElement)); i++)
      await page.keyboard.press("Tab");
    await expect(page.getByLabel(field, { exact: true })).toBeFocused();
    await page.keyboard.type(text);
  }
  await page.keyboard.press("Enter");
  await signedInAs(page, ann);
});

// --- the own data ---

const confirm = async (page: Page, { password }: User, code: string, button: string) => {
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByLabel("Code from your authenticator app").fill(code);
  await page.getByRole("button", { name: button }).click();
};

test("a user downloads their data, and only with password and code", async ({ page }) => {
  const ann = await newUser(page);
  await page.goto("/");
  await logIn(page, ann);
  await signedInAs(page, ann);
  await page.getByRole("button", { name: "Download my data" }).press("Enter");
  await expect(page.getByLabel("Password", { exact: true })).toBeFocused();
  await accessible(page);

  await page.getByRole("button", { name: "Download", exact: true }).click();
  await expect(page.getByRole("alert")).toHaveText("Enter your password and the 6 digits of the code.");
  const code = await nextCode(page, ann);
  await confirm(page, { ...ann, password: "not the password" }, code, "Download");
  await expect(page.getByRole("alert")).toContainText("Wrong password or code.");
  await expect(page.getByLabel("Password", { exact: true })).toBeFocused();
  await accessible(page);

  const saved = page.waitForEvent("download");
  await confirm(page, ann, code, "Download");
  const file = await saved;
  expect(file.suggestedFilename()).toBe("knownlogin-data.json");
  const data = JSON.parse((await (await file.createReadStream()).toArray()).join(""));
  expect(data.account.name).toBe(ann.name);
  expect(data.logins[0].decision).toBe("Allowed without a code");
  expect(JSON.stringify(data.logins)).not.toMatch(/score|points|cutoff/i);
  await expect(page.getByText("The download has started.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Download my data" })).toBeFocused();
});

test("a user deletes their account, and it is gone", async ({ page }) => {
  const ann = await newUser(page);
  await page.goto("/");
  await logIn(page, ann);
  await signedInAs(page, ann);
  await page.getByRole("button", { name: "Delete my account" }).click();
  await expect(page.getByText("Nobody can undo this.", { exact: false })).toBeVisible();
  await page.getByRole("button", { name: "Cancel" }).click();
  await expect(page.getByRole("button", { name: "Delete my account" })).toBeFocused();
  await page.getByRole("button", { name: "Delete my account" }).click();

  // The real limit is tested in the API. All browsers here share one database.
  const code = await nextCode(page, ann);
  await page.route("**/account/delete", (route) => route.fulfill({ status: 409, json: { detail: "" } }), { times: 1 });
  await confirm(page, ann, code, "Delete it for good");
  await expect(page.getByRole("alert")).toContainText("Your account was not deleted. Try again in an hour.");
  await accessible(page);

  await confirm(page, ann, code, "Delete it for good");
  await expect(page.getByText("Your account and its logins were deleted.")).toBeVisible();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Log in");
  await accessible(page);
  await logIn(page, ann);
  await expect(page.getByRole("alert")).toHaveText("Wrong name or password.");
});

test("sign out everywhere also ends the session on another device", async ({ page }) => {
  const ann = await newUser(page);
  await page.goto("/");
  await logIn(page, ann);
  await signedInAs(page, ann);
  const phone = await another(page);
  await phone.goto("/");
  await logIn(phone, ann);
  await enterCodeIfAsked(phone, ann);
  await signedInAs(phone, ann);
  await page.getByRole("button", { name: "Sign out everywhere" }).click();
  await expect(page.getByText("You are signed out on every device.")).toBeVisible();
  expect(await status(page, "/auth/me")).toBe(401);
  expect(await status(phone, "/auth/me")).toBe(401);
  await phone.context().close();
});

async function enterCodeIfAsked(page: Page, user: User) {
  const asked = heading(page, "Was this you?");
  await expect(asked.or(page.getByText("You are signed in as"))).toBeVisible();
  if (await asked.isVisible()) await enterCode(page, await nextCode(page, user));
}

test("an analyst reads why they cannot delete their own account", async ({ page }) => {
  await analyst(page);
  await expect(page.getByText("Analysts cannot do this themselves.", { exact: false })).toBeVisible();
  await expect(page.getByRole("button", { name: "Delete my account" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Download my data" })).toBeVisible();
  await accessible(page);
});
