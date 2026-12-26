import { accessible, expect, heading, test } from "./kit";

// Typed from reports/week3.md, so a wrong field or a wrong rounding on the page shows up here.
const REAL = [
  ["Rules (live)", "9 of 11 52% to 95%"],
  ["XGBoost", "4 of 11 15% to 65%"],
  ["Freeman-style score", "4 of 11 15% to 65%"],
  ["Isolation Forest", "10 of 11 62% to 98%"],
];
const RATES = [["Rules (live)", "4.21%", "5.18%"], ["XGBoost", "4.98%", "6.14%"], ["Freeman-style score", "3.86%", "4.76%"], ["Isolation Forest", "9.63%", "11.88%"]];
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
  await expect(first).toHaveText("XGBoost won on simulated attacks, but the rules caught 9 of 11 real takeovers against 4");
  const table = (name: string | RegExp) => page.getByRole("table", { name });
  const text = (cells: string[]) => cells.map((cell) => cell.replace(/\s+/g, " ").trim());

  for (const [method, value] of REAL)
    await expect(table(/Real takeovers caught, of 11/).getByRole("row", { name: method })).toContainText(value!);
  for (const [method, ...rates] of RATES)
    expect(text(await page.locator(".rates").getByRole("row", { name: method }).getByRole("cell").allTextContents())).toEqual(rates);
  for (const [name, values] of Object.entries(SIMULATED))
    expect(text(await table(new RegExp(name.replace(".", "\\."))).locator("tbody tr td:last-child").allTextContents()), name).toEqual(values);
  await expect(page.getByText("XGBoost caught 56.1% of simulated attacks and 4 of 11 real takeovers.")).toBeVisible();
  await expect(page.getByText(/the rules caught 47 of 60 and XGBoost 31,/)).toBeVisible();
  await expect(page.getByText(/^First logins are a blind spot. 5 more takeovers/)).toBeVisible();
  await expect(page.getByText(/from 9,997 users/)).toBeVisible();

  // Simulated numbers are only in their own section.
  await expect(page.locator(".simulated .shares")).toHaveCount(5);
  await expect(page.locator(".panel:not(.simulated) .shares")).toHaveCount(1);
  await accessible(page);
  await page.setViewportSize({ width: 320, height: 256 });
  await accessible(page);
});

test("the model results when the server is broken", async ({ page }) => {
  await page.route("**/analyst/results/week3", (route) => route.fulfill({ status: 500, json: {} }));
  await page.goto("/results");
  await expect(page.getByRole("alert")).toContainText("Something went wrong on the server.");
  await accessible(page);
  await page.unroute("**/analyst/results/week3");
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(heading(page, /^XGBoost won/)).toBeVisible();
});
