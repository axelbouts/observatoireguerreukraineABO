/**
 * Couches natives du front (vue d'ensemble et bataille) : GeoJSON, styles MapLibre, fondu entre deux jeux A/B.
 * La ligne de front (contact) est l'élément le plus saillant ; le territoire occupé n'est qu'un voile léger.
 */
import type { LayerSpecification } from "maplibre-gl";
import type { ML, MP } from "./frames";
import type { Scene } from "./scene";

export type FrontKind = "occupied" | "contested" | "gained" | "lost" | "front";
export interface FrontGeom { occupied?: MP; contested?: MP; gained?: MP; lost?: MP; frontline?: ML }

export const PALETTE = {
  ru: "#e8432f", ruSoft: "#ff6b57", glow: "#ff2d16", core: "#ffd9cf",
  ua: "#3d9bff", uaSoft: "#8cc6ff", contested: "#d9b46a", ink: "#0b0f14",
};

const FADE = { duration: 450, delay: 0 };

/** Un objet GeoJSON par couche, distingué par la propriété `k`. */
export function frontFeatures(g: FrontGeom | null): GeoJSON.FeatureCollection {
  const features: GeoJSON.Feature[] = [];
  if (g) {
    for (const k of ["occupied", "contested", "gained", "lost"] as const) {
      const mp = g[k];
      if (mp?.length) features.push({ type: "Feature", properties: { k }, geometry: { type: "MultiPolygon", coordinates: mp } });
    }
    if (g.frontline?.length) {
      features.push({ type: "Feature", properties: { k: "front" }, geometry: { type: "MultiLineString", coordinates: g.frontline } });
    }
  }
  return { type: "FeatureCollection", features };
}

const is = (k: FrontKind) => ["==", ["get", "k"], k] as ["==", ["get", string], string];

export interface FrontStyle { occupied: number; glowWidth: number; coreWidth: number; changes: number }
/** Vue d'ensemble : traits plus fins ; bataille : la ligne et les changements de la semaine dominent. */
export const OVERVIEW_STYLE: FrontStyle = { occupied: 0.11, glowWidth: 9, coreWidth: 1.6, changes: 0.4 };
export const BATTLE_STYLE: FrontStyle = { occupied: 0.14, glowWidth: 16, coreWidth: 2.6, changes: 0.38 };

/** Spécifications d'un jeu (A ou B) ; opacités à 0 : `fader` les révèle en fondu. */
export function frontLayerSpecs(prefix: string, source: string, st: FrontStyle): { specs: LayerSpecification[]; opacity: [string, string, number][] } {
  const z = (lo: number, hi: number) => ["interpolate", ["linear"], ["zoom"], 5, lo, 12, hi] as unknown as number;
  const L: [LayerSpecification, string, number][] = [
    [{ id: `${prefix}-occupied`, type: "fill", source, filter: is("occupied"),
       paint: { "fill-color": PALETTE.ru, "fill-opacity": 0, "fill-opacity-transition": FADE, "fill-antialias": false } },
     "fill-opacity", st.occupied],
    [{ id: `${prefix}-contested`, type: "fill", source, filter: is("contested"),
       paint: { "fill-pattern": "hatch", "fill-opacity": 0, "fill-opacity-transition": FADE } }, "fill-opacity", 0.85],
    [{ id: `${prefix}-contested-edge`, type: "line", source, filter: is("contested"),
       paint: { "line-color": PALETTE.contested, "line-width": 1, "line-dasharray": [2, 2], "line-opacity": 0,
                "line-opacity-transition": FADE } }, "line-opacity", 0.75],
    [{ id: `${prefix}-gained`, type: "fill", source, filter: is("gained"),
       paint: { "fill-color": PALETTE.ruSoft, "fill-opacity": 0, "fill-opacity-transition": FADE } }, "fill-opacity", st.changes],
    [{ id: `${prefix}-gained-edge`, type: "line", source, filter: is("gained"),
       paint: { "line-color": PALETTE.ruSoft, "line-width": z(1.2, 2.4), "line-opacity": 0, "line-opacity-transition": FADE } },
     "line-opacity", 1],
    [{ id: `${prefix}-lost`, type: "fill", source, filter: is("lost"),
       paint: { "fill-color": PALETTE.ua, "fill-opacity": 0, "fill-opacity-transition": FADE } }, "fill-opacity", st.changes],
    [{ id: `${prefix}-lost-edge`, type: "line", source, filter: is("lost"),
       paint: { "line-color": PALETTE.uaSoft, "line-width": z(1.2, 2.4), "line-opacity": 0, "line-opacity-transition": FADE } },
     "line-opacity", 1],
    [{ id: `${prefix}-front-glow`, type: "line", source, filter: is("front"),
       layout: { "line-join": "round", "line-cap": "round" },
       paint: { "line-color": PALETTE.glow, "line-width": z(st.glowWidth * 0.8, st.glowWidth * 1.4), "line-blur": z(st.glowWidth * 0.6, st.glowWidth),
                "line-opacity": 0, "line-opacity-transition": FADE } }, "line-opacity", 0.75],
    [{ id: `${prefix}-front-line`, type: "line", source, filter: is("front"),
       layout: { "line-join": "round", "line-cap": "round" },
       paint: { "line-color": PALETTE.ruSoft, "line-width": z(st.coreWidth * 1.6, st.coreWidth * 2.2), "line-opacity": 0,
                "line-opacity-transition": FADE } }, "line-opacity", 1],
    [{ id: `${prefix}-front-core`, type: "line", source, filter: is("front"),
       layout: { "line-join": "round", "line-cap": "round" },
       paint: { "line-color": PALETTE.core, "line-width": z(st.coreWidth * 0.5, st.coreWidth * 0.8), "line-opacity": 0,
                "line-opacity-transition": FADE } }, "line-opacity", 0.9],
  ];
  return { specs: L.map((x) => x[0]), opacity: L.map(([s, p, v]) => [s.id, p, v]) };
}

