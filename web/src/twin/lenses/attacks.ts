/**
 * Couche « Directions d'attaque » : flèches de DeepStateMap (pipeline : front/attack_directions), symboles MapLibre
 * orientés par leur cap sur le terrain, au jour de l'image du front affichée. Vue d'ensemble et mode bataille.
 */
import type { LayerSpecification } from "maplibre-gl";
import { loadJSON } from "../../data";
import { declaredByLabel, escapeHtml, fmtDate } from "../../labels";
import { frameAt } from "../frames";
import { isOn } from "../toggles";
import type { TwinState } from "../state";
import type { Lens, LensContext } from "./types";

export const ATTACKS = "attaques";
export const ARROW_LABEL = "Direction d'attaque russe (DeepStateMap)";
export interface Arrow { lon: number; lat: number; icon: number; bearing: number; style?: string | null; toward: "ukrainian_held" | "occupied" }
export interface ArrowFile { date: string; source: { name: string; url: string }; declared_by: string; arrows: Arrow[] }
export interface ArrowIndex { updated: string; days: string[] }

/**
 * Cap d'une icône DeepState `arrow_N` (1 ≤ N ≤ 16) : la même flèche tournée par pas de 22,5° dans le sens horaire,
 * arrow_4 vers l'est, arrow_8 vers le sud, arrow_12 vers l'ouest, arrow_16 vers le nord. null si inconnue.
 */
export function arrowBearing(icon: number): number | null {
  return Number.isInteger(icon) && icon >= 1 && icon <= 16 ? (icon * 22.5) % 360 : null;
}

/** Jour des flèches : celui de l'image du front montrée à `t` (même carte que la ligne de front). */
export function arrowDay(days: string[], frameDates: string[], t: string): string | null {
  if (!frameDates.length) return frameAt(days, t);
  const fd = frameAt(frameDates, t);
  return fd ? frameAt(days, fd) : null;
}

export function arrowFeatures(file: ArrowFile | null): GeoJSON.FeatureCollection {
  return { type: "FeatureCollection", features: (file?.arrows ?? []).map((a) => ({
    type: "Feature", geometry: { type: "Point", coordinates: [a.lon, a.lat] },
    properties: { rotate: arrowBearing(a.icon) ?? a.bearing, toward: a.toward },
  })) };
}

/** Flèche pointant vers le nord (rotation appliquée par la couche), rouge à liseré sombre, lisible sur l'image. */
export const ARROW_SVG = `<svg xmlns="http://www.w3.org/2000/svg" width="48" height="48" viewBox="0 0 48 48">
  <path d="M24 3 L42 23 L30.5 23 L30.5 45 L17.5 45 L17.5 23 L6 23 Z" fill="none" stroke="#12060a" stroke-opacity=".7"
        stroke-width="5" stroke-linejoin="round"/>
  <path d="M24 3 L42 23 L30.5 23 L30.5 45 L17.5 45 L17.5 23 L6 23 Z" fill="#ff2d1a" stroke="#fff4ef"
        stroke-width="2.2" stroke-linejoin="round"/></svg>`;
export const ARROW_IMAGE = "attack-arrow";
export const ARROW_LAYER = "attack-arrows";

export const ARROW_LAYERS: LayerSpecification[] = [
  { id: ARROW_LAYER, type: "symbol", source: ARROW_LAYER,
    layout: {
      "icon-image": ARROW_IMAGE, "icon-rotate": ["get", "rotate"], "icon-rotation-alignment": "map",
      "icon-pitch-alignment": "map", "icon-anchor": "center", "icon-allow-overlap": true, "icon-ignore-placement": true,
      "icon-size": ["interpolate", ["linear"], ["zoom"], 5, 0.55, 7, 0.7, 10, 0.95, 14, 1.3],
    },
    paint: { "icon-opacity": ["match", ["get", "toward"], "occupied", 0.65, 0.95] } },
];
/** Au-dessus des noms de villes (premier niveau d'étiquettes) : les flèches ne s'effacent pas sous le front. */
export const ARROW_BEFORE = "lbl-places-abroad";

