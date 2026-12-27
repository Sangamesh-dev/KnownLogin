import type { Locator, Page } from "@playwright/test";
import { accessible, expect, heading, logIn, openIncident, savedAs, test } from "./kit";

const button = (page: Page) => page.getByRole("button", { name: /^Switch to (dark|light) mode$/ });
const theme = (page: Page) => page.evaluate(() => document.documentElement.dataset.theme);
const background = (page: Page) => page.evaluate(() => getComputedStyle(document.body).backgroundColor);
const DARK = "rgb(16, 16, 20)";
const LIGHT = "rgb(247, 247, 245)";

test("a first visit follows the device, and a click is remembered", async ({ page }) => {
  await page.emulateMedia({ colorScheme: "dark" });
  await page.goto("/results");
  expect(await background(page)).toBe(DARK);
  expect(await page.evaluate(() => localStorage.length)).toBe(0);
  await page.emulateMedia({ colorScheme: "light" });
  await page.reload();
  expect(await background(page)).toBe(LIGHT);

  await page.getByRole("button", { name: "Switch to dark mode" }).click();
  await expect(page.getByRole("button", { name: "Switch to light mode" })).toBeFocused();
  expect(await background(page)).toBe(DARK);
  await page.reload();
  expect(await background(page)).toBe(DARK);
  await expect(page.getByRole("button", { name: "Switch to light mode" })).toBeVisible();
  expect(await page.evaluate(() => ({ ...localStorage }))).toEqual({ [savedAs(page)]: "dark" });
});

test("the saved theme is there before the app has loaded", async ({ page }) => {
  await page.goto("/results");
  await button(page).click();
  let release = () => {};
  const held = new Promise<void>((resolve) => (release = resolve));
  await page.route("**/assets/index-*.js", async (route) => {
    await held;
    await route.continue();
  });
  await page.reload({ waitUntil: "commit" });
  await page.locator("#root").waitFor({ state: "attached" });
  await expect.poll(() => background(page)).toBe(DARK); // the style sheet may come after the page
  await expect(page.locator("#root")).toBeEmpty();
  release();
  await expect(button(page)).toBeVisible();
});

test("a saved value we do not know is ignored", async ({ page }) => {
  await page.goto("/results");
  await page.evaluate((name) => localStorage.setItem(name, "<script>"), savedAs(page));
  await page.reload();
  expect(await background(page)).toBe(LIGHT);
  await button(page).click();
});

test("the logo and the tab icon follow the theme", async ({ page }) => {
  await page.goto("/results");
  const logo = page.getByRole("img", { name: "KnownLogin", exact: true });
  for (const name of ["light", "dark"]) {
    await expect(logo).toHaveCount(1); // the other one is hidden from screen readers too
    await expect(logo).toHaveAttribute("src", new RegExp(`/assets/knownlogin-logo-${name}-[\\w-]+\\.svg$`));
    await expect.poll(() => logo.evaluate((image: HTMLImageElement) => image.naturalWidth)).toBeGreaterThan(0);
    expect((await logo.boundingBox())!.height).toBe(28);
    await button(page).click();
    await expect.poll(() => theme(page)).toBe(name === "light" ? "dark" : "light");
  }
  const links = await page
    .locator("link[rel=icon], link[rel=apple-touch-icon]")
    .evaluateAll((links) => (links as HTMLLinkElement[]).map((link) => link.href));
  const icons = await Promise.all(
    links.map(async (link) => {
      const file = await page.request.get(link);
      return [file.status(), file.headers()["content-type"]];
    }),
  );
  expect(icons).toEqual([
    [200, "image/png"],
    [200, "image/svg+xml"],
    [200, "image/png"],
  ]);
});

test("the button works by keyboard and is large enough to tap", async ({ page, isMobile }) => {
  await page.goto("/results");
  await button(page).focus();
  await page.keyboard.press("Enter");
  await expect.poll(() => theme(page)).toBe("dark");
  await page.keyboard.press("Space");
  await expect.poll(() => theme(page)).toBe("light");
  await expect(button(page)).toBeFocused();
  const box = (await button(page).boundingBox())!;
  const name = (await page.locator(".brand").boundingBox())!;
  expect(Math.abs(box.y + box.height / 2 - name.y - name.height / 2)).toBeLessThan(2); // beside the name
  if (!isMobile) return;
  expect(Math.min(box.width, box.height)).toBeGreaterThanOrEqual(44);
  for (const width of [390, 320]) {
    await page.setViewportSize({ width, height: 844 });
    const { x, y } = (await button(page).boundingBox())!;
    expect(x + 44).toBeGreaterThan(width - 16); // at the right
    expect(y).toBeLessThan(20); // of the first line
  }
});

/** The running animations of the change, as [part, name, milliseconds]. */
const reveal = (page: Page) =>
  page.evaluate(() =>
    document.getAnimations().flatMap((one) => {
      const { pseudoElement } = one.effect as KeyframeEffect;
      const time = one.effect!.getTiming().duration;
      return pseudoElement?.startsWith("::view-transition") ? [[pseudoElement, (one as CSSAnimation).animationName, time]] : [];
    }),
  );

