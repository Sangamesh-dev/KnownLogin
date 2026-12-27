import type { Page } from "@playwright/test";
import { accessible, expect, heading, logIn, openIncident, test } from "./kit";

// Typed from reports/week3.md, so a wrong field or a wrong rounding on the page shows up here.
const REAL = [
  ["Rules (live)", "9 of 16 33% to 77%"],
  ["XGBoost", "4 of 16 10% to 49%"],
  ["Freeman-style score", "4 of 16 10% to 49%"],
  ["Isolation Forest", "10 of 16 39% to 82%"],
];
const RATES = [["Rules (live)", "4.21%", "5.18%"], ["XGBoost", "4.98%", "6.14%"], ["Freeman-style score", "3.86%", "4.76%"], ["Isolation Forest", "9.63%", "11.88%"]];
const CHANCE = ["5.2%", "6.1%", "4.8%", "11.9%"]; // rules, XGBoost, Freeman, Isolation Forest
const SIMULATED: Record<string, string[]> = {
  "Average of types A, B and C": ["32.8% 32.4% to 33.3%", "58.1% 57.7% to 58.5%", "39.4% 38.9% to 39.8%", "41.8% 41.2% to 42.4%"],
  "Type A.": ["65.5% 64.6% to 66.5%", "90.0% 89.4% to 90.6%", "72.2% 71.3% to 73.1%", "72.2% 71.3% to 73.1%"],
  "Type B.": ["32.6% 31.7% to 33.5%", "83.5% 82.8% to 84.2%", "45.9% 44.9% to 46.9%", "46.2% 45.2% to 47.2%"],
  "Type C.": ["0.4% 0.3% to 0.6%", "0.8% 0.7% to 1.0%", "0.0% 0.0% to 0.0%", "7.1% 6.6% to 7.7%"],
  "Type D.": ["0.0% 0.0% to 0.0%", "0.0% 0.0% to 0.0%", "0.0% 0.0% to 0.1%", "3.3% 3.0% to 3.7%"],
};

test("the model results lead with the real takeovers and match the week 3 report", async ({ page }) => {
  await page.goto("/results");
  const first = page.getByRole("heading", { level: 2 }).first();
  await expect(first).toHaveText("XGBoost won on simulated attacks, but the rules caught 9 of 16 labelled takeovers against 4");
  await expect(first.locator("+ p")).toHaveText(
    "Labelled means marked as a takeover in the research data, which is synthesized from real logins. KnownLogin has not been tested on a live service.",
  );
  await expect(page.getByText("The data is synthesized.")).toBeVisible(); // the longer explanation stays at the bottom
  const table = (name: string | RegExp) => page.getByRole("table", { name });
  const text = (cells: string[]) => cells.map((cell) => cell.replace(/\s+/g, " ").trim());

  for (const [method, value] of REAL)
    await expect(table(/Labelled takeovers caught, of 16/).getByRole("row", { name: method })).toContainText(value!);
  for (const [method, ...rates] of RATES)
    expect(text(await page.locator(".rates").getByRole("row", { name: method }).getByRole("cell").allTextContents())).toEqual(rates);
  for (const [name, values] of Object.entries(SIMULATED))
    expect(text(await table(new RegExp(name.replace(".", "\\."))).locator("tbody tr td:last-child").allTextContents()), name).toEqual(
      values.map((value, method) => `${value}, by chance ${CHANCE[method]}`),
    );
  await expect(page.getByText("XGBoost caught 56.1% of simulated attacks and 4 of 16 labelled takeovers.")).toBeVisible();
  await expect(page.getByText(/the rules caught 47 of 81 and XGBoost 31,/)).toBeVisible();
  await expect(page.getByText("5 of the 16 were the very first login of an account, and no method can compare those with anything. Of the 11 with login history, the rules caught 9 and XGBoost 4.")).toBeVisible();
  await expect(page.getByText(/from 9,997 users/)).toBeVisible();

  // Simulated numbers are only in their own section.
  await expect(page.locator(".simulated .shares")).toHaveCount(5);
  await expect(page.locator(".panel:not(.simulated) .shares")).toHaveCount(1);
  await accessible(page);
  await page.setViewportSize({ width: 320, height: 256 });
  await accessible(page);
});

