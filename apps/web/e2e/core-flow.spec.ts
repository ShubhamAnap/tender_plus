import { expect, test, type Page } from "@playwright/test";

const API = "http://localhost:8000";
const EMAIL = "admin@enertech.demo";
const PASSWORD = "Demo@12345";
const ALERT_NAME = `E2E lithium ${Date.now()}`;

async function login(page: Page) {
  await page.goto("/login");
  await page.fill("#email", EMAIL);
  await page.fill("#password", PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/\/dashboard/);
}

test.afterAll(async ({ request }) => {
  // tidy up: remove the alert this run created (demo data stays otherwise untouched)
  const r = await request.post(`${API}/auth/login`, { data: { email: EMAIL, password: PASSWORD } });
  const h = { Authorization: `Bearer ${(await r.json()).access_token}` };
  const list = await (await request.get(`${API}/alerts/profiles`, { headers: h })).json();
  for (const p of (Array.isArray(list) ? list : list.items) as { id: string; name: string }[]) {
    if (p.name.startsWith("E2E ")) await request.delete(`${API}/alerts/profiles/${p.id}`, { headers: h });
  }
});

test("login → filter → open tender → track → create alert → export", async ({ page }) => {
  await login(page);

  // Explorer + filter
  await page.goto("/tenders");
  const table = page.getByTestId("tender-table");
  await expect(table.locator("tbody tr").first()).toBeVisible();
  await page.locator("[data-page-search]").fill("battery");
  await expect(page).toHaveURL(/q=battery/);
  await page.getByRole("radio", { name: "GeM", exact: true }).click();
  await expect(page).toHaveURL(/gem=/);
  const firstLink = table.locator("tbody tr a[href^='/tenders/']").first();
  await expect(firstLink).toBeVisible();
  await expect(firstLink).toContainText(/batter/i);

  // Export the filtered list
  const [download] = await Promise.all([page.waitForEvent("download"), page.getByTestId("export-excel").click()]);
  expect(download.suggestedFilename()).toMatch(/\.xlsx$/);

  // Open a tender and track it
  const href = await firstLink.getAttribute("href");
  await page.goto(href!);
  await expect(page.locator("h1")).toBeVisible();
  const track = page.getByRole("button", { name: /^(Track tender|Tracked, click to untrack)$/ });
  if ((await track.getAttribute("aria-label")) === "Track tender") {
    await track.click();
    await expect(page.getByRole("button", { name: "Tracked, click to untrack" })).toBeVisible();
  }
  await page.goto("/tracker");
  await expect(page.getByText("Identified").first()).toBeVisible();

  // Create an alert
  await page.goto("/alerts/new");
  await page.fill("#name", ALERT_NAME);
  await page.fill("#inc", "lithium");
  await page.keyboard.press("Enter");
  await page.getByRole("button", { name: "Create alert", exact: true }).click();
  await expect(page.getByText("Alert created")).toBeVisible();
  await page.goto("/alerts");
  await expect(page.getByText(ALERT_NAME)).toBeVisible();
});