test("the new theme spreads from the button in 400 ms", async ({ page }) => {
  await page.goto("/results");
  await heading(page, "Model results").waitFor();
  await button(page).click();
  await expect.poll(() => reveal(page), { intervals: [20] }).toContainEqual(["::view-transition-new(root)", "spread", 400]);
  const [x, y] = await page.evaluate(() =>
    ["--from-x", "--from-y"].map((name) => parseFloat(document.documentElement.style.getPropertyValue(name))),
  );
  const box = (await button(page).boundingBox())!;
  expect([x, y]).toEqual([box.x + box.width / 2, box.y + box.height / 2]);
  await expect.poll(() => reveal(page)).toEqual([]);
});

test("fast clicks with the panel open keep the note, the scroll position and the focus", async ({ page, isMobile }) => {
  await page.goto("/");
  await logIn(page, /^New country/);
  await openIncident(page);
  await page.getByLabel("Note").fill("half a no");
  if (isMobile) await page.setViewportSize({ width: 1000, height: 700 }); // the panel covers a phone, and the button
  const scrolled = page.locator(isMobile ? "html" : ".investigation");
  await scrolled.evaluate((element) => element.scrollTo(0, 150));
  const { x, y } = (await button(page).boundingBox())!;
  for (let clicks = 1; clicks <= 7; clicks++) await page.mouse.click(x + 18, y + 18); // locator.click() scrolls first
  await expect.poll(() => background(page)).toBe(DARK);
  await page.evaluate(() => {
    const one = document.querySelector<HTMLButtonElement>(".theme")!;
    for (let clicks = 1; clicks <= 4; clicks++) one.click(); // faster than the page can draw
  });
  await page.waitForTimeout(600);
  expect([await theme(page), await page.evaluate((name) => localStorage.getItem(name), savedAs(page))]).toEqual(["dark", "dark"]);
  await expect(button(page)).toHaveAccessibleName("Switch to light mode");
  await expect(button(page)).toBeFocused();
  await expect(page.getByLabel("Note")).toHaveValue("half a no");
  expect(await scrolled.evaluate((element) => element.scrollTop)).toBe(150);
  expect(page.url()).toMatch(/\/logins\/\d+$/);
});

/** Presses the theme button and holds its animation, so that the next click surely comes during it. */
async function spreading(page: Page) {
  await button(page).click();
  const hold = () =>
    document.getAnimations().filter((one) => {
      const spreads = one.playState === "running" && (one.effect as KeyframeEffect).pseudoElement === "::view-transition-new(root)";
      if (spreads) one.pause();
      return spreads;
    }).length;
  await expect.poll(() => page.evaluate(hold), { intervals: [20] }).toBe(1);
}

test("a click works while the new theme spreads", async ({ page, isMobile }) => {
  await page.goto("/how-it-works");
  const middle = async (one: Locator) => {
    const { x, y, width, height } = (await one.boundingBox())!;
    return [x + width / 2, y + height / 2] as const;
  };
  const play = await middle(page.getByRole("button", { name: "Play" }));
  await spreading(page);
  await (isMobile ? page.touchscreen.tap(...play) : page.mouse.click(...play));
  await expect(page.getByRole("button", { name: "Pause" })).toBeFocused();
  expect(await theme(page)).toBe("dark");

  await page.goto("/how-it-works"); // Play may have scrolled the page
  const system = await middle(page.getByRole("link", { name: "The system" }));
  await spreading(page);
  await page.mouse.click(...system);
  await expect(page).toHaveURL(/system$/);
  expect(await theme(page)).toBe("light");

  await page.goto("/logins");
  const filter = await middle(page.getByRole("combobox").first());
  await spreading(page);
  await page.mouse.click(...filter);
  await expect(page.getByRole("combobox").first()).toBeFocused();
  await page.keyboard.press("Escape");

  // A press that ends somewhere else is not a click there.
  await page.goto("/how-it-works");
  await spreading(page);
  await page.mouse.move(...(await middle(button(page))));
  await page.mouse.down();
  await page.mouse.move(...play);
  await page.mouse.up();
  await expect(page.getByRole("button", { name: "Play" })).toBeVisible();
  if (isMobile) return;
  const link = await middle(page.getByRole("link", { name: "The system" }));
  await spreading(page);
  await page.mouse.move(...link);
  await page.mouse.down({ button: "right" });
  await page.mouse.up({ button: "right" });
  await expect(page).toHaveURL(/how-it-works$/);
});

for (const [name, prepare] of [
  ["reduced motion", (page: Page) => page.emulateMedia({ reducedMotion: "reduce" })],
  [
    "a browser without view transitions",
    (page: Page) => page.addInitScript(() => delete (Document.prototype as Partial<Document>).startViewTransition),
  ],
] as const)
  test(`${name}: the theme switches at once`, async ({ page }) => {
    await prepare(page);
    await page.goto("/results");
    await heading(page, "Model results").waitFor();
    const after = await button(page).evaluate((one: HTMLButtonElement) => {
      one.click();
      const running = document.getAnimations().map((one) => (one.effect as KeyframeEffect).target!);
      return {
        theme: document.documentElement.dataset.theme,
        page: getComputedStyle(document.body).backgroundColor,
        icon: running.filter((target) => target.closest(".theme")).length,
        rest: running.filter((target) => !target.closest(".theme")).length,
      };
    });
    expect(after).toMatchObject({ theme: "dark", page: DARK, rest: 0 });
    if (name === "reduced motion") expect(after.icon).toBe(0);
  });

