import { readFileSync, existsSync } from "node:fs";
import { resolve } from "node:path";
import { gzipSync } from "node:zlib";
import type { Page } from "@playwright/test";
import { expect, test } from "./tiles";

/** Erreurs console (les tuiles sont servies localement : aucune erreur réseau attendue). */
function watch(page: Page): string[] {
  const errors: string[] = [];
  page.on("console", (m) => m.type() === "error" && !/Failed to load resource/.test(m.text()) && errors.push(m.text()));
  page.on("pageerror", (e) => errors.push(String(e)));
  return errors;
}

/** Scène prête : contenu du tiroir écrit par la lentille (le tiroir lui-même est fermé par défaut). */
const ready = (page: Page) => expect(page.locator(".tw-drawer-body h2")).toContainText(/\S/, { timeout: 20_000 });
const openDetails = async (page: Page) => {
  await page.locator("button.tw-details").click();
  await expect(page.locator(".tw-drawer")).toBeVisible();
};

test("la scène est l'accueil : vue satellite, ligne de front, cartouches, aucun tiers contacté", async ({ page, tiles }) => {
  const errors = watch(page);
  await page.goto("/");
  await ready(page);
  await expect(page.locator(".tw-scene canvas").first()).toBeVisible();
  await expect(page.locator(".tw-lenses a.active")).toHaveText("Front");
  await expect(page.locator(".tw-ctx")).toHaveText("Front");
  await expect(page).toHaveURL(/#lens=front&t=2026-12-05/);
  await expect(page.locator(".tw-cart")).toHaveCount(2);
  await expect(page.locator(".tw-kpis .kpi")).toHaveCount(3);
  await expect(page.locator(".tw-kpis")).toContainText("DeepStateMap");
  await expect(page.locator(".tw-legend")).toContainText("Ligne de front");
  await expect(page.locator(".tw-drawer")).toBeHidden(); // tiroir fermé par défaut
  await page.waitForFunction(() => performance.getEntriesByName("twin:first-frame").length > 0, null, { timeout: 15_000 });
  expect(tiles.served["tiles.maps.eox.at"] ?? 0).toBeGreaterThan(0);
  expect(tiles.served.terrain ?? 0).toBeGreaterThan(0);
  expect(tiles.outside).toEqual([]);
  expect(errors).toEqual([]);
});

test("badge d'imagerie et attributions selon le zoom", async ({ page }) => {
  await page.goto("/");
  await ready(page);
  await expect(page.locator(".tw-imagery")).toContainText("Sentinel-2 cloudless 2024");
  await expect(page.locator(".tw-imagery")).toContainText("pas une vue actuelle");
  await expect(page.locator(".tw-imagery")).toContainText("CC BY-NC-SA");
  await expect(page.locator(".maplibregl-ctrl-attrib-inner")).toContainText("EOX", { timeout: 15_000 });
  await expect(page.locator(".maplibregl-ctrl-attrib-inner")).toContainText("OpenStreetMap");
  await page.goto("/?z#lens=front&cam=37.7,48.55,13.2,0,0");
  await ready(page);
  await expect(page.locator(".tw-imagery")).toContainText("Esri World Imagery (prises 2019-2023)");
  await expect(page.locator(".maplibregl-ctrl-attrib-inner")).toContainText("Esri", { timeout: 15_000 });
});

test("mode bataille : cartouche, unités, chronologie, sortie par Échap", async ({ page }) => {
  test.slow(); // vol de caméra et relief en rendu logiciel (SwiftShader)
  const errors = watch(page);
  await page.goto("/#lens=front&t=2026-12-04");
  await ready(page);
  await page.locator(".tw-cart [data-battle=kostiantynivka]").filter({ visible: true }).click();
  await expect(page).toHaveURL(/battle=kostiantynivka/);
  await expect(page.locator(".tw-ctx")).toContainText("Kostiantynivka");
  await expect(page.locator(".tw-kpi-card")).toContainText("Avancée russe");
  await expect(page.locator(".tw-kpi-card")).toContainText("DeepStateMap");
  await expect(page.locator(".tw-cart")).toHaveCount(0);
  await openDetails(page);
  await expect(page.locator(".tw-drawer-body h2")).toContainText("Kostiantynivka");
  await page.locator(".tw-drawer [data-unit]").first().click();
  await expect(page.locator(".tw-unit-card")).toContainText("Déclaré par");
  await expect(page.locator(".tw-unit-card a")).toHaveAttribute("href", /^https:\/\//);
  await expect(page.locator(".tw-chrono li").first()).toBeVisible();
  await page.keyboard.press("Escape"); // ferme d'abord le tiroir…
  await expect(page.locator(".tw-drawer")).toBeHidden();
  await expect(page).toHaveURL(/battle=/);
  await page.keyboard.press("Escape"); // … puis quitte la bataille
  await expect(page).not.toHaveURL(/battle=/);
  await expect(page.locator(".tw-ctx")).toHaveText("Front");
  await expect(page.locator(".tw-drawer-body h2")).toContainText("Front");
  expect(errors).toEqual([]);
});

test("lecture de la frise : la date avance et l'URL suit", async ({ page }) => {
  await page.goto("/#lens=front&t=2026-01-01");
  await ready(page);
  const before = await page.locator(".tl-date").textContent();
  await page.locator("button.play").click();
  await page.waitForTimeout(2000);
  await page.locator("button.play").click();
  await expect(page.locator(".tl-date")).not.toHaveText(before!);
  expect(new URL(page.url()).hash).not.toContain("t=2026-01-01");
});

test("une URL partagée restaure la vue", async ({ page }) => {
  await page.goto("/#lens=front&t=2026-11-30&battle=kostiantynivka");
  await ready(page);
  await expect(page.locator(".tw-ctx")).toContainText("Kostiantynivka");
  await expect(page.locator(".tl-date")).toHaveText(/30 novembre 2026/);
  await page.reload();
  await ready(page);
  await expect(page.locator(".tw-drawer-body h2")).toContainText("Kostiantynivka");
});

test("une URL invalide retombe sur les valeurs par défaut sans erreur", async ({ page }) => {
  const errors = watch(page);
  await page.goto("/#lens=zzz&t=abc&battle=nope&cam=1,2");
  await ready(page);
  await expect(page.locator(".tw-drawer-body h2")).toContainText("Front");
  await expect(page).toHaveURL(/#lens=front&t=2026-12-05/);
  expect(page.url()).not.toContain("battle=");
  expect(errors).toEqual([]);
});

test("repli 2D", async ({ page }) => {
  const errors = watch(page);
  await page.goto("/?mode=2d#lens=front");
  await ready(page);
  await expect(page.locator(".tw-mode")).toBeVisible();
  await expect(page.locator(".tw-scene canvas").first()).toBeVisible();
  expect(errors).toEqual([]);
});

test("les vues classiques restent accessibles", async ({ page }) => {
  await page.goto("/");
  await ready(page);
  await expect(page.locator("a.tw-classic")).toHaveAttribute("href", "#/synthese");
  await page.goto("/#/pertes");
  await expect(page.locator("nav a.active")).toHaveText("Pertes");
  await page.locator("a.twin-link").click();
  await ready(page);
});

test("@budget données réelles : poids par lentille et première image", async ({ page }) => {
  const real = resolve(process.cwd(), "../data");
  test.skip(!existsSync(resolve(real, "front/frames/index.json")), "données réelles absentes");
  let bytes = 0;
  await page.route("**/data/**", (route) => {
    const rel = decodeURIComponent(new URL(route.request().url()).pathname.replace(/^.*\/data\//, ""));
    const file = resolve(real, rel);
    if (!file.startsWith(real) || !existsSync(file)) return route.fulfill({ status: 404, body: "" });
    const body = readFileSync(file);
    bytes += gzipSync(body).length; // GitHub Pages sert le JSON compressé
    return route.fulfill({ status: 200, body, contentType: "application/json" });
  });
  await page.goto("/");
  await ready(page);
  const front = bytes;
  await page.waitForFunction(() => performance.getEntriesByName("twin:first-frame").length > 0, null, { timeout: 15_000 });
  const firstFrame = await page.evaluate(() => performance.getEntriesByName("twin:first-frame")[0]?.startTime ?? null);
  await openDetails(page);
  await page.locator(".tw-drawer [data-battle=kostiantynivka]").click();
  await expect(page.locator(".tw-drawer-body h2")).toContainText("Kostiantynivka");
  await page.waitForLoadState("networkidle");
  const battle = bytes - front;
  console.log(`budget : Front ${Math.round(front / 1024)} Ko, bataille +${Math.round(battle / 1024)} Ko, première image ${Math.round(firstFrame ?? -1)} ms`);
  expect(front).toBeLessThan(1.5 * 1024 * 1024);
  expect(battle).toBeLessThan(1024 * 1024);
  expect(firstFrame).not.toBeNull();
  expect(firstFrame!).toBeLessThan(6000);
});

test("sans WebGL2 : tiroir et frise utilisables, message clair, aucune erreur", async ({ page }) => {
  const errors = watch(page);
  await page.addInitScript(() => {
    const orig = HTMLCanvasElement.prototype.getContext;
    // @ts-expect-error simulation d'un appareil sans WebGL2
    HTMLCanvasElement.prototype.getContext = function (type: string, ...a: unknown[]) {
      return type === "webgl2" ? null : orig.call(this, type as "2d", ...(a as []));
    };
  });
  await page.goto("/");
  await ready(page);
  await expect(page.locator(".tw-mode")).toContainText("WebGL2");
  await openDetails(page);
  await page.locator(".tw-drawer [data-battle=kostiantynivka]").click();
  await expect(page.locator(".tw-drawer-body h2")).toContainText("Kostiantynivka");
  expect(errors).toEqual([]);
});

test("image satellite inaccessible : message clair, front et détails restent affichés", async ({ page }) => {
  const errors = watch(page);
  await page.route(/^https:\/\/(tiles\.maps\.eox\.at|server\.arcgisonline\.com)\//, (r) => r.abort());
  await page.goto("/");
  await ready(page);
  await expect(page.locator(".tw-mode")).toContainText("Image satellite indisponible", { timeout: 15_000 });
  await expect(page.locator(".tw-cart")).toHaveCount(2);
  expect(errors).toEqual([]);
});

test("quitter la scène pendant son chargement ne réécrit pas l'adresse", async ({ page }) => {
  const errors = watch(page);
  let release!: () => void;
  const gate = new Promise<void>((r) => { release = r; });
  await page.route("**/data/front/frames/index.json", async (route) => { await gate; await route.continue(); });
  await page.goto("/");
  await page.evaluate(() => { location.hash = "#/pertes"; });
  await expect(page.locator("nav a.active")).toHaveText("Pertes");
  release();
  await page.waitForTimeout(1500);
  expect(new URL(page.url()).hash).toBe("#/pertes");
  await expect(page.locator("nav a.active")).toHaveText("Pertes");
  expect(errors).toEqual([]);
});
