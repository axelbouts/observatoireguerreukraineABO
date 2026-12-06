import type { Page } from "@playwright/test";
import { expect, test } from "./tiles";

const ready = (page: Page) => expect(page.locator(".tw-drawer-body h2")).toContainText(/\S/, { timeout: 20_000 });

test("tiroir : combats par direction (état-major ukrainien), brigades signalées avec délai, revendications russes", async ({ page }) => {
  test.slow();
  const errors: string[] = [];
  page.on("console", (m) => m.type() === "error" && !/Failed to load resource/.test(m.text()) && errors.push(m.text()));
  page.on("pageerror", (e) => errors.push(String(e)));

  await page.goto("/#lens=front&t=2026-12-05");
  await ready(page);
  await page.locator("button.tw-details").click();
  const ua = page.locator(".tw-drawer .tw-ua");
  await expect(ua).toContainText("Combats par direction");
  await expect(ua).toContainText("déclaré par l'état-major ukrainien");
  await expect(ua.locator(".tw-ua-chart canvas")).toHaveCount(1, { timeout: 10_000 }); // graphique uPlot
  await expect(ua.locator(".tw-ua-dirs tbody tr").first()).toContainText("Kostiantynivka");
  await expect(ua.locator(".tw-ua-sectors")).toContainText("93e brigade mécanisée");
  await expect(ua).toContainText("Formations ukrainiennes revendiquées frappées par le ministère russe de la Défense (revendication non vérifiée)");
  await expect(ua).toContainText("Dernier bilan détaillé publié sur Telegram");

  // mode bataille : série de la direction, brigades de la direction, sans symbole sur la carte
  await page.goto("/#lens=front&t=2026-12-05&battle=kostiantynivka");
  await ready(page);
  await expect(page.locator(".tw-drawer-body h2")).toContainText("Kostiantynivka");
  const b = page.locator(".tw-drawer .tw-ua");
  await expect(b).toContainText("Combats sur la direction Kostiantynivka");
  await expect(b).toContainText("Brigades ukrainiennes signalées sur cette direction (sources ukrainiennes publiques, délai ≥ 7 jours)");
  await expect(b.locator(".tw-ua-units li").first()).toContainText("brigade");
  await expect(b.locator(".tw-ua-units a").first()).toHaveAttribute("href", /^https:\/\/t\.me\//);
  // délai : à une date antérieure de moins de 7 jours à la première mention, rien n'est affiché
  await page.goto("/#lens=front&t=2026-11-18&battle=kostiantynivka");
  await ready(page);
  await expect(page.locator(".tw-drawer .tw-ua")).toContainText("Aucune brigade nommée");
  expect(errors).toEqual([]);
});
