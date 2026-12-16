import { expect, test } from "@playwright/test";
import { login, NOTICE, watchErrors } from "./helpers";

test("hospital admin: overview and privacy verification", async ({ page }) => {
  const errors = watchErrors(page);
  await login(page, "Hospital A", "admin.a", "demo-pass");
  await expect(page.getByRole("heading", { name: /Local training: Hospital A/ })).toBeVisible();
  await page.goto("/hadmin/privacy");
  await expect(page.getByRole("heading", { name: "Privacy verification" })).toBeVisible();
  await expect(page.getByText("Outbound traffic log")).toBeVisible();
  await expect(page.getByText("Differential privacy budget")).toBeVisible();
  await page.goto("/hadmin/outliers");
  await expect(page.getByRole("heading", { name: "Outliers and false positives" })).toBeVisible();
  await expect(page.getByText(NOTICE).first()).toBeVisible();
  expect(errors).toEqual([]);
});

test("platform admin: network map, security, registry, drift", async ({ page }) => {
  const errors = watchErrors(page);
  await login(page, "Irynt aggregator", "admin", "admin-demo-pass");
  await expect(page).toHaveURL(/\/admin/);
  await expect(page.locator(".react-flow").first()).toBeVisible();
  for (const [path, heading] of [
    ["/admin/security", /rogue|security/i],
    ["/admin/registry", /registry/i],
    ["/admin/drift", /drift monitoring/i],
    ["/admin/training", /training/i],
    ["/admin/nodes", /node management/i],
    ["/admin/alerts", /alerts/i],
  ] as const) {
    await page.goto(path);
    await expect(page.getByRole("heading", { name: heading }).first()).toBeVisible();
  }
  expect(errors).toEqual([]);
});

test("researcher: evaluation, XAI, fairness, experiments", async ({ page }) => {
  const errors = watchErrors(page);
  await login(page, "Research Institute", "researcher", "demo-pass");
  await expect(page).toHaveURL(/\/research/);
  for (const path of ["/research/xai", "/research/fairness", "/research/experiments"]) {
    await page.goto(path);
    await expect(page.getByRole("heading").first()).toBeVisible();
  }
  expect(errors).toEqual([]);
});
