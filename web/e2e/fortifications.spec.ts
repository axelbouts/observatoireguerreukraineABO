import type { Page } from "@playwright/test";
import { expect, test } from "./tiles";

const ready = (page: Page) => expect(page.locator(".tw-drawer-body h2")).toContainText(/\S/, { timeout: 20_000 });

test("couche « Fortifications russes » : lignes typées en vue d'ensemble, tuiles à jour en bataille, option de profondeur, tiroir", async ({ page, tiles }) => {
  test.slow(); // vol de caméra et relief en rendu logiciel (SwiftShader)
  const errors: string[] = [];
  page.on("console", (m) => m.type() === "error" && !/Failed to load resource/.test(m.text()) && errors.push(m.text()));
  page.on("pageerror", (e) => errors.push(String(e)));
  const fetched: string[] = [];
  page.on("request", (r) => { if (/fortifications/.test(r.url())) fetched.push(r.url()); });
  const served = () => tiles.served["st2.deepstatemap.live"] ?? 0;

  await page.goto("/#lens=front&t=2026-12-04");
  await ready(page);
  const legend = page.locator(".tw-legend");
  const toggle = legend.locator("[data-layer=fort]");
  await expect(toggle).toHaveAttribute("aria-pressed", "false");
  await expect(legend).not.toContainText("Tranchées");
  expect(fetched).toEqual([]); // rien n'est chargé tant que la couche est éteinte
  expect(served()).toBe(0);

  // vue d'ensemble : lignes typées vectorisées (fichier chargé à la demande) ; légende typée et datée
  await toggle.click();
  await expect(page).toHaveURL(/layers=fort/);
  await expect(toggle).toHaveAttribute("aria-pressed", "true");
  for (const t of ["Tranchées", "Fossés (antichars)", "Dents de dragon", "Caponnières", "Autres"]) await expect(legend).toContainText(t);
  await expect(legend).toContainText("Tracé DeepStateMap, mis à jour le 6 décembre 2026");
  await expect(legend).not.toContainText("Première ligne");
  await expect.poll(() => fetched.some((u) => u.endsWith("front/fortifications.json"))).toBe(true);

  // option « Profondeur depuis le front » : bandes en vue d'ensemble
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
  expect(fetched.some((u) => u.endsWith("front/fortifications.json"))).toBe(true);
  await page.locator(".tw-drawer-close").click();

  // bataille, au zoom par défaut (≈ 10) : les tuiles typées et à jour de DeepStateMap (hôte intercepté localement)
  // sont là sans zoomer davantage
  await page.goto("/#lens=front&t=2026-12-04&battle=kostiantynivka&layers=fort");
  await ready(page);
  await expect(legend).toContainText("Dents de dragon");
  await expect(page).toHaveURL(/cam=[\d.]+,[\d.]+,10\.\d/, { timeout: 15_000 }); // fin du vol vers la bataille (zoom ≈ 10,3)
  await expect.poll(served, { timeout: 15_000 }).toBeGreaterThan(0);
  await expect(page.locator(".maplibregl-ctrl-attrib-inner")).toContainText("Fortifications : DeepStateMap", { timeout: 15_000 });

  // éteindre la couche retire aussi l'option de profondeur
  await page.goto("/#lens=front&t=2026-12-04&layers=fort,fortd");
  await ready(page);
  await expect(legend).toContainText("Première ligne");
  await legend.locator("[data-layer=fort]").click();
  await expect(page).not.toHaveURL(/layers=/);
  await expect(legend).not.toContainText("Dents de dragon");
  expect(tiles.outside).toEqual([]);
  expect(errors).toEqual([]);
});
