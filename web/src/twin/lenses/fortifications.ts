/**
 * Couche « Fortifications russes » : lignes de défense cartographiées par DeepStateMap (tranchées, fossés antichars,
 * dents de dragon… confondus dans le vecteur), colorées par profondeur depuis la ligne de contact.
 *
 * Le pipeline ne garde que ce qui est en territoire occupé ou en Russie (règle de sécurité : jamais de positions
 * ukrainiennes) et classe chaque morceau : première ligne (< 5 km), deuxième ligne (5–25 km), arrière (> 25 km).
 * Fichier chargé seulement quand la couche est allumée (`layers=fort` dans l'adresse).
 * En mode bataille, à partir du zoom 12, les tuiles détaillées de DeepStateMap (typées, à jour) s'ajoutent.
 */
import type { LayerSpecification } from "maplibre-gl";
import { loadJSON } from "../../data";
import { escapeHtml, fmt, fmtDate } from "../../labels";
import type { RasterSourceSpec } from "../scene";
import type { TwinState } from "../state";
import type { Lens, LensContext } from "./types";
import "../fortifications.css";

export const FORT_LAYER = "fort";
export const BANDS = ["first", "second", "rear"] as const;
export type Band = (typeof BANDS)[number];
type Km = Record<Band | "total", number>;
type ML = number[][][];

export interface FortificationsFile {
  updated: string; front_date: string;
  source: { name: string; url: string; declared_by: string };
  lines: Record<Band, { type: "MultiLineString"; coordinates: ML }>;
  stats: { km: Km; sectors: Record<string, Km> };
}
export interface FortificationsHistory { points: { date: string; source_sha256: string; km: Km }[] }

export const BAND_LABEL: Record<Band, string> = { first: "Première ligne", second: "Deuxième ligne", rear: "Arrière" };
export const BAND_RANGE: Record<Band, string> = { first: "&lt; 5 km du front", second: "5–25 km", rear: "&gt; 25 km" };
/** Lisibles sur l'image satellite : ambre vif devant, orange au milieu, brun clair en retrait (liseré sombre dessous). */
export const BAND_COLOR: Record<Band, string> = { first: "#ffd23f", second: "#ff8a1f", rear: "#c9935f" };
const BAND_OPACITY: Record<Band, number> = { first: 1, second: 0.95, rear: 0.8 };
const BAND_WIDTH: Record<Band, number> = { first: 1.25, second: 1, rear: 0.8 };

/** Légende du tracé détaillé de DeepStateMap (couleurs et libellés repris de son propre site, `defenceStructures`). */
export const DS_TYPES: { color: string; label: string }[] = [
  { color: "#FF5601", label: "Tranchées" },
  { color: "#FFFF00", label: "Fossés (antichars)" },
  { color: "#56FFFF", label: "Dents de dragon" },
  { color: "#FF56FE", label: "Caponnières" },
  { color: "#000000", label: "Autres" },
];
export const DETAIL_MINZOOM = 12;
export const DS_DETAIL: RasterSourceSpec = {
  tiles: ["https://st2.deepstatemap.live/trenches/{z}/{x}/{y}.webp"], tileSize: 256, minzoom: 5, maxzoom: 14,
  bounds: [22.10166, 44.02738, 40.25842, 52.42326], attribution: "Fortifications : DeepStateMap",
};
const SRC = "fort";
const DETAIL_SRC = "fort-detail";
export const DECLARER = "DeepStateMap (source indépendante)";

/** Ajoute ou retire une couche de la liste de l'adresse (ordre conservé, sans doublon). */
export function toggleLayer(layers: string[], id: string, on: boolean): string[] {
  const rest = layers.filter((x) => x !== id);
  return on ? [...rest, id] : rest;
}

/** Une entité par bande (propriété `band`), arrière d'abord pour que la première ligne soit dessinée par-dessus. */
export function fortFeatures(f: Pick<FortificationsFile, "lines"> | null): GeoJSON.FeatureCollection {
  return { type: "FeatureCollection", features: f ? [...BANDS].reverse().filter((b) => f.lines[b]?.coordinates.length)
    .map((b) => ({ type: "Feature", properties: { band: b }, geometry: f.lines[b] })) : [] };
}

const byBand = (m: Record<Band, number | string>) =>
  ["match", ["get", "band"], "first", m.first, "second", m.second, m.rear] as unknown as number;
