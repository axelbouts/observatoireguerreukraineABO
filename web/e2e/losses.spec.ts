import { expect, test } from "@playwright/test";

test("la page Pertes affiche chaque source avec son étiquette, sans erreur console", async ({ page }) => {
  const errors: string[] = [];
  page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
  page.on("pageerror", (e) => errors.push(String(e)));
  await page.goto("/#/pertes");
  const tiles = page.locator(".tile.loss");
  await expect(tiles).toHaveCount(4);
  await expect(tiles.nth(0)).toContainText("selon l'Ukraine");
  await expect(tiles.nth(1)).toContainText("source indépendante");
  await expect(page.locator("#c-gs .uplot")).toBeVisible();
  await page.selectOption("#gs-field", "tanks");
  await expect(page.locator("#c-gs .u-title")).toContainText("Chars");
  await expect(page.locator(".tbl").first()).toContainText("Chars");
  expect(errors).toEqual([]);
});
