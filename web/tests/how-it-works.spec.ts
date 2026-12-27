import type { Page } from "@playwright/test";
import { accessible, enterCode, expect, heading, logIn, openIncident, test } from "./kit";

const button = (page: Page, name: string | RegExp) => page.getByRole("button", { name, exact: typeof name === "string" });
const says = (page: Page, text: string | RegExp) => expect(page.locator(".say")).toContainText(text);
const box = (page: Page, name: string) => page.locator(".box", { has: page.getByRole("button", { name }) });
/** What moves right now, on the whole page or in one part of it. */
const moving = (page: Page, part = "*") =>
  page.evaluate(
    (part) =>
      document
        .getAnimations()
        .filter((one) => one.playState === "running")
        .map((one) => (one.effect as KeyframeEffect).target as Element)
        .filter((one) => one.matches(part))
        .map((one) => one.closest(".now")?.tagName ?? "outside the active step"),
    part,
  );

/** From here only `pass` moves the time. Otherwise a slow computer adds its own time to every step. */
async function freeze(page: Page) {
  await page.locator(".say").waitFor(); // the jump would end requests that are still under way
  await page.clock.pauseAt((await page.evaluate(() => Date.now())) + 60_000);
}

/** The accessibility checker needs a running clock. */
async function checked(page: Page) {
  await page.clock.resume();
  await accessible(page);
  await freeze(page);
}

/** Each step starts its timer only after the page has drawn it, so the clock may not jump over that. */
async function pass(page: Page, ms: number) {
  for (let gone = 0; gone < ms; gone += 100) {
    await page.clock.runFor(100);
    await page.evaluate(() => new Promise((drawn) => { const { port1, port2 } = new MessageChannel(); port1.onmessage = drawn; port2.postMessage(0); }));
  }
}

/** Buttons on a wide screen, a list on a narrow one. */
async function pick(page: Page, example: string) {
  const list = page.getByRole("combobox", { name: "Example" });
  await button(page, "Play").or(button(page, "Pause")).or(button(page, "Replay")).waitFor();
  if (await list.isVisible()) await list.selectOption(example);
  else await button(page, example).click();
}

async function open(page: Page, example = "New country") {
  await page.goto("/how-it-works");
  await pick(page, example);
}

/** The points and rules that the diagram ends with. */
async function shown(page: Page, steps: number) {
  for (let step = 0; step < steps; step++) await button(page, "Next step").click();
  return {
    score: Number(await page.locator(".count").textContent()),
    rules: await page.locator(".rules li[data-fired] span:first-child").allTextContents(),
  };
}

for (const [example, scenario, steps] of [
  ["New country", /^New country/, 9],
  ["Usual login", /^Usual login/, 7],
  ["New device at home", /^New device at home/, 7],
  ["Copied device", /^Copied device/, 8],
  ["Password guessing", /^Password guessing/, 8],
] as const) {
  test(`${example}: points, rules and decision are those of the real API @server`, async ({ page }) => {
    await open(page, example);
    const diagram = await shown(page, steps);
    const asked = (await box(page, "Ask for a code").getAttribute("data-state")) !== "future";

    await page.goto("/");
    await logIn(page, scenario);
    const id = await openIncident(page);
    const real = await page.evaluate(async (id) => (await fetch(`/analyst/logins/${id}`)).json(), id);
    expect(diagram.score).toBe(real.score);
    expect(asked).toBe(real.decision === "challenge");
    expect(real.earlier_logins).toBe(40);
    expect(real.reasons).toHaveLength(diagram.rules.length);
    for (const rule of diagram.rules) await expect(page.getByRole("cell", { name: rule })).toBeVisible();
  });
}

test("it starts paused on a clear first frame with a large Play button", async ({ page }) => {
  await page.clock.install();
  await page.goto("/how-it-works");
  await freeze(page);
  await says(page, "Someone has the right password, but is it really them?");
  await pass(page, 10_000);
  await says(page, "Someone has the right password, but is it really them?");
  expect(await moving(page)).toEqual([]);
  const play = (await button(page, "Play").boundingBox())!;
  expect(play.height).toBeGreaterThanOrEqual(52);
  expect(play.width).toBeGreaterThanOrEqual(160);
  expect(play.y + play.height).toBeLessThan(page.viewportSize()!.height); // in view without scrolling
  await checked(page);
});