/**
 * Deux jeux de sources/couches alternés : la nouvelle image apparaît en fondu pendant que l'ancienne s'efface.
 * `before` : id de couche sous laquelle insérer (les étiquettes du fond de carte par défaut).
 */
export function createFader(scene: Scene, prefix: string, st: FrontStyle, before?: string) {
  let active: "a" | "b" | null = null;
  scene.addImage("hatch", hatchPattern(), 2);
  const sets ={ a: frontLayerSpecs(`${prefix}-a`, `${prefix}-a`, st), b: frontLayerSpecs(`${prefix}-b`, `${prefix}-b`, st) };
  const reveal = (slot: "a" | "b", on: boolean) => sets[slot].opacity.forEach(([id, p, v]) => scene.setPaint(id, p, on ? v : 0));
  return {
    show(fc: GeoJSON.FeatureCollection) {
      const next = active === "a" ? "b" : "a";
      scene.setSource(`${prefix}-${next}`, fc);
      scene.addLayers(sets[next].specs, before);
      reveal(next, true);
      if (active) reveal(active, false);
      active = next;
    },
    layerIds: () => [...sets.a.specs, ...sets.b.specs].map((s) => s.id),
    clear() {
      scene.removeLayers([...sets.a.specs, ...sets.b.specs].map((s) => s.id));
      active = null;
    },
  };
}

/** Motif hachuré de la zone contestée (diagonales ambre sur transparent), sans canvas. */
export function hatchPattern(size = 16, color: [number, number, number] = [217, 180, 106]): ImageData {
  const data = new Uint8ClampedArray(size * size * 4);
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      const d = (x + y) % (size / 2);
      const a = d < 1.6 ? 200 : d < 2.4 ? 90 : 0;
      const i = (y * size + x) * 4;
      data.set([...color, a], i);
    }
  }
  return { width: size, height: size, data, colorSpace: "srgb" } as ImageData;
}

/** Surface approchée (km²) d'un MultiPolygon en degrés : formule du lacet, corrigée de la latitude. */
export function areaKm2(mp: MP | undefined): number {
  let total = 0;
  for (const poly of mp ?? []) {
    poly.forEach((ring, ri) => {
      let a = 0;
      const lat0 = ring.reduce((s, p) => s + p[1], 0) / ring.length;
      const kx = 111.32 * Math.cos((lat0 * Math.PI) / 180);
      for (let i = 0; i < ring.length - 1; i++) {
        a += ring[i][0] * kx * ring[i + 1][1] * 110.57 - ring[i + 1][0] * kx * ring[i][1] * 110.57;
      }
      total += (ri === 0 ? 1 : -1) * Math.abs(a / 2);
    });
  }
  return total;
}
