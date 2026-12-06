import type { Page } from "@playwright/test";
import { expect, test } from "./tiles";

const ready = (page: Page) => expect(page.locator(".tw-drawer-body h2")).toContainText(/\S/, { timeout: 20_000 });

test("couche « Fortifications russes » : chargée à la demande, légende, tiroir, tracé détaillé en bataille", async ({ page, tiles }) => {
  test.slow(); // vol de caméra et relief en rendu logiciel (SwiftShader)
  const errors: string[] = [];
  page.on("console", (m) => m.type() === "error" && !/Failed to load resource/.test(m.text()) && errors.push(m.text()));
  page.on("pageerror", (e) => errors.push(String(e)));
  const fetched: string[] = [];
  page.on("request", (r) => { if (/fortifications/.test(r.url())) fetched.push(r.url()); });

  await page.goto("/#lens=front&t=2026-12-04");
  await ready(page);
  const toggle = page.locator(".tw-legend [data-layer=fort]");
  await expect(toggle).toHaveAttribute("aria-pressed", "false");
  await expect(page.locator(".tw-legend")).not.toContainText("Première ligne");
  expect(fetched).toEqual([]); // rien n'est chargé tant que la couche est éteinte

  await toggle.click();
  await expect(page).toHaveURL(/layers=fort/);
  await expect(toggle).toHaveAttribute("aria-pressed", "true");
  await expect(page.locator(".tw-legend")).toContainText("Première ligne");
  await expect(page.locator(".tw-legend")).toContainText("DeepStateMap");
  await page.locator("button.tw-details").click();
  await expect(page.locator(".tw-drawer-extra")).toContainText("Fortifications russes");
  await expect(page.locator(".tw-drawer-extra")).toContainText("indépendant");
  expect(fetched.some((u) => u.endsWith("front/fortifications.json"))).toBe(true);
  await page.locator(".tw-drawer-close").click();

  // bataille, de près : le tracé détaillé et typé de DeepStateMap s'ajoute (hôte intercepté localement)
  await page.goto("/#lens=front&t=2026-12-04&battle=kostiantynivka&layers=fort");
  await ready(page);
  await expect(page.locator(".tw-legend")).toContainText("Dents de dragon");
  await expect(page).toHaveURL(/cam=[\d.]+,[\d.]+,10\.\d/, { timeout: 15_000 }); // fin du vol vers la bataille (zoom ≈ 10,3)
  for (let i = 0; i < 2; i++) {
    await page.locator(".maplibregl-ctrl-zoom-in").click();
    await page.waitForTimeout(600);
  }
  await expect.poll(() => tiles.served["st2.deepstatemap.live"] ?? 0, { timeout: 15_000 }).toBeGreaterThan(0);
  await expect(page.locator(".maplibregl-ctrl-attrib-inner")).toContainText("Fortifications : DeepStateMap", { timeout: 15_000 });

  await page.locator(".tw-legend [data-layer=fort]").click();
  await expect(page).not.toHaveURL(/layers=fort/);
  await expect(page.locator(".tw-legend")).not.toContainText("Dents de dragon");
  expect(tiles.outside).toEqual([]);
  expect(errors).toEqual([]);
});