test("New country plays the thief first, within 30 seconds, and then the real user", async ({ page }) => {
  await page.clock.install();
  await page.goto("/how-it-works");
  await freeze(page);
  await expect(button(page, "It's a thief")).toBeHidden();
  await button(page, "Play").click();
  await says(page, "from Brazil");
  await pass(page, 21_500);
  await expect(button(page, "It's a thief")).toHaveAttribute("aria-pressed", "true");
  await says(page, "one who also stole the code would get in");
  await expect(page.locator(".person")).toContainText("No code");
  await pass(page, 7_000);
  await says(page, "marks it “Takeover”");
  await expect(box(page, "Analyst review")).toContainText("Takeover");
  await pass(page, 1_000);
  await says(page, "The thief had the right password and still didn't get in.");
  await expect(box(page, "Let in")).toHaveAttribute("data-state", "future");
  await expect(box(page, "Ask for a code").locator(".number")).toHaveText("7, 8");
  await expect(button(page, "Replay")).toBeVisible();
  await checked(page);

  await button(page, "It's really them").click();
  await says(page, "signed in");
  await pass(page, 9_000);
  await says(page, "The real user needed one extra code.");
  await expect(box(page, "Ask for a code").locator(".number")).toHaveText("7");
  await expect(box(page, "Let in").locator(".number")).toHaveText("8");
  await expect(box(page, "Let in")).toHaveAttribute("data-state", "done");
  await expect(box(page, "Analyst review")).toContainText("Real user");
  await expect(page.locator(".count")).toHaveText("65");
  await checked(page);
});

test("Copied device gets in, and the diagram says that we missed it", async ({ page }) => {
  await page.clock.install();
  await open(page, "Copied device");
  await freeze(page);
  await button(page, "Play").click();
  await pass(page, 30_000);
  await expect(box(page, "Let in")).toContainText("Missed takeover");
  await says(page, "This thief got in. KnownLogin can't see a copied device in the same country.");
  await expect(button(page, "It's a thief")).toHaveCount(0);
  await expect(page.locator(".count")).toHaveText("25");
  await button(page, "Back").click();
  await button(page, "Back").click();
  await says(page, "we missed this one");
  await checked(page);
});

test("five wrong codes lock the account, and the points do not", async ({ page }) => {
  await page.clock.install();
  await open(page, "Five wrong codes");
  await freeze(page);
  await says(page, "A thief has the password and starts to guess the code.");
  await expect(page.locator(".count")).toHaveText("65"); // the login was already asked for a code
  await button(page, "Play").click();
  await pass(page, 6_000);
  await expect(box(page, "Ask for a code")).toContainText("Locked");
  await pass(page, 15_000);
  await says(page, "Five wrong codes lock an account. Points never do.");
  await expect(box(page, "Password check")).toContainText("Correct, but locked");
  await expect(box(page, "Browser")).toContainText("Thief");
  await expect(box(page, "Let in")).toHaveAttribute("data-state", "future");
  await checked(page);
});

test("seven rule cards with their points, and what we miss", async ({ page }) => {
  await open(page);
  await expect(page.locator(".cards .mark")).toHaveText(["40", "25", "20", "15", "15", "10", "5"].map((one) => `${one} points`));
  const missed = page.locator("section", { has: heading(page, "What it misses") });
  await expect(missed).toContainText("caught only 0.4%");
  await expect(missed).toContainText("very first login");
});

test("the points add up rule by rule", async ({ page }) => {
  await page.clock.install();
  await open(page);
  await freeze(page);
  for (let step = 0; step < 5; step++) await button(page, "Next step").click();
  const counts = [await page.locator(".count").textContent()];
  for (let rule = 0; rule < 3; rule++) {
    await pass(page, 900);
    counts.push(await page.locator(".count").textContent());
  }
  expect(counts).toEqual(["0", "40", "55", "65"]);
});

test("pause, back, replay, speed and another example", async ({ page }) => {
  await page.clock.install();
  await open(page);
  await freeze(page);
  await button(page, "Play").click();
  await pass(page, 3_000);
  await says(page, "Step 2 of 9");
  await button(page, "Pause").click();
  await expect.poll(() => moving(page, ".flow *"), { timeout: 400 }).toEqual([]); // the button may still be changing colour
  expect(await page.evaluate(() => document.getAnimations().some((one) => one.playState === "paused"))).toBe(true);
  await pass(page, 20_000);
  await says(page, "Step 2 of 9");
  await button(page, "Next step").click();
  await pass(page, 20_000); // one step only, while paused
  await says(page, "Step 3 of 9");
  await button(page, "Back").click();
  await says(page, "Step 2 of 9");
  await pick(page, "New country"); // from the start
  await button(page, "Play").click();
  await button(page, "Slow").click();
  await pass(page, 4_000);
  await says(page, "Step 1 of 9");
  await pass(page, 2_000);
  await says(page, "Step 2 of 9");
  await pick(page, "Copied device");
  await expect(button(page, "Play")).toBeVisible();
  await pass(page, 5_000);
  await says(page, "A thief copied the user's device. Will we notice?");
});

