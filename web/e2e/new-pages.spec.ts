import { expect, test, type Page } from "@playwright/test";

function watch(page: Page): string[] {
  const errors: string[] = [];
  page.on("console", (m) => m.type() === "error" && !/openfreemap|tiles|ERR_/.test(m.text()) && errors.push(m.text()));
  page.on("pageerror", (e) => errors.push(String(e)));
  return errors;
}

test("la synthèse classique résume front, batailles, frappes", async ({ page }) => {
  const errors = watch(page);
  await page.goto("/#/synthese");
  await expect(page.locator("h2")).toHaveText("Ce qui a changé");
  await expect(page.locator(".card h3").first()).toContainText("Front");
  await expect(page.locator(".card", { hasText: "Batailles" })).toBeVisible();
  expect(errors).toEqual([]);
});

test("la page Batailles affiche une carte par bataille avec graphique et localités", async ({ page }) => {
  const errors = watch(page);
  await page.goto("/#/batailles");
  await expect(page.locator("article.battle")).toHaveCount(2);
  await expect(page.locator("article.battle .uplot").first()).toBeVisible();
  await expect(page.locator("article.battle .st").first()).toBeVisible();
  expect(errors).toEqual([]);
});

test("la page Frappes affiche la carte des régions et filtre par arme", async ({ page }) => {
  const errors = watch(page);
  await page.goto("/#/frappes");
  await expect(page.locator("svg.choro path")).toHaveCount(25);
  await page.getByRole("button", { name: "bombe guidée" }).click();
  await expect(page.locator("#regions .tbl tbody tr").first()).toContainText("Zaporijjia");
  expect(errors).toEqual([]);
});

test("la page Guerre hybride liste les incidents et filtre par catégorie", async ({ page }) => {
  const errors = watch(page);
  await page.goto("/#/hybride");
  await expect(page.locator("#hlist li.incident")).toHaveCount(2);
  const first = page.locator("#hlist li.incident").first();
  await expect(first.locator("summary")).toHaveText("3 sources");
  await expect(first.locator(".att")).toHaveAttribute("title", /autorité/);
  await first.locator("summary").click();
  await expect(first.locator("details li")).toHaveCount(3);
  await page.getByRole("button", { name: "cyber", exact: true }).click();
  await expect(page.locator("#hlist li.incident")).toHaveCount(1);
  await expect(page.locator("#hlist")).toContainText("Allemagne");
  expect(errors).toEqual([]);
});