/** Épaisseurs (px) par zoom ; MapLibre exige `["zoom"]` en tête d'expression : la bande module chaque palier. */
export const WIDTH_STOPS: [number, number][] = [[5, 1.4], [8, 2], [12, 3], [15, 4.5]];
const CASING_PAD = 1.6;
const zoomWidth = (f: (w: number) => unknown) =>
  ["interpolate", ["linear"], ["zoom"], ...WIDTH_STOPS.flatMap(([z, w]) => [z, f(w)])] as unknown as number;

export function fortLayerSpecs(): LayerSpecification[] {
  return [
    { id: "fort-casing", type: "line", source: SRC, layout: { "line-join": "round", "line-cap": "round" },
      paint: { "line-color": "#120c06", "line-opacity": ["interpolate", ["linear"], ["zoom"], 5, 0.55, 10, 0.75] as unknown as number,
               "line-width": zoomWidth((w) => ["+", ["*", byBand(BAND_WIDTH), w], CASING_PAD]) } },
    { id: "fort-line", type: "line", source: SRC, layout: { "line-join": "round", "line-cap": "round" },
      paint: { "line-color": byBand(BAND_COLOR) as unknown as string, "line-opacity": byBand(BAND_OPACITY),
               "line-width": zoomWidth((w) => ["*", byBand(BAND_WIDTH), w]) } },
  ];
}

export const DETAIL_LAYER: LayerSpecification = {
  id: "fort-detail", type: "raster", source: DETAIL_SRC, minzoom: DETAIL_MINZOOM,
  paint: { "raster-opacity": 0.8, "raster-fade-duration": 200 },
};

/** Variation entre les deux derniers relevés de l'historique (null s'il n'y en a qu'un). */
export function recentChange(h: FortificationsHistory | null): { from: string; to: string; delta: Km } | null {
  const pts = h?.points ?? [];
  if (pts.length < 2) return null;
  const [a, b] = pts.slice(-2);
  const delta = Object.fromEntries((["first", "second", "rear", "total"] as const)
    .map((k) => [k, Math.round((b.km[k] - a.km[k]) * 10) / 10])) as Km;
  return { from: a.date, to: b.date, delta };
}

const swatch = (c: string) => `<i class="lg-fort" style="background:${c}"></i>`;
const signed = (n: number) => `${n > 0 ? "+" : n < 0 ? "−" : "±"}${fmt(Math.abs(n))}`;

/** Bouton de la couche et, allumée, légende des bandes (et des types du tracé détaillé s'il est affiché). */
export function legendHtml(on: boolean, detail: boolean, loaded: boolean): string {
  const btn = `<button type="button" class="tw-layer-toggle${on ? " on" : ""}" data-layer="${FORT_LAYER}" aria-pressed="${on}">
    <span class="tw-switch" aria-hidden="true"></span>Fortifications russes</button>`;
  if (!on) return btn;
  const bands = `<ul class="tw-fort-bands">${BANDS.map((b) => `<li>${swatch(BAND_COLOR[b])}${BAND_LABEL[b]} <span class="muted">${BAND_RANGE[b]}</span></li>`).join("")}</ul>`;
  const types = detail ? `<p class="tw-fort-sub">Tracé détaillé (zoom ≥ ${DETAIL_MINZOOM}) :</p><ul class="tw-fort-types">${DS_TYPES
    .map((t) => `<li>${swatch(t.color)}${t.label}</li>`).join("")}</ul>` : "";
  return `${btn}${loaded ? bands : `<p class="tw-fort-sub">Chargement…</p>`}${types}<p>Fortifications : ${DECLARER}</p>`;
}

