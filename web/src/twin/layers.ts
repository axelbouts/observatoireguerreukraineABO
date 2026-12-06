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
  /** Teinte du territoire occupé : rouge sombre, presque invisible à faible opacité sur l'image. */
  veil: "#9a2418",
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

export interface FrontStyle { occupied: number; inner: number; glowWidth: number; coreWidth: number; changes: number }
/**
 * Vue d'ensemble : traits plus fins ; bataille : la ligne et les changements de la semaine dominent.
 * Le territoire occupé n'est qu'une teinte à peine perceptible (l'image satellite doit rester lisible) ; près de la
 * ligne, une bande large et floue du côté occupé (`inner`) donne un dégradé qui s'estompe vers l'intérieur.
 */
export const OVERVIEW_STYLE: FrontStyle = { occupied: 0.05, inner: 0.22, glowWidth: 9, coreWidth: 1.6, changes: 0.4 };
export const BATTLE_STYLE: FrontStyle = { occupied: 0.06, inner: 0.2, glowWidth: 16, coreWidth: 2.6, changes: 0.38 };

/** Spécifications d'un jeu (A ou B) ; opacités à 0 : `fader` les révèle en fondu. */
export function frontLayerSpecs(prefix: string, source: string, st: FrontStyle): { specs: LayerSpecification[]; opacity: [string, string, number][] } {
  const z = (lo: number, hi: number) => ["interpolate", ["linear"], ["zoom"], 5, lo, 12, hi] as unknown as number;
  const L: [LayerSpecification, string, number][] = [
    [{ id: `${prefix}-occupied`, type: "fill", source, filter: is("occupied"),
       paint: { "fill-color": PALETTE.veil, "fill-opacity": 0, "fill-opacity-transition": FADE, "fill-antialias": false } },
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
    // dégradé côté occupé : la ligne est orientée par le pipeline (territoire occupé à gauche) ; un décalage
    // négatif d'une demi-largeur place la bande entièrement à gauche, le flou l'estompe vers l'intérieur
    [{ id: `${prefix}-front-inner`, type: "line", source, filter: is("front"),
       layout: { "line-join": "round", "line-cap": "butt" },
       paint: { "line-color": PALETTE.ru, "line-width": z(st.glowWidth * 2.2, st.glowWidth * 4),
                "line-offset": z(-st.glowWidth * 1.1, -st.glowWidth * 2), "line-blur": z(st.glowWidth * 1.6, st.glowWidth * 3),
                "line-opacity": 0, "line-opacity-transition": FADE } }, "line-opacity", st.inner],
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

/** Cercle (anneau GeoJSON fermé) de rayon `km` autour de `c`, approximation plane suffisante à cette échelle. */
function circleRing(c: [number, number], km: number, n = 72): number[][] {
  const kx = 111.32 * Math.cos((c[1] * Math.PI) / 180);
  const pts = Array.from({ length: n }, (_, i) => {
    const a = (2 * Math.PI * i) / n;
    return [c[0] + (km * Math.cos(a)) / kx, c[1] + (km * Math.sin(a)) / 110.57];
  });
  return [...pts, pts[0]];
}

/**
 * Vignette du mode bataille : les données sont découpées à un cercle (`clipKm`) ; sans elle, le voile et la zone
 * contestée s'arrêteraient net sur un arc. Des anneaux disjoints de plus en plus sombres, de `inner`×R au bord,
 * puis un voile uniforme au-delà, estompent ce bord et concentrent le regard sur la zone suivie.
 */
export function vignetteFeatures(center: [number, number], clipKm: number, steps = 7, inner = 0.55, max = 0.5): GeoJSON.FeatureCollection {
  const features: GeoJSON.Feature[] = [];
  const r = (i: number) => clipKm * (inner + ((1 - inner) * i) / steps);
  for (let i = 0; i < steps; i++) {
    const o = Math.round(max * ((i + 0.5) / steps) ** 1.6 * 1000) / 1000;
    features.push({ type: "Feature", properties: { o },
      geometry: { type: "Polygon", coordinates: [circleRing(center, r(i + 1)), circleRing(center, r(i)).reverse()] } });
  }
  features.push({ type: "Feature", properties: { o: max },
    geometry: { type: "Polygon", coordinates: [circleRing(center, clipKm * 8), circleRing(center, clipKm).reverse()] } });
  return { type: "FeatureCollection", features };
}

export const VIGNETTE_LAYER: LayerSpecification = {
  id: "battle-vignette", type: "fill", source: "battle-vignette",
  paint: { "fill-color": PALETTE.ink, "fill-opacity": ["get", "o"], "fill-antialias": false },
};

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
