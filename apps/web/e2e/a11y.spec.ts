import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { login } from "./helpers";

async function audit(page: Page, name: string) {
  const res = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
  const serious = res.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
  for (const v of serious)
    for (const n of v.nodes.slice(0, 3)) console.log(`[${name}] ${v.id}: ${n.target.join(" ")} :: ${n.failureSummary?.split("\n").pop()}`);
  expect(serious.map((v) => v.id), name).toEqual([]);
}

test("login page", async ({ page }) => {
  await page.goto("/login");
  await audit(page, "login");
});

test("doctor worklist and reading room", async ({ page }) => {
  await login(page, "Hospital A", "doctor.a", "demo-pass");
  await expect(page.locator("[id^=row-]").first()).toBeVisible();
  await audit(page, "worklist");
  await page.keyboard.press("Enter");
  await expect(page.locator("canvas").first()).toBeVisible();
  await expect(page.getByText(/Showing why/)).toBeVisible();
  await audit(page, "study");
});

test("hospital admin privacy", async ({ page }) => {
  await login(page, "Hospital A", "admin.a", "demo-pass");
  await page.goto("/hadmin/privacy");
  await expect(page.getByRole("heading", { name: "Privacy verification" })).toBeVisible();
  await audit(page, "hadmin-privacy");
});

test("platform admin pages", async ({ page }) => {
  await login(page, "Irynt aggregator", "admin", "admin-demo-pass");
  for (const p of ["/admin/training", "/admin/security", "/admin/registry"]) {
    await page.goto(p);
    await expect(page.getByRole("heading").first()).toBeVisible();
    await page.waitForLoadState("networkidle");
    await audit(page, p);
  }
});
