/**
 * Tuiles de test : les hôtes d'imagerie (EOX, Esri), de relief (AWS Terrarium) et d'étiquettes (OpenFreeMap)
 * et de fortifications (DeepStateMap) sont interceptés et servis localement, pour que la CI ne dépende d'aucun tiers. Toute autre requête sortante
 * est bloquée et relevée dans `outside`.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { test as base, type Page, type Route } from "@playwright/test";

const dir = resolve(import.meta.dirname, "tiles");
const file = (name: string) => readFileSync(resolve(dir, name));
const SAT = file("sat.jpg");
const TERRAIN = file("terrain.png");
const TRENCHES = file("trenches.webp");
const FONTS: Record<string, Buffer> = {
  "Noto Sans Regular": file("fonts/noto-sans-regular-0-255.pbf"),
  "Noto Sans Bold": file("fonts/noto-sans-bold-0-255.pbf"),
};
export const TILEJSON = {
  tilejson: "3.0.0", minzoom: 0, maxzoom: 14,
  tiles: ["https://tiles.openfreemap.org/planet/test/{z}/{x}/{y}.pbf"],
  vector_layers: [{ id: "place", fields: {} }, { id: "boundary", fields: {} }],
};

export interface TileLog { served: Record<string, number>; outside: string[] }

/** Réponse locale pour une requête tierce connue ; null si l'hôte n'est pas prévu. */
function serve(route: Route, log: TileLog): Promise<void> | null {
  const url = new URL(route.request().url());
  const count = (k: string) => { log.served[k] = (log.served[k] ?? 0) + 1; };
  if (url.host === "tiles.maps.eox.at" || url.host === "server.arcgisonline.com") {
    count(url.host);
    return route.fulfill({ status: 200, body: SAT, contentType: "image/jpeg" });
  }
  if (url.host === "s3.amazonaws.com" && url.pathname.startsWith("/elevation-tiles-prod/terrarium/")) {
    count("terrain");
    return route.fulfill({ status: 200, body: TERRAIN, contentType: "image/png" });
  }
  if (url.host === "st2.deepstatemap.live" && url.pathname.startsWith("/trenches/")) {
    count(url.host); // tracé détaillé des fortifications (mode bataille, zoom ≥ 12)
    return route.fulfill({ status: 200, body: TRENCHES, contentType: "image/webp" });
  }
  if (url.host === "tiles.openfreemap.org") {
    count(url.host);
    if (url.pathname === "/planet") return route.fulfill({ status: 200, json: TILEJSON });
    const font = url.pathname.match(/^\/fonts\/([^/]+)\/0-255\.pbf$/);
    const body = font ? FONTS[decodeURIComponent(font[1]).split(",")[0]] : undefined;
    // tuile vectorielle vide (ni ville ni frontière) ou plage de glyphes absente : corps vide accepté par MapLibre
    return route.fulfill({ status: 200, body: body ?? Buffer.alloc(0), contentType: "application/x-protobuf" });
  }
  return null;
}

export async function interceptTiles(page: Page): Promise<TileLog> {
  const log: TileLog = { served: {}, outside: [] };
  await page.route(/^https?:\/\/(?!localhost[:/]|127\.0\.0\.1[:/])/, (route) => {
    const done = serve(route, log);
    if (done) return done;
    log.outside.push(route.request().url());
    return route.abort("blockedbyclient");
  });
  return log;
}

/** `test` avec interception automatique des tuiles ; `tiles` donne le relevé des requêtes. */
export const test = base.extend<{ tiles: TileLog }>({
  tiles: [async ({ page }, use) => { await use(await interceptTiles(page)); }, { auto: true }],
});
export { expect } from "@playwright/test";
