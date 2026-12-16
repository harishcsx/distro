import { expect, test } from "@playwright/test";
import { NOTICE, watchErrors } from "./helpers";

test("doctor: login → emergency read → correct → sign off, keyboard only", async ({ page }) => {
  const errors = watchErrors(page);
  const t0 = Date.now();
  await page.goto("/login");
  // Hospital A is the default node; username has autofocus.
  await page.keyboard.type("doctor.a");
  await page.keyboard.press("Tab");
  await page.keyboard.type("demo-pass");
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/worklist/);
  await expect(page.getByText(NOTICE).first()).toBeVisible();
  await expect(page.locator("[id^=row-]").first()).toBeVisible();

  await page.keyboard.press("e"); // emergency mode on the top critical case
  await expect(page).toHaveURL(/mode=emergency/);
  await expect(page.locator("canvas").first()).toBeVisible();
  console.log(`emergency view usable after ${Date.now() - t0} ms from opening the login page`);

  await page.keyboard.press("h"); // heatmap off
  await page.keyboard.press("h"); // and on again
  await page.keyboard.press("1"); // select top finding
  await page.keyboard.press("d"); // disagree with it
  await expect(page.getByText(/improve the model in the next round/i)).toBeVisible();

  const accession = (await page.locator("main .num").first().textContent())?.trim() ?? "";
  await page.keyboard.press("s"); // sign off dialog
  await expect(page.getByRole("dialog", { name: /sign off/i })).toBeVisible();
  await page.keyboard.press("Enter"); // focus starts on "Confirm sign-off"
  // Emergency mode confirms and moves straight to the next case.
  await expect(page.getByRole("status").filter({ hasText: `Signed ${accession}` })).toBeVisible();
  expect(errors).toEqual([]);
});

test("doctor cannot open admin pages (UI guard; API is tested in pytest)", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("Username").fill("doctor.a");
  await page.getByLabel("Password").fill("demo-pass");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL(/\/worklist/);
  await page.goto("/admin");
  await expect(page).not.toHaveURL(/\/admin$/);
});
