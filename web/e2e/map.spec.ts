import { expect, test } from "@playwright/test";

test("la carte affiche légende, curseur, bilan et source sans erreur console", async ({ page }) => {
  const errors: string[] = [];
  page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
  page.on("pageerror", (e) => errors.push(String(e)));
  await page.goto("/#/carte");
  await expect(page.locator(".legend")).toContainText("Territoire sous contrôle russe");
  await expect(page.locator(".timebar input[type=range]")).toBeVisible();
  await expect(page.locator(".timebar .delta")).toContainText("km² Russie");
  await expect(page.locator("#map-src")).toContainText("DeepStateMap", { timeout: 15_000 });
  await expect(page.locator("#map-src")).toContainText("source indépendante");
  expect(errors).toEqual([]);
});