test("the model results when the server is broken @server", async ({ page }) => {
  await page.route("**/analyst/results/week3", (route) => route.fulfill({ status: 500, json: {} }));
  await page.goto("/results");
  await expect(page.getByRole("alert")).toContainText("Something went wrong on the server.");
  await accessible(page);
  await page.unroute("**/analyst/results/week3");
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(heading(page, /^XGBoost won/)).toBeVisible();
});

// Typed from the output of python -m knownlogin.cutoffs.
const PREVIEW: Record<number, string[]> = {
  5: ["41.66%", "52.50%", "100.0%"],
  40: ["6.89%", "8.68%", "47.4%"],
  45: ["4.88%", "6.15%", "33.6%"],
  70: ["0.27%", "0.35%", "13.9%"],
};

async function shows(page: Page, cutoff: number) {
  const area = page.locator(".what-if");
  await expect(area.getByRole("slider")).toHaveAttribute("aria-valuetext", `${cutoff} points`);
  await expect(area.getByRole("columnheader").first()).toHaveText(`At ${cutoff}`);
  for (const [row, value] of PREVIEW[cutoff]!.entries()) {
    const cells = area.locator("tbody tr").nth(row).getByRole("cell");
    await expect(cells.nth(0)).toHaveText(new RegExp(`^${value.replace(".", "\\.")}`));
    await expect(cells.nth(1)).toHaveText(new RegExp(`^${PREVIEW[45]![row]!.replace(".", "\\.")}`));
  }
  await expect(area.getByText("Measured on synthesized research data, validation period.")).toBeVisible();
  await expect(area.getByText("Preview only. The live cutoff stays at 45.")).toBeVisible();
}

test("another cutoff can be tried on a login, and it changes nothing @server", async ({ page }) => {
  await page.goto("/");
  await logIn(page, /^New country/);
  await openIncident(page);
  const slider = page.getByRole("slider", { name: "Ask for a code at 45 points" });
  const answer = page.locator(".what-if").getByRole("status");
  await shows(page, 45);
  const sent: string[] = [];
  page.on("request", (request) => {
    // The list, and the panel while it waits for a code, look for news every 5 seconds.
    if (request.method() !== "GET" || !/\/analyst\/logins(\?|\/\d+$)/.test(request.url())) sent.push(`${request.method()} ${request.url()}`);
  });
  await expect(answer).toHaveText("At 45, this login with 65 points would be: Code needed");
  await slider.focus();
  for (let i = 0; i < 4; i++) await page.keyboard.press("ArrowRight");
  await expect(answer).toHaveText("At 65, this login with 65 points would be: Code needed");
  await page.keyboard.press("ArrowRight");
  await shows(page, 70);
  await expect(answer).toHaveText("At 70, this login with 65 points would be: Allowed");
  await accessible(page);
  await page.keyboard.press("End");
  await expect(answer).toContainText("At 125");
  await page.keyboard.press("Home");
  await shows(page, 5);
  expect(sent).toEqual([]);

  await page.reload();
  await shows(page, 45);
  await expect(page.locator(".investigation").getByText("Code needed").first()).toBeVisible();
  await expect(page.getByText("65 points. We ask for a code at 45.")).toBeVisible();
});

test("another cutoff can be tried on the results page by touch or mouse", async ({ page }) => {
  await page.goto("/results");
  await shows(page, 45);
  const slider = page.getByRole("slider");
  const { width, height } = (await slider.boundingBox())!;
  expect(height).toBeGreaterThanOrEqual(24);
  await slider.click({ position: { x: 2, y: height / 2 } });
  await shows(page, 5);
  await slider.click({ position: { x: width - 2, y: height / 2 } });
  await expect(page.getByText("At 125, we would ask for a code at under 0.01% of all logins.")).toBeVisible();
});