test("fast clicks never break it, and leaving the page ends it", async ({ page }) => {
  await open(page);
  await page.evaluate(() => {
    const names = ["Play", "Next step", "Back", "Pause", "Replay", "Slow", "Normal", "It's a thief", "It's really them", "Copied device", "New country", "Five wrong codes", "Usual login", "Seven rules"];
    let seed = 7;
    for (let n = 0; n < 400; n++) {
      seed = (seed * 48271) % 2147483647;
      const name = names[seed % names.length]!;
      [...document.querySelectorAll("button")].find((one) => one.textContent!.includes(name) && !one.disabled)?.click();
    }
  });
  await pick(page, "Copied device");
  await pick(page, "New country");
  expect((await shown(page, 9)).score).toBe(65);
  await says(page, "Step 9 of 9");
  await button(page, "Next step").click();
  await button(page, "Replay").click();
  await says(page, "Step 1 of 9");
  await page.getByRole("link", { name: "Try the demo" }).click();
  await heading(page, "Try a login").waitFor();
  await page.getByRole("link", { name: "See how it works" }).click();
  await says(page, "Someone has the right password");
});

test("the logos load from our own server, with the names beside them", async ({ page }) => {
  await open(page);
  for (const [place, tool] of [["Browser", "React"], ["API", "FastAPI"], ["Login history", "Postgres"], ["Redis", "Redis"]] as const) {
    await expect(box(page, place)).toContainText(tool);
    if (tool !== "Postgres")
      expect(await box(page, place).locator("img:visible").evaluate((one: HTMLImageElement) => one.naturalWidth)).toBeGreaterThan(0);
  }
  await expect(page.locator(".owners")).toContainText("Redis® is a registered trademark of Redis Ltd.");
  await expect(page.locator(".legend li")).toHaveText(["Browser", "Server", "Data stores", "Decision", "Person"]);
});

test("only the active step moves", async ({ page }) => {
  await open(page);
  for (let step = 1; step <= 9; step++) {
    await button(page, "Next step").click();
    const running = await page.evaluate(() =>
      document.getAnimations().map((one) => (one.effect as KeyframeEffect).target as Element).filter((one) => one.closest(".flow") && !one.closest(".now")).length,
    );
    expect(running, `step ${step}`).toBe(0);
    await expect(page.locator(".flow [aria-current=step], .person.now")).toHaveCount(1);
  }
});

test("every box says what it does, why it is there and what happens if it fails", async ({ page }) => {
  await open(page);
  await button(page, "Play").click();
  const boxes = page.locator(".box button");
  await expect(boxes).toHaveCount(10);
  for (const one of await boxes.all()) {
    await one.click();
    await expect(one).toHaveAttribute("aria-expanded", "true");
    for (const title of ["What it does", "Why it is there", "If it fails"]) await expect(heading(page, title)).toBeVisible();
  }
  await expect(button(page, "Play")).toBeVisible(); // reading stops the clock
  await accessible(page);
  await button(page, "Close").click();
  await expect(heading(page, "What it does")).toHaveCount(0);
  await expect(boxes.last()).toBeFocused();
});

test("it works with only the keyboard, and there is a text version", async ({ page }) => {
  await page.goto("/how-it-works");
  await button(page, "Play").focus();
  await page.keyboard.press("Enter");
  await expect(button(page, "Pause")).toBeFocused();
  await page.keyboard.press("Space");
  await expect(button(page, "Play")).toBeFocused();
  while (!(await button(page, "Next step").evaluate((one) => one === document.activeElement))) await page.keyboard.press("Tab");
  for (let step = 0; step < 12; step++) await page.keyboard.press("Enter");
  await says(page, "still didn't get in");
  await expect(button(page, "Next step")).toBeFocused();

  await page.getByText("Read it as text").click();
  const text = page.locator(".as-text");
  await expect(text.getByRole("listitem")).toHaveCount(11); // 7 shared steps and two endings of 2
  await expect(text).toContainText("New country 40, new internet provider 15, new IP address 10. Together 65");
  await accessible(page);
});

