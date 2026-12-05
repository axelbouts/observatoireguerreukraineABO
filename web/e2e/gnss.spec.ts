import { expect, test } from "@playwright/test";

test("la page Guerre hybride affiche le brouillage GPS mesuré", async ({ page }) => {
  const errors: string[] = [];
  page.on("console", (m) => m.type() === "error" && !/openfreemap|tiles|ERR_/.test(m.text()) && errors.push(m.text()));
  page.on("pageerror", (e) => errors.push(String(e)));
  await page.goto("/#/hybride");
  const section = page.locator("#gnss");
  await expect(section.locator("h3")).toHaveText("Brouillage GPS mesuré");
  await expect(section.locator(".tbl tbody tr")).toHaveCount(6);
  await expect(section.locator(".tbl")).toContainText("Baltique");
  await expect(section.locator(".uplot")).toBeVisible();
  await expect(section.locator("#gnss-map canvas")).toBeVisible();
  await expect(section).toContainText("GPSJam.org");
  expect(errors).toEqual([]);
});
