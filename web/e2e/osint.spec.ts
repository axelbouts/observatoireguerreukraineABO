import { expect, test } from "@playwright/test";

test("le fil OSINT s'affiche, se filtre et ne contient aucun script tiers", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
  await page.goto("/#/osint");
  await expect(page.locator(".osint-item").first()).toBeVisible();
  const total = await page.locator(".osint-item").count();
  await page.selectOption("select[data-f=camp]", "RU");
  await expect(page.locator(".osint-item").first()).toContainText("selon la Russie");
  expect(await page.locator(".osint-item").count()).toBeLessThan(total);
  expect(await page.locator("#osint-list script, #osint-list img, #osint-list iframe").count()).toBe(0);
  expect(errors).toEqual([]);
});