test("with reduced motion nothing moves and every step is there at once", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.clock.install();
  await open(page);
  await freeze(page);
  for (let step = 1; step <= 9; step++) {
    await button(page, "Next step").click();
    expect(await page.evaluate(() => document.getAnimations().length)).toBe(0);
    if (step === 5) await expect(page.locator(".count")).toHaveText("65");
  }
  await expect(page.locator(".dot")).toBeHidden();
  await button(page, "Next step").click();
  await button(page, "Replay").click();
  await pass(page, 30_000);
  await says(page, "still didn't get in");
  await checked(page);
});

for (const [example, steps] of [["New country", 9], ["Password guessing", 7], ["Five wrong codes", 5], ["How we chose the rules", 5]] as const) test(`boxes, text and lines fit at every width: ${example}`, async ({ page }) => {
  if (example === "How we chose the rules") await page.goto("/how-it-works/rules");
  else await open(page, example);
  for (let step = 0; step < steps; step++) await button(page, "Next step").click();
  for (const width of [320, 360, 390, 600, 768, 900, 1024, 1180, 1280, 1440, 1920]) {
    await page.setViewportSize({ width, height: 900 });
    await page.waitForTimeout(100);
    const wrong = await page.evaluate(() => {
      const found: string[] = [];
      const flow = document.querySelector(".flow")!.getBoundingClientRect();
      const all = [...document.querySelectorAll<HTMLElement>(".flow [data-place]")].map((one) => [one.dataset.place!, one.getBoundingClientRect(), one] as const);
      for (const [name, rect, one] of all) {
        if (rect.left < flow.left - 1 || rect.right > flow.right + 1 || one.scrollWidth > one.clientWidth + 1) found.push(`${name} does not fit`);
        for (const part of one.querySelectorAll(".tool, .number, .label, .fact, small, li, b"))
          if (part.getBoundingClientRect().right > rect.right - 8 || part.scrollWidth > part.clientWidth + 1 && getComputedStyle(part).display !== "inline") found.push(`${name}: ${part.textContent} does not fit`);
        for (const [other, its] of all)
          if (name < other && rect.left < its.right && its.left < rect.right && rect.top < its.bottom && its.top < rect.bottom) found.push(`${name} covers ${other}`);
      }
      for (const line of document.querySelectorAll<SVGPathElement>(".line")) {
        // Its two ends touch the boxes it is named after, and nothing in between runs over another box.
        const [from, to] = line.dataset.leg!.split(" ").map((name) => all.find(([one]) => one === name)![1]);
        const length = line.getTotalLength();
        const at = (part: number) => {
          const point = line.getPointAtLength(part * length);
          return { x: point.x + flow.left, y: point.y + flow.top };
        };
        const inside = (r: DOMRect, p: { x: number; y: number }, by: number) => p.x > r.left - by && p.x < r.right + by && p.y > r.top - by && p.y < r.bottom + by;
        if (!inside(from!, at(0), 2) || !inside(to!, at(1), 2)) found.push(`${line.dataset.leg} is loose`);
        for (let part = 0.02; part < 1; part += 0.02) for (const [name, rect] of all) if (inside(rect, at(part), -2)) found.push(`${line.dataset.leg} runs over ${name}`);
      }
      return [...new Set(found)];
    });
    expect(wrong, `${width} px`).toEqual([]);
    expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth), `${width} px`).toBeLessThanOrEqual(0);
  }
});

test("on a small screen the active box and its sentence stay in view while it plays", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 660 }); // a phone with the browser's own bars
  await open(page);
  for (let step = 1; step <= 9; step++) {
    await button(page, "Next step").click();
    await page.waitForTimeout(700); // the page scrolls there
    await expect(page.locator(".say")).toBeInViewport({ ratio: 1 });
    await expect(page.locator(".flow .now[data-place]")).toBeInViewport({ ratio: 1 });
  }
});

test("a real login can follow: the code step still lets the real user in", async ({ page }) => {
  await page.goto("/how-it-works");
  await page.getByRole("link", { name: "Try the demo" }).click();
  await logIn(page, /^New country/);
  await enterCode(page);
  await expect(heading(page, "Let in after the code")).toBeFocused();
});