async function rasterize(svg: string, px = 96): Promise<ImageData | null> {
  const img = new Image();
  img.src = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;
  try { await img.decode(); } catch { return null; }
  const c = document.createElement("canvas");
  c.width = c.height = px;
  const g = c.getContext("2d");
  if (!g) return null;
  g.drawImage(img, 0, 0, px, px);
  return g.getImageData(0, 0, px, px);
}

export function arrowTip(file: ArrowFile, toward: string): string {
  const what = toward === "occupied"
    ? "Flèche orientée vers le territoire occupé (contre-attaque ou tracé ambigu)"
    : ARROW_LABEL;
  return `<b>${escapeHtml(what)}</b><br><span class="muted">Carte du ${escapeHtml(fmtDate(file.date))} · ${escapeHtml(file.source.name)}, ${escapeHtml(declaredByLabel(file.declared_by))}</span>`;
}

export function legendSlot(file: ArrowFile | null): string {
  const icon = `<svg class="lg-arrow" viewBox="0 0 48 48" aria-hidden="true">${ARROW_SVG.replace(/^<svg[^>]*>|<\/svg>$/g, "")}</svg>`;
  return `<div class="lg-row">${icon}${escapeHtml(ARROW_LABEL)}</div>
    <div>${file ? `${file.arrows.length} flèche${file.arrows.length > 1 ? "s" : ""} · carte du ${escapeHtml(fmtDate(file.date))} · source indépendante`
      : "Pas de flèches à cette date"}</div>`;
}

export function createAttacksLens(): Lens {
  let ctx: LensContext | null = null;
  let index: ArrowIndex | null = null;
  let frameDates: string[] = [];
  let shown: string | null | undefined;
  let file: ArrowFile | null = null;
  let token = 0;
  let iconReady: Promise<void> | null = null;
  const offs: (() => void)[] = [];
  const cache = new Map<string, Promise<ArrowFile | null>>();
  const load = (day: string) => {
    if (!cache.has(day)) cache.set(day, loadJSON<ArrowFile>(`front/attack_directions/${day}.json`).catch(() => null));
    return cache.get(day)!;
  };

  const hide = () => {
    shown = undefined;
    file = null;
    ctx?.scene.removeLayers([ARROW_LAYER]);
    if (ctx) ctx.ui.slot(ATTACKS, "legend").innerHTML = "";
  };
  const render = async (s: TwinState) => {
    if (!ctx) return;
    const my = ++token;
    if (!isOn(s, ATTACKS)) { hide(); return; }
    const c = ctx;
    if (!index) {
      const [idx, fi] = await Promise.all([loadJSON<ArrowIndex>("front/attack_directions/index.json").catch(() => null), c.frames.index()]);
      index = idx;
      frameDates = fi?.dates ?? [];
    }
    iconReady ??= rasterize(ARROW_SVG).then((data) => { if (data) c.scene.addImage(ARROW_IMAGE, data, 2); });
    const day = index ? arrowDay(index.days, frameDates, s.t) : null;
    const f = day ? await load(day) : null;
    await iconReady;
    if (my !== token || !ctx) return;
    file = f;
    if (shown !== day) {
      shown = day;
      c.scene.setSource(ARROW_LAYER, arrowFeatures(f));
    }
    c.scene.addLayers(ARROW_LAYERS, ARROW_BEFORE);
    c.ui.slot(ATTACKS, "legend").innerHTML = legendSlot(f);
  };
  return {
    id: "couche",
    label: "Directions d'attaque",
    async activate(c) {
      ctx = c;
      offs.push(
        c.scene.onLayer("mousemove", ARROW_LAYER, (e) => {
          const p = e.lngLat ? c.scene.project([e.lngLat.lng, e.lngLat.lat]) : null;
          const toward = String(e.features?.[0]?.properties.toward ?? "");
          c.ui.tip(file && toward ? arrowTip(file, toward) : null, p ?? undefined);
        }),
        c.scene.onLayer("mouseleave", ARROW_LAYER, () => c.ui.tip(null)),
      );
      await render(c.store.get());
    },
    async update(s, prev) {
      if (s.t !== prev.t || s.battle !== prev.battle || isOn(s, ATTACKS) !== isOn(prev, ATTACKS)) await render(s);
    },
    deactivate() {
      token++;
      hide();
      offs.splice(0).forEach((f) => f());
      ctx = null;
    },
  };
}