/** Bloc du tiroir : km par bande, par secteur, et évolution depuis le relevé précédent. */
export function drawerHtml(f: FortificationsFile, h: FortificationsHistory | null): string {
  const k = f.stats.km;
  const sectors = Object.entries(f.stats.sectors).filter(([, v]) => v.total > 0).sort((a, b) => b[1].total - a[1].total);
  const ch = recentChange(h);
  const first = h?.points[0]?.date;
  return `
    <h3>Fortifications russes <span class="muted">(km de lignes)</span></h3>
    <table class="tw-table"><tbody>${BANDS.map((b) => `<tr><td>${swatch(BAND_COLOR[b])} ${BAND_LABEL[b]} <span class="muted">${BAND_RANGE[b]}</span></td>
      <td class="num">${fmt(Math.round(k[b]))} km</td></tr>`).join("")}
      <tr><td><b>Total</b></td><td class="num"><b>${fmt(Math.round(k.total))} km</b></td></tr></tbody></table>
    ${sectors.length ? `<table class="tw-table tw-fort-sectors"><tbody>${sectors.map(([n, v]) =>
      `<tr><td>${escapeHtml(n)}</td><td class="num">${fmt(Math.round(v.total))} km <span class="muted">dont ${fmt(Math.round(v.first))} en 1re ligne</span></td></tr>`).join("")}</tbody></table>` : ""}
    <p class="src">${ch ? `Depuis le ${fmtDate(ch.from)} : ${signed(ch.delta.total)} km (1re ligne ${signed(ch.delta.first)}, 2e ${signed(ch.delta.second)}, arrière ${signed(ch.delta.rear)}).`
      : first ? `Premier relevé le ${fmtDate(first)} : les nouvelles constructions apparaîtront aux prochaines mises à jour de la source.` : ""}</p>
    <p class="src">Tracé ${DECLARER}, déclarant : indépendant. Profondeur mesurée par l'Observatoire depuis la ligne de contact au ${fmtDate(f.front_date)}.
      Seules les fortifications en territoire occupé ou en Russie sont affichées. Vecteur non typé et non exhaustif.</p>`;
}

export function createFortificationsLens(): Lens {
  let ctx: LensContext | null = null;
  let data: FortificationsFile | null = null;
  let history: FortificationsHistory | null = null;
  let loading: Promise<void> | null = null;
  let shown = false;
  let detail = false;

  const isOn = (s: TwinState) => s.layers.includes(FORT_LAYER);
  const onClick = (e: Event) => {
    const b = (e.target as HTMLElement).closest<HTMLElement>(`[data-layer="${FORT_LAYER}"]`);
    if (b && ctx) { const s = ctx.store.get(); ctx.store.set({ layers: toggleLayer(s.layers, FORT_LAYER, !isOn(s)) }); }
  };
  const load = () => loading ??= Promise.all([
    loadJSON<FortificationsFile>("front/fortifications.json").catch(() => null),
    loadJSON<FortificationsHistory>("front/fortifications_history.json").catch(() => null),
  ]).then(([f, h]) => { data = f; history = h; });

  const render = async (s: TwinState) => {
    if (!ctx) return;
    const { scene, ui } = ctx;
    const on = isOn(s);
    const wantDetail = on && !!s.battle;
    ui.legendExtra.innerHTML = legendHtml(on, wantDetail, !!data);
    if (!on) {
      if (shown) scene.removeLayers(fortLayerSpecs().map((l) => l.id));
      if (detail) scene.removeLayers([DETAIL_LAYER.id]);
      shown = detail = false;
      ui.drawerExtra.innerHTML = "";
      return;
    }
    await load();
    if (!ctx || !isOn(ctx.store.get())) return;
    if (!shown && data) {
      scene.setSource(SRC, fortFeatures(data));
      scene.addLayers(fortLayerSpecs());
      shown = true;
    }
    if (wantDetail && !detail) {
      scene.addRasterSource(DETAIL_SRC, DS_DETAIL);
      scene.addLayers([DETAIL_LAYER]);
    } else if (!wantDetail && detail) scene.removeLayers([DETAIL_LAYER.id]);
    detail = wantDetail;
    // le tracé détaillé (typé, à jour) prend le relais de près : le vecteur par bande s'efface à moitié
    scene.setPaint("fort-line", "line-opacity", detail
      ? ["step", ["zoom"], byBand(BAND_OPACITY), DETAIL_MINZOOM, 0.4] : byBand(BAND_OPACITY));
    ui.legendExtra.innerHTML = legendHtml(true, detail, !!data);
    ui.drawerExtra.innerHTML = data ? drawerHtml(data, history) : `<h3>Fortifications russes</h3><p class="src">Données indisponibles.</p>`;
  };

  return {
    id: "fortifications",
    label: "Fortifications russes",
    async activate(c) {
      ctx = c;
      c.ui.legendExtra.addEventListener("click", onClick);
      await render(c.store.get());
    },
    async update(s, prev) {
      if (isOn(s) !== isOn(prev) || s.battle !== prev.battle) await render(s);
    },
    deactivate() {
      ctx?.ui.legendExtra.removeEventListener("click", onClick);
      ctx?.scene.removeLayers([...fortLayerSpecs().map((l) => l.id), DETAIL_LAYER.id]);
      ctx = null;
      shown = detail = false;
    },
  };
}
