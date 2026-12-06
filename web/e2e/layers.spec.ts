import type { Page } from "@playwright/test";
import { expect, test } from "./tiles";

/** Couches facultatives du jumeau : directions d'attaque (DeepStateMap) et frappes sur la logistique. */
function watch(page: Page): string[] {
  const errors: string[] = [];
  page.on("console", (m) => m.type() === "error" && !/Failed to load resource/.test(m.text()) && errors.push(m.text()));
  page.on("pageerror", (e) => errors.push(String(e)));
  return errors;
}
const ready = (page: Page) => expect(page.locator(".tw-drawer-body h2")).toContainText(/\S/, { timeout: 20_000 });
const slot = (page: Page, id: string) => page.locator(`.tw-layers [data-slot="${id}"]`);

test("directions d'attaque : couche par l'adresse, suit la date, aussi en bataille", async ({ page, tiles }) => {
  test.slow();
  const errors = watch(page);
  await page.goto("/#lens=front&t=2026-12-05&layers=attaques");
  await ready(page);
  await expect(page.locator("input[data-toggle=attaques]")).toBeChecked();
  await expect(slot(page, "attaques")).toContainText("Direction d'attaque russe (DeepStateMap)");
  await expect(slot(page, "attaques")).toContainText("61 flèches");
  await expect(slot(page, "attaques")).toContainText("4 décembre 2026");
  await expect(slot(page, "attaques")).toContainText("source indépendante");
  // la frise remonte d'une semaine : carte du 27 novembre
  await page.goto("/#lens=front&t=2026-12-01&layers=attaques");
  await expect(slot(page, "attaques")).toContainText("60 flèches");
  await expect(slot(page, "attaques")).toContainText("27 novembre 2026");
  // mode bataille : la couche reste
  await page.goto("/#lens=front&t=2026-12-04&battle=kostiantynivka&layers=attaques");
  await expect(page.locator(".tw-ctx")).toContainText("Kostiantynivka", { timeout: 20_000 });
  await expect(slot(page, "attaques")).toContainText("61 flèches");
  // décocher retire la couche de l'adresse
  await page.locator("input[data-toggle=attaques]").uncheck();
  await expect(page).not.toHaveURL(/layers=/);
  await expect(slot(page, "attaques")).toBeHidden();
  expect(tiles.outside).toEqual([]);
  expect(errors).toEqual([]);
});

test("frappes sur la logistique : case à cocher, légende, décompte dans les détails", async ({ page, tiles }) => {
  const errors = watch(page);
  await page.goto("/#lens=front&t=2026-12-05");
  await ready(page);
  await expect(slot(page, "logistique")).toBeHidden();
  await page.locator("input[data-toggle=logistique]").check();
  await expect(page).toHaveURL(/layers=logistique/);
  await expect(slot(page, "logistique")).toContainText("Feu confirmé par satellite (NASA FIRMS)");
  await expect(slot(page, "logistique")).toContainText("23 frappes signalées");
  await expect(slot(page, "logistique")).toContainText("(21 ukrainiennes, 2 russes)");
  await expect(slot(page, "logistique")).toContainText("Raffinerie");
  await expect(slot(page, "logistique")).toContainText("Port ou infrastructure portuaire");
  await expect(slot(page, "logistique")).toContainText("Carré : frappe russe");
  await page.locator("button.tw-details").click();
  const block = page.locator(".tw-drawer-extra");
  await expect(block).toContainText("Frappes sur la logistique");
  await expect(block).toContainText("Raffinerie");
  // tableau camp × type : 1 port et 1 ferroviaire côté russe, revendications non vérifiées
  await expect(block.locator(".tw-logi-table tr.total")).toContainText(/Total\s*21\s*2/);
  await expect(block).toContainText("revendication du ministère russe de la Défense, non vérifiée");
  await expect(block).toContainText("1 frappe sans ville citée par la source");
  await expect(block.locator("a").first()).toHaveAttribute("href", /^https:\/\/t\.me\//);
  // trente jours avant le 1er octobre : rien dans nos données
  await page.goto("/#lens=front&t=2026-10-01&layers=logistique");
  await expect(slot(page, "logistique")).toContainText("0 frappe signalée");
  expect(tiles.outside).toEqual([]);
  expect(errors).toEqual([]);
});
