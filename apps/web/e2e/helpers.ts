import { expect, type Page } from "@playwright/test";

export const NOTICE = "RadioFed is a clinical decision-support tool. Final diagnosis rests with a qualified clinician.";

export async function login(page: Page, node: string, username: string, password: string) {
  await page.goto("/login");
  await page.getByRole("radio", { name: new RegExp(node, "i") }).check({ force: true });
  await page.getByLabel("Username").fill(username);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).not.toHaveURL(/\/login$/);
}

/** Fail the test on any uncaught page error or console error. */
export function watchErrors(page: Page) {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("console", (m) => {
    // Failed requests are reported by the response listener with their URL.
    if (m.type() === "error" && !m.text().startsWith("Failed to load resource")) errors.push(m.text());
  });
  page.on("response", (r) => {
    if (r.status() >= 400) errors.push(`${r.status()} ${r.request().method()} ${new URL(r.url()).pathname}`);
  });
  return errors;
}