test("with blocked storage the app works and the button too", async ({ page }) => {
  await page.addInitScript(() => {
    const real = Object.getOwnPropertyDescriptor(window, "localStorage")!;
    Object.defineProperty(window, "localStorage", {
      configurable: true,
      get: () => {
        throw new DOMException("blocked", "SecurityError");
      },
    });
    Object.assign(window, { unblock: () => Object.defineProperty(window, "localStorage", real) });
  });
  await page.goto("/");
  await button(page).click();
  await expect.poll(() => background(page)).toBe(DARK);
  await logIn(page, /^Usual/);
  await heading(page, /./).first().waitFor();
  await page.evaluate(() => (window as unknown as { unblock: () => void }).unblock());
  expect(await page.evaluate(() => localStorage.length)).toBe(0);
});

test("borders, fills and focus rings stand out in both themes", async ({ page }) => {
  await page.goto("/results");
  for (const name of ["light", "dark"]) {
    const ratios = await page.evaluate((name) => {
      document.documentElement.dataset.theme = name;
      const light = (variable: string) => {
        const short = getComputedStyle(document.documentElement).getPropertyValue(variable).trim();
        const hex = short.length === 4 ? short.replace(/\w/g, "$&$&") : short;
        const [r, g, b] = [1, 3, 5]
          .map((at) => parseInt(hex.slice(at, at + 2), 16) / 255)
          .map((part) => (part <= 0.04045 ? part / 12.92 : ((part + 0.055) / 1.055) ** 2.4)) as [number, number, number];
        return 0.2126 * r + 0.7152 * g + 0.0722 * b;
      };
      const groups = ["--browser", "--server", "--data", "--decision", "--person"];
      return ["--edge", "--violet", "--violet-fill", "--quiet", "--ink", "--main", "--bad", ...groups].flatMap((front) =>
        ["--page", "--panel", "--violet-soft"].map((back) => {
          const [low, high] = [light(front), light(back)].sort((a, b) => a - b) as [number, number];
          return [front, back, (high + 0.05) / (low + 0.05)] as const;
        }),
      );
    }, name);
    const words = ["--ink", "--quiet", "--violet"];
    expect(ratios.filter(([front, , ratio]) => !(ratio >= (words.includes(front) ? 4.5 : 3)))).toEqual([]);
  }
});

test("the dark colours are the chosen ones, and fields have a clear border", async ({ page }) => {
  await page.goto("/logins");
  await page.locator(".logins").waitFor();
  await page.evaluate(() => (document.documentElement.dataset.theme = "dark"));
  const colours = await page.evaluate(() => {
    const style = getComputedStyle(document.documentElement);
    return ["--page", "--panel", "--line", "--ink", "--violet"].map((name) => style.getPropertyValue(name));
  });
  expect(colours).toEqual(["#101014", "#18181e", "#2b2b35", "#f4f4f5", "#a78bfa"]);
  await page.getByText("More filters").click();
  for (const field of await page.locator("select, input:not([type=checkbox])").all()) await expect(field).toHaveCSS("border-top-color", "rgb(127, 127, 144)");
});

for (const path of ["/", "/how-it-works", "/how-it-works/system", "/how-it-works/rules", "/logins", "incident", "/results", "/nothing"])
  test(`almost nothing jumps while the page loads: ${path}`, async ({ page, browserName }) => {
    let address = path;
    await page.goto("/logins"); // also for the checks that run after every test
    test.skip(browserName !== "chromium", "only Chrome measures this");
    if (path === "incident") {
      address = (await page.locator(".logins a").first().getAttribute("href"))!;
    }
    await page.addInitScript(() => {
      const kept = window as unknown as { jumps: number };
      kept.jumps = 0;
      new PerformanceObserver((list) => {
        for (const one of list.getEntries()) kept.jumps += (one as unknown as { value: number }).value;
      }).observe({ type: "layout-shift", buffered: true });
    });
    await page.goto(address);
    await page.locator("main p").filter({ visible: true }).first().waitFor();
    await page.waitForLoadState("networkidle");
    expect(await page.evaluate(() => (window as unknown as { jumps: number }).jumps)).toBeLessThan(0.05);
  });

for (const [path, words] of [
  ["/", "Log in"],
  ["/how-it-works", "What it misses"],
  ["/how-it-works/system", "Where trust ends"],
  ["/how-it-works/rules", "What this does not prove"],
  ["/logins", "Sample data"],
  ["/results", "Isolation Forest"],
  ["/nothing", "Try a login"],
] as const)
  test(`${path} passes the contrast check in both themes`, async ({ page }) => {
    await page.goto(path);
    await page.locator("main").getByText(words).first().waitFor();
    await accessible(page);
  });
