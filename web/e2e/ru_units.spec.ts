import type { Page } from "@playwright/test";
import { expect, test } from "./tiles";

/** Couche facultative « Unités russes (DeepStateMap) » de la vue d'ensemble (fixtures : Donbass, 27/11 et 04/12/2026). */
function watch(page: Page): string[] {
  const errors: string[] = [];
  page.on("console", (m) => m.type() === "error" && !/Failed to load resource/.test(m.text()) && errors.push(m.text()));
  page.on("pageerror", (e) => errors.push(String(e)));
  return errors;
}
const ready = (page: Page) => expect(page.locator(".tw-drawer-body h2")).toContainText(/\S/, { timeout: 20_000 });
const slot = (page: Page) => page.locator('.tw-layers [data-slot="unites-ru"]');

test("unités russes DeepStateMap : couche par l'adresse, suit la date, décompte et déplacements, retrait en bataille", async ({ page, tiles }) => {
  test.slow();
  const errors = watch(page);
  await page.goto("/#lens=front&t=2026-12-05&layers=unites-ru");
  await ready(page);
  await expect(page.locator("input[data-toggle=unites-ru]")).toBeChecked();
  await expect(slot(page)).toContainText("position indicative publiée par DeepStateMap");
  await expect(slot(page)).toContainText("113 marqueurs");
  await expect(slot(page)).toContainText("4 décembre 2026");
  await expect(slot(page)).toContainText("source indépendante");
  await page.locator("button.tw-details").click();
  const block = page.locator('.tw-drawer-extra [data-slot="unites-ru"]');
  await expect(block).toContainText("Unités russes (DeepStateMap)");
  await expect(block).toContainText("dans la vue (113 sur la carte)");
  await expect(block).toContainText("Plus grands déplacements sur 30 jours");
  await expect(block).toContainText("ne publie pas les positions des unités ukrainiennes");
  await expect(block.locator("table.tw-table tr").first()).toContainText(/armées|corps|divisions|brigades/);
  // la frise remonte d'une semaine : carte du 27 novembre
  await page.goto("/#lens=front&t=2026-12-01&layers=unites-ru");
  await expect(slot(page)).toContainText("27 novembre 2026");
  // mode bataille : les unités de la zone passent dans les forces en présence
  await page.goto("/#lens=front&t=2026-12-04&battle=kostiantynivka&layers=unites-ru");
  await expect(page.locator(".tw-ctx")).toContainText("Kostiantynivka", { timeout: 20_000 });
  await expect(slot(page)).toContainText("forces en présence");
  await page.locator("input[data-toggle=unites-ru]").uncheck();
  await expect(page).not.toHaveURL(/layers=/);
  expect(tiles.outside).toEqual([]);
  expect(errors).toEqual([]);
});
