import type { Page } from "@playwright/test";
import { expect, test } from "./tiles";

const ready = (page: Page) => expect(page.locator(".tw-drawer-body h2")).toContainText(/\S/, { timeout: 20_000 });

test("couche « Fortifications russes » : lignes filtrées et typées à tous les zooms, jamais de tuiles DeepStateMap, option de profondeur, tiroir", async ({ page, tiles }) => {
  test.slow(); // vol de caméra et relief en rendu logiciel (SwiftShader)
  const errors: string[] = [];
  page.on("console", (m) => m.type() === "error" && !/Failed to load resource/.test(m.text()) && errors.push(m.text()));
  page.on("pageerror", (e) => errors.push(String(e)));
  const fetched: string[] = [];
  page.on("request", (r) => { if (/fortifications|deepstatemap/.test(r.url())) fetched.push(r.url()); });

  await page.goto("/#lens=front&t=2026-12-04");
  await ready(page);
  const legend = page.locator(".tw-legend");
  const toggle = legend.locator("[data-layer=fort]");
  await expect(toggle).toHaveAttribute("aria-pressed", "false");
  await expect(legend).not.toContainText("Tranchées");
  expect(fetched).toEqual([]); // rien n'est chargé tant que la couche est éteinte

  // vue d'ensemble : lignes typées vectorisées (fichier chargé à la demande) ; légende typée et datée
  await toggle.click();
  await expect(page).toHaveURL(/layers=fort/);
  await expect(toggle).toHaveAttribute("aria-pressed", "true");
  for (const t of ["Tranchées", "Fossés (antichars)", "Dents de dragon", "Caponnières", "Autres"]) await expect(legend).toContainText(t);
  await expect(legend).toContainText("Tracé DeepStateMap, mis à jour le 6 décembre 2026");
  await expect(legend).toContainText("filtré par l'Observatoire");
  await expect(legend).not.toContainText("Première ligne");
  await expect.poll(() => fetched.some((u) => u.endsWith("front/fortifications.json"))).toBe(true);
  const cellFetched = () => fetched.some((u) => /front\/fortifications\/\d+-\d+\.json$/.test(u));
  expect(cellFetched()).toBe(false); // vue d'ensemble : pas de cellule de détail

  // option « Profondeur depuis le front » : couleur par bande
  const depth = legend.locator("[data-layer=fortd]");
  await depth.click();
  await expect(page).toHaveURL(/layers=fort,fortd/);
  await expect(depth).toHaveAttribute("aria-pressed", "true");
  await expect(legend).toContainText("Première ligne");
  await depth.click();
  await expect(page).not.toHaveURL(/fortd/);

  await page.locator("button.tw-details").click();
  const drawer = page.locator(".tw-drawer-fort");
  await expect(drawer).toContainText("Fortifications russes");
  await expect(drawer).toContainText("Dents de dragon");
  await expect(drawer).toContainText("1re ligne");
  await expect(drawer).toContainText("indépendant");
  await page.locator(".tw-drawer-close").click();

  // bataille, au zoom par défaut puis de plus près : toujours les seules lignes filtrées, aucune tuile DeepStateMap
  await page.goto("/#lens=front&t=2026-12-04&battle=kostiantynivka&layers=fort");
  await ready(page);
  await expect(legend).toContainText("Dents de dragon");
  await expect(page).toHaveURL(/cam=[\d.]+,[\d.]+,10\.\d/, { timeout: 15_000 }); // fin du vol vers la bataille (zoom ≈ 10,3)
  for (let i = 0; i < 2; i++) {
    await page.locator(".maplibregl-ctrl-zoom-in").click();
    await page.waitForTimeout(600);
  }
  // au zoom de bataille : la cellule de détail (tracé du zoom 12) est chargée à la demande
  await expect.poll(cellFetched).toBe(true);

  // éteindre la couche retire aussi l'option de profondeur
  await page.goto("/#lens=front&t=2026-12-04&layers=fort,fortd");
  await ready(page);
  await expect(legend).toContainText("Première ligne");
  await legend.locator("[data-layer=fort]").click();
  await expect(page).not.toHaveURL(/layers=/);
  await expect(legend).not.toContainText("Dents de dragon");
  expect(fetched.filter((u) => /deepstatemap/.test(u))).toEqual([]);
  expect(tiles.outside).toEqual([]);
  expect(errors).toEqual([]);
});