test("the tabs have their own addresses, and going back works", async ({ page }) => {
  await page.goto("/how-it-works");
  const tab = (name: string) => page.getByRole("navigation", { name: "How it works" }).getByRole("link", { name });
  await expect(tab("Follow a login")).toHaveAttribute("aria-current", "page");
  await button(page, "Play").click();
  await tab("The system").focus();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/how-it-works\/system$/);
  await expect(page).toHaveTitle("The system - How it works - KnownLogin");
  await expect(heading(page, "What runs where")).toBeVisible();
  await expect(tab("The system")).toBeFocused();
  await tab("How we chose the rules").click();
  await expect(heading(page, "What the test showed")).toBeVisible();
  await page.reload();
  await expect(heading(page, "What the test showed")).toBeVisible();
  await page.goBack();
  await page.goBack();
  await says(page, "Someone has the right password"); // it does not play on by itself
  await expect(page.getByRole("navigation", { name: "Pages" }).getByRole("link", { name: "How it works" })).toHaveAttribute("aria-current", "page");
});

test("the system: parts, connections and trust boundaries", async ({ page }) => {
  await page.goto("/how-it-works/system");
  await expect(page.locator(".system .box h3")).toHaveText(["Browser", "API", "Redis", "Postgres", "Migrations"]);
  await expect(page.locator(".connections tbody th")).toHaveText(["1. Browser to API", "2. API to Redis", "3. API to Postgres", "4. Migrations to Postgres"]);
  await expect(page.locator(".owners")).toContainText("No endorsement is implied.");
  for (const width of [320, 390, 768, 1024, 1180, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    await page.waitForTimeout(100);
    const wrong = await page.evaluate(() => {
      const flow = document.querySelector(".flow")!.getBoundingClientRect();
      const inside = document.querySelector(".boundary")!.getBoundingClientRect();
      const boxes = [...document.querySelectorAll<HTMLElement>(".flow [data-place]")].map((one) => [one.dataset.place!, one.getBoundingClientRect()] as const);
      const found = boxes.filter(([name, r]) => (name === "browser") === (r.left > inside.left && r.right < inside.right && r.top > inside.top && r.bottom < inside.bottom)).map(([name]) => name);
      for (const line of document.querySelectorAll<SVGPathElement>(".line")) {
        const ends = [line.getPointAtLength(0), line.getPointAtLength(line.getTotalLength())];
        line.dataset.leg!.split(" ").forEach((name, at) => {
          const [, r] = boxes.find(([one]) => one === name)!;
          const [x, y] = [ends[at]!.x + flow.left, ends[at]!.y + flow.top];
          if (x < r.left - 2 || x > r.right + 2 || y < r.top - 2 || y > r.bottom + 2) found.push(line.dataset.leg!);
        });
      }
      return found;
    });
    expect(wrong, `${width} px`).toEqual([]);
    await accessible(page);
  }
});

test("how we chose the rules: simulated and labelled results apart, and never 9 of 11 alone", async ({ page }) => {
  await page.goto("/how-it-works/rules");
  await expect(page.locator(".study h2")).toHaveText(["Data", "Time split", "Features", "Simulated attacks", "Four methods", "Locked test", "Rules go live"]);
  await expect(page.getByText("This ran offline, not in the live app.")).toBeVisible();
  const [simulated, labelled] = [page.locator("figure").first(), page.locator("figure").last()];
  await expect(simulated.locator(".measured")).toContainText(["32.8%", "58.1%"]);
  await expect(simulated).not.toContainText("of 16");
  await expect(labelled.locator(".measured > b")).toHaveText(["9 of 16 (9 of 11 with login history)", "4 of 16 (4 of 11 with login history)"]);
  await expect(labelled.locator("[data-caught]")).toHaveCount(13);
  await expect(labelled).toContainText("filled if it was caught"); // true in the light and in the dark theme
  await accessible(page);
  await page.setViewportSize({ width: 320, height: 700 });
  await accessible(page);
  await page.getByRole("link", { name: "See all model results" }).click();
  await expect(heading(page, "XGBoost won on simulated attacks, but the rules caught 9 of 16 labelled takeovers against 4")).toBeVisible();
});

/** The other two tabs play like "Follow a login". */
const PLAYERS = [
  {
    address: "/how-it-works/system",
    start: "Five parts and four connections.",
    arrows: ["browser api", "api redis", "api db", "migrate db"],
    boxes: ["api", "redis", "db", "db"],
    says: ["talks to nothing else", "sessions and counts of tries", "only through fixed functions with limits", "and then stop"],
    result: "Only the API can be reached from outside Docker.",
    ms: 4000,
  },
  {
    address: "/how-it-works/rules",
    start: "Why rules, and not machine learning?",
    arrows: [undefined, "step1 step2", "step2 step3", "step3 step4", "step4 step5", "step5 step6", "step6 step7"],
    boxes: ["step1", "step2", "step3", "step4", "step5", "step6", "step7"],
    says: ["research dataset", "by time", "12 facts", "thieves of our own", "Four methods", "freeze everything", "seven rules go live"],
    result: "The rules caught 9 of 16 labelled takeovers against 4, so they stayed.",
    ms: 3500,
  },
];

for (const { address, start, arrows, boxes, says: sentences, result, ms } of PLAYERS) {
  const active = (page: Page) => page.locator(".flow [aria-current=step]");
  const arrow = (page: Page) => page.locator(".lines .now .line");

  test(`${address}: Play goes through every step in order and ends on the result`, async ({ page }) => {
    await page.clock.install();
    await page.goto(address);
    await freeze(page);
    await says(page, start);
    await pass(page, 2_000);
    expect(await moving(page)).toEqual([]); // it waits for Play
    await checked(page);
    await button(page, "Play").click();
    for (const [at, sentence] of sentences.entries()) {
      await says(page, `Step ${at + 1} of ${sentences.length}`);
      await says(page, sentence);
      await expect(active(page)).toHaveAttribute("data-place", boxes[at]!);
      await expect(arrow(page)).toHaveCount(arrows[at] ? 1 : 0);
      if (arrows[at]) {
        await expect(arrow(page)).toHaveAttribute("data-leg", arrows[at]);
        await expect(page.locator(".dot")).toHaveCount(1);
        expect(await page.evaluate(() => document.getAnimations().map((one) => (one as CSSAnimation).animationName))).toEqual(expect.arrayContaining(["flow", "travel"]));
      }
      await pass(page, ms);
    }
    await says(page, result);
    await pass(page, 100); // the player stops itself right after the last step
    await expect(button(page, "Replay")).toBeVisible();
    await expect(active(page)).toHaveCount(0);
    await checked(page);
    if (address.endsWith("rules")) await expect(heading(page, "What the test showed")).toBeInViewport();
    await button(page, "Replay").click();
    await says(page, "Step 1 of");
  });

  test(`${address}: pause, steps, speed and the keyboard`, async ({ page }) => {
    await page.clock.install();
    await page.goto(address);
    await freeze(page);
    await button(page, "Play").focus();
    await page.keyboard.press("Enter");
    await pass(page, ms + 300);
    await says(page, "Step 2 of");
    await page.keyboard.press("Space");
    await expect(button(page, "Play")).toBeFocused();
    await expect.poll(() => moving(page, ".flow *"), { timeout: 400 }).toEqual([]);
    expect(await page.evaluate(() => document.getAnimations().some((one) => one.playState === "paused"))).toBe(true);
    await pass(page, 2 * ms);
    await says(page, "Step 2 of");
    await button(page, "Next step").click();
    await pass(page, 2 * ms); // one step only
    await says(page, "Step 3 of");
    await checked(page);
    await button(page, "Back").click();
    await says(page, "Step 2 of");
    await button(page, "Slow").click();
    await button(page, "Play").click();
    await pass(page, ms + 300);
    await says(page, "Step 2 of");
    await pass(page, ms);
    await says(page, "Step 3 of");
  });

  test(`${address}: only the active step moves, and nothing with reduced motion`, async ({ page }) => {
    await page.goto(address);
    for (let step = 1; step <= sentences.length; step++) {
      await button(page, "Next step").click();
      const outside = await page.evaluate(() =>
        document.getAnimations().map((one) => (one.effect as KeyframeEffect).target as Element).filter((one) => one.closest(".flow") && !one.closest(".now")).length,
      );
      expect(outside, `step ${step}`).toBe(0);
    }
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.reload();
    for (let step = 1; step <= sentences.length; step++) {
      await button(page, "Next step").click();
      await says(page, sentences[step - 1]!);
      expect(await page.evaluate(() => document.getAnimations().length)).toBe(0);
    }
    await expect(page.locator(".dot")).toBeHidden();
    await button(page, "Next step").click();
    await says(page, result);
    await accessible(page);
  });

  test(`${address}: the active box and its sentence stay in view on a small screen`, async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 660 });
    await page.goto(address);
    for (let step = 1; step <= sentences.length; step++) {
      await button(page, "Next step").click();
      await page.waitForTimeout(700); // the page scrolls there
      await expect(page.locator(".say")).toBeInViewport({ ratio: 1 });
      await expect(active(page)).toBeInViewport({ ratio: 1 });
    }
  });
}
