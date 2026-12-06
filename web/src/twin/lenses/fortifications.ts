/**
 * Couche « Fortifications russes » : lignes de défense cartographiées par DeepStateMap.
 *
 * Seules les lignes vectorisées par le pipeline sont dessinées, à tous les zooms et dans tous les modes : tirées des
 * tuiles à jour de DeepStateMap puis passées au filtre de sécurité (rien en territoire tenu par l'Ukraine). Les tuiles
 * raster elles-mêmes ne sont jamais affichées : elles ne peuvent pas être filtrées. Précision ≈ 13 m (pixel du zoom 12).
 * Si le tracé est lourd, le fichier principal ne porte qu'une vue d'ensemble allégée (zoom de carte < `detail.min_zoom`) ;
 * au-delà, les cellules de détail (`front/fortifications/<x>-<y>.json`) proches de la vue sont chargées à la demande.
 * Couleurs typées de DeepStateMap (orange tranchées, jaune fossés antichars, cyan dents de dragon, magenta
 * caponnières, noir autres) ; option « Profondeur depuis le front » (`layers=fort,fortd`) : couleur par bande —
 * première ligne (< 5 km), deuxième ligne (5–25 km), arrière (> 25 km).
 * Le fichier (lignes, statistiques, date du tracé) n'est chargé que quand la couche est allumée.
 */
import type { LayerSpecification } from "maplibre-gl";
import { loadJSON } from "../../data";
import { escapeHtml, fmt, fmtDate } from "../../labels";
import type { TwinState } from "../state";
import type { Lens, LensContext } from "./types";
import "../fortifications.css";

export const FORT_LAYER = "fort";
export const DEPTH_LAYER = "fortd";
export const BANDS = ["first", "second", "rear"] as const;
export type Band = (typeof BANDS)[number];
export const TYPES = ["trenches", "ditches", "teeth", "caponiers", "other", "untyped"] as const;
export type FortType = (typeof TYPES)[number];
type Km = Record<Band | "total", number>;
type ML = number[][][];

export interface FortificationsFile {
  updated: string; front_date: string;
  source: { name: string; url: string; declared_by: string };
  method: "tiles" | "vector-2024";
  /** Dernière modification du tracé (en-tête Last-Modified des tuiles) ou date du vecteur de secours. */
  source_date: string;
  tiles: { zoom: number; count: number; missing: number; fetched: string; last_modified: string | null; index_count?: number } | null;
  types: FortType[];
  /** Tracé complet, ou vue d'ensemble allégée si `detail` est présent. */
  lines: BandLines;
  /** Détail par cellule (tuile web Mercator du zoom `cell_zoom`), chargé à partir du zoom de carte `min_zoom`. */
  detail?: FortDetail | null;
  stats: { km: Km; by_type: Partial<Record<FortType, Km>>; sectors: Record<string, Km & { by_type?: Partial<Record<FortType, number>> }> };
}
export type BandLines = Record<Band, Partial<Record<FortType, ML>>>;
export interface FortDetail { min_zoom: number; cell_zoom: number; cells: { id: string; bbox: [number, number, number, number] }[] }
export interface FortCellFile { updated: string; cell: string; lines: BandLines }
export interface FortificationsHistory {
  points: { date: string; source_sha256: string; km: Km; method?: string; zoom?: number; by_type?: Partial<Record<FortType, number>> }[];
}

export const BAND_LABEL: Record<Band, string> = { first: "Première ligne", second: "Deuxième ligne", rear: "Arrière" };
export const BAND_SHORT: Record<Band, string> = { first: "1re ligne", second: "2e ligne", rear: "Arrière" };
export const BAND_RANGE: Record<Band, string> = { first: "&lt; 5 km du front", second: "5–25 km", rear: "&gt; 25 km" };
/** Lisibles sur l'image satellite : rouge vif devant, orange au milieu, beige en retrait (liseré sombre dessous). */
export const BAND_COLOR: Record<Band, string> = { first: "#ff3b30", second: "#ff9f1a", rear: "#f2d49b" };
const BAND_OPACITY: Record<Band, number> = { first: 1, second: 0.95, rear: 0.85 };
const BAND_WIDTH: Record<Band, number> = { first: 1.25, second: 1, rear: 0.85 };

/** Légende du tracé de DeepStateMap (couleurs et libellés repris de son propre site, `defenceStructures`). */
export const DS_TYPES: { id: FortType; color: string; label: string }[] = [
  { id: "trenches", color: "#FF5601", label: "Tranchées" },
  { id: "ditches", color: "#FFFF00", label: "Fossés (antichars)" },
  { id: "teeth", color: "#56FFFF", label: "Dents de dragon" },
  { id: "caponiers", color: "#FF56FE", label: "Caponnières" },
  { id: "other", color: "#000000", label: "Autres" },
];
const TYPE_LABEL: Record<FortType, string> = {
  ...Object.fromEntries(DS_TYPES.map((t) => [t.id, t.label])) as Record<FortType, string>, untyped: "Non typé (2024)",
};
const SRC = "fort";
const DETAIL_SRC = "fort-d";
/** Taille du pixel (m, vers 48° N) selon le zoom des tuiles lues. */
const PIXEL_M: Record<number, number> = { 10: 50, 11: 25, 12: 13 };
export const precisionM = (zoom: number | undefined) => PIXEL_M[zoom ?? 10] ?? 50;
export const DECLARER = "DeepStateMap (source indépendante)";

/** Ajoute ou retire une couche de la liste de l'adresse (ordre conservé, sans doublon). */
export function toggleLayer(layers: string[], id: string, on: boolean): string[] {
  const rest = layers.filter((x) => x !== id);
  return on ? [...rest, id] : rest;
}

/** Une entité par bande et par type (propriétés `band`, `type`), arrière d'abord : la première ligne est dessinée par-dessus. */
export function fortFeatures(f: Pick<FortificationsFile, "lines"> | null): GeoJSON.FeatureCollection {
  return detailFeatures(f ? [f.lines] : []);
}

/** Entités de plusieurs tracés (cellules de détail), même ordre : arrière d'abord. */
export function detailFeatures(parts: BandLines[]): GeoJSON.FeatureCollection {
  const features: GeoJSON.Feature[] = [];
  for (const band of [...BANDS].reverse()) {
    for (const lines of parts) {
      for (const [type, coordinates] of Object.entries(lines[band] ?? {})) {
        if (coordinates?.length) features.push({ type: "Feature", properties: { band, type }, geometry: { type: "MultiLineString", coordinates } });
      }
    }
  }
  return { type: "FeatureCollection", features };
}

/** Marge de la vue (pixels de part et d'autre du centre) : large, la caméra peut être inclinée. */
const VIEW_HALF_PX = 1600;
/** Cellules de détail utiles pour une caméra : aucune sous `min_zoom`, sinon celles qui touchent la vue (avec marge). */
export function cellsInView(d: FortDetail | null | undefined, cam: { lon: number; lat: number; zoom: number }): string[] {
  if (!d || cam.zoom < d.min_zoom) return [];
  const dLon = (360 / (512 * 2 ** cam.zoom)) * VIEW_HALF_PX;
  const dLat = dLon * Math.cos((cam.lat * Math.PI) / 180);
  const [w, s, e, n] = [cam.lon - dLon, cam.lat - dLat, cam.lon + dLon, cam.lat + dLat];
  return d.cells.filter(({ bbox: [x0, y0, x1, y1] }) => x0 <= e && x1 >= w && y0 <= n && y1 >= s).map((c) => c.id);
}

const byBand = (m: Record<Band, number | string>) =>
  ["match", ["get", "band"], "first", m.first, "second", m.second, m.rear] as unknown as number;
const byType = () => ["match", ["get", "type"], ...DS_TYPES.flatMap((t) => [t.id, t.color]), "#c9935f"] as unknown as string;
/** Couleur des lignes : par type (défaut, palette de DeepStateMap) ou par bande de profondeur (option). */
export const lineColor = (depth: boolean): string => (depth ? (byBand(BAND_COLOR) as unknown as string) : byType());
export const lineOpacity = (depth: boolean): number => (depth ? byBand(BAND_OPACITY) : 1);
/** Épaisseurs (px) par zoom ; MapLibre exige `["zoom"]` en tête d'expression : la bande module chaque palier. */
export const WIDTH_STOPS: [number, number][] = [[4, 1.6], [6, 2.2], [8, 2.8], [10, 3.2], [12, 3.8], [14, 4.6]];
const CASING_PAD = 1.6;
const zoomWidth = (f: (w: number) => unknown) =>
  ["interpolate", ["linear"], ["zoom"], ...WIDTH_STOPS.flatMap(([z, w]) => [z, f(w)])] as unknown as number;

/**
 * Lignes vectorisées et filtrées sur un liseré sombre (clair sous les « autres », noirs). Sans `detail`, à tous les
 * zooms ; avec, la vue d'ensemble s'arrête à `split` et les couches de détail (`fort-d-*`) prennent le relais.
 */
export function fortLayerSpecs(depth = false, split?: number): LayerSpecification[] {
  const pair = (prefix: string, source: string, zoom: { minzoom?: number; maxzoom?: number }): LayerSpecification[] => [
    { id: `${prefix}-casing`, type: "line", source, ...zoom, layout: { "line-join": "round", "line-cap": "round" },
      paint: { "line-color": ["match", ["get", "type"], "other", "#e6e6e6", "#120c06"] as unknown as string, "line-opacity": 0.7,
               "line-width": zoomWidth((w) => ["+", ["*", byBand(BAND_WIDTH), w], CASING_PAD]) } },
    { id: `${prefix}-line`, type: "line", source, ...zoom, layout: { "line-join": "round", "line-cap": "round" },
      paint: { "line-color": lineColor(depth), "line-opacity": lineOpacity(depth),
               "line-width": zoomWidth((w) => ["*", byBand(BAND_WIDTH), w]) } },
  ];
  if (split === undefined) return pair("fort", SRC, {});
  return [...pair("fort", SRC, { maxzoom: split }), ...pair("fort-d", DETAIL_SRC, { minzoom: split })];
}

const ALL_LAYERS = ["fort-casing", "fort-line", "fort-d-casing", "fort-d-line"];
const LINE_LAYERS = ["fort-line", "fort-d-line"];

/** Variation depuis le relevé précédent d'un autre tracé (empreinte différente, même méthode, même zoom) ; null sinon. */
export function recentChange(h: FortificationsHistory | null): { from: string; to: string; delta: Km } | null {
  const pts = h?.points ?? [];
  const b = pts.at(-1);
  if (!b) return null;
  const a = [...pts].reverse().find((p) => p.source_sha256 !== b.source_sha256 && (p.method ?? "vector-2024") === (b.method ?? "vector-2024")
    && (p.zoom ?? 10) === (b.zoom ?? 10));
  if (!a) return null;
  const delta = Object.fromEntries((["first", "second", "rear", "total"] as const)
    .map((k) => [k, Math.round((b.km[k] - a.km[k]) * 10) / 10])) as Km;
  return { from: a.date, to: b.date, delta };
}

const swatch = (c: string) => `<i class="lg-fort" style="background:${c}"></i>`;
const signed = (n: number) => `${n > 0 ? "+" : n < 0 ? "−" : "±"}${fmt(Math.abs(n))}`;

/** Ligne de date : celle du tracé (dernière modification des tuiles), sinon rien tant que le fichier n'est pas là. */
export function sourceLine(f: Pick<FortificationsFile, "method" | "source_date"> | null): string {
  if (!f) return `Tracé DeepStateMap (mis à jour chaque semaine)`;
  return f.method === "tiles" ? `Tracé DeepStateMap, mis à jour le ${fmtDate(f.source_date)}`
    : `Tracé DeepStateMap ; statistiques sur le relevé de ${fmtDate(f.source_date)} (tuiles indisponibles)`;
}

/** Bouton de la couche et, allumée : types (ou bandes avec l'option de profondeur), option, date du tracé. */
export function legendHtml(on: boolean, depth: boolean, f: Pick<FortificationsFile, "method" | "source_date" | "tiles"> | null): string {
  const btn = `<button type="button" class="tw-layer-toggle${on ? " on" : ""}" data-layer="${FORT_LAYER}" aria-pressed="${on}">
    <span class="tw-switch" aria-hidden="true"></span>Fortifications russes</button>`;
  if (!on) return btn;
  const types = `<ul class="tw-fort-types">${DS_TYPES.map((t) => `<li>${swatch(t.color)}${t.label}</li>`).join("")}</ul>`;
  const sub = `<button type="button" class="tw-layer-toggle tw-sub${depth ? " on" : ""}" data-layer="${DEPTH_LAYER}" aria-pressed="${depth}">
    <span class="tw-switch" aria-hidden="true"></span>Profondeur depuis le front</button>`;
  const bands = depth ? `<p class="tw-fort-sub">Couleur par bande :</p><ul class="tw-fort-bands">${BANDS
    .map((b) => `<li>${swatch(BAND_COLOR[b])}${BAND_LABEL[b]} <span class="muted">${BAND_RANGE[b]}</span></li>`).join("")}</ul>` : "";
  return `${btn}${depth ? "" : types}${sub}${bands}<p class="tw-fort-date">${sourceLine(f)} ; vectorisé et filtré par l'Observatoire
    (territoire occupé et Russie seulement, précision ≈ ${precisionM(f?.tiles?.zoom ?? 12)} m)</p><p>Fortifications : ${DECLARER}</p>`;
}

/** Bloc du tiroir : km par type × bande, par secteur, et évolution depuis le tracé précédent. */
export function drawerHtml(f: FortificationsFile, h: FortificationsHistory | null): string {
  const k = f.stats.km;
  const rows = f.types.filter((t) => (f.stats.by_type[t]?.total ?? 0) > 0);
  const color = (t: FortType) => DS_TYPES.find((d) => d.id === t)?.color ?? "#9aa4ad";
  const cell = (n: number) => `<td class="num">${fmt(Math.round(n))}</td>`;
  const sectors = Object.entries(f.stats.sectors).filter(([, v]) => v.total > 0).sort((a, b) => b[1].total - a[1].total);
  const ch = recentChange(h);
  const first = h?.points[0]?.date;
  const head = `<tr><th></th>${BANDS.map((b) => `<th class="num">${BAND_SHORT[b]}</th>`).join("")}<th class="num">Total</th></tr>`;
  const body = rows.map((t) => { const r = f.stats.by_type[t]!; return `<tr><td>${swatch(color(t))} ${TYPE_LABEL[t]}</td>${BANDS.map((b) => cell(r[b])).join("")}${cell(r.total)}</tr>`; }).join("");
  const total = `<tr><td><b>Total</b></td>${BANDS.map((b) => `<td class="num"><b>${fmt(Math.round(k[b]))}</b></td>`).join("")}<td class="num"><b>${fmt(Math.round(k.total))} km</b></td></tr>`;
  return `
    <h3>Fortifications russes <span class="muted">(km de lignes)</span></h3>
    <table class="tw-table tw-fort-matrix"><thead>${head}</thead><tbody>${body}${total}</tbody></table>
    <p class="src">Bandes : ${BANDS.map((b) => `${BAND_SHORT[b]} ${BAND_RANGE[b]}`).join(" · ")}.</p>
    ${sectors.length ? `<table class="tw-table tw-fort-sectors"><tbody>${sectors.map(([n, v]) =>
      `<tr><td>${escapeHtml(n)}</td><td class="num">${fmt(Math.round(v.total))} km <span class="muted">dont ${fmt(Math.round(v.first))} en 1re ligne</span></td></tr>`).join("")}</tbody></table>` : ""}
    <p class="src">${ch ? `Depuis le ${fmtDate(ch.from)} : ${signed(ch.delta.total)} km (1re ligne ${signed(ch.delta.first)}, 2e ${signed(ch.delta.second)}, arrière ${signed(ch.delta.rear)}).`
      : first ? `Premier relevé le ${fmtDate(first)} : les nouvelles constructions apparaîtront aux prochaines mises à jour de la source.` : ""}</p>
    <p class="src">${sourceLine(f)}. ${DECLARER}, déclarant : indépendant.
      ${f.method === "tiles" ? `Longueurs mesurées par l'Observatoire sur les tuiles du zoom ${f.tiles?.zoom ?? 10} (≈ ${precisionM(f.tiles?.zoom)} m par pixel), approximatives.` : ""}
      Profondeur depuis la ligne de contact au ${fmtDate(f.front_date)}. Seules les fortifications en territoire occupé ou en Russie sont comptées.</p>`;
}

export function createFortificationsLens(): Lens {
  let ctx: LensContext | null = null;
  let data: FortificationsFile | null = null;
  let history: FortificationsHistory | null = null;
  let loading: Promise<void> | null = null;
  let shown = false;
  let depthShown = false;
  /** Cellules de détail chargées (ou en cours), et celles actuellement dans la source de détail. */
  const cells = new Map<string, Promise<BandLines | null>>();
  let cellKey = "";
  let offMove: (() => void) | null = null;

  const isOn = (s: TwinState) => s.layers.includes(FORT_LAYER);
  const isDepth = (s: TwinState) => isOn(s) && s.layers.includes(DEPTH_LAYER);
  const onClick = (e: Event) => {
    const b = (e.target as HTMLElement).closest<HTMLElement>(`[data-layer="${FORT_LAYER}"], [data-layer="${DEPTH_LAYER}"]`);
    if (!b || !ctx) return;
    const s = ctx.store.get();
    if (b.dataset.layer === FORT_LAYER) {
      const on = !isOn(s);
      ctx.store.set({ layers: toggleLayer(on ? s.layers : toggleLayer(s.layers, DEPTH_LAYER, false), FORT_LAYER, on) });
    } else ctx.store.set({ layers: toggleLayer(s.layers, DEPTH_LAYER, !isDepth(s)) });
  };
  const load = () => loading ??= Promise.all([
    loadJSON<FortificationsFile>("front/fortifications.json").catch(() => null),
    loadJSON<FortificationsHistory>("front/fortifications_history.json").catch(() => null),
  ]).then(([f, h]) => { data = f; history = h; });

  /** Charge les cellules de détail proches de la vue et remplace la source de détail si l'ensemble a changé. */
  const syncDetail = () => {
    if (!ctx || !shown || !data?.detail) return;
    const ids = cellsInView(data.detail, ctx.scene.camera());
    const key = ids.join(",");
    if (!ids.length || key === cellKey) return;
    cellKey = key;
    for (const id of ids) {
      if (!cells.has(id)) cells.set(id, loadJSON<FortCellFile>(`front/fortifications/${id}.json`).then((c) => c?.lines ?? null).catch(() => null));
    }
    void Promise.all(ids.map((id) => cells.get(id)!)).then((parts) => {
      if (!ctx || !shown || cellKey !== key) return;
      ctx.scene.setSource(DETAIL_SRC, detailFeatures(parts.filter((p): p is BandLines => !!p)));
    });
  };
  const hide = () => {
    ctx?.scene.removeLayers(ALL_LAYERS);
    offMove?.();
    offMove = null;
    shown = depthShown = false;
    cellKey = "";
  };

  const render = async (s: TwinState) => {
    if (!ctx) return;
    const { scene, ui } = ctx;
    const on = isOn(s);
    const depth = isDepth(s);
    ui.legendExtra.innerHTML = legendHtml(on, depth, data);
    if (!on) {
      hide();
      ui.drawerExtra.innerHTML = "";
      return;
    }
    await load();
    if (!ctx || !isOn(ctx.store.get())) return;
    const d = isDepth(ctx.store.get());
    if (!shown && data) {
      scene.setSource(SRC, fortFeatures(data));
      if (data.detail) scene.setSource(DETAIL_SRC, detailFeatures([]));
      scene.addLayers(fortLayerSpecs(d, data.detail?.min_zoom));
      shown = true;
      depthShown = d;
      if (data.detail) {
        offMove = scene.onMove(syncDetail);
        syncDetail();
      }
    } else if (shown && d !== depthShown) {
      for (const id of LINE_LAYERS) {
        scene.setPaint(id, "line-color", lineColor(d));
        scene.setPaint(id, "line-opacity", lineOpacity(d));
      }
      depthShown = d;
    }
    ui.legendExtra.innerHTML = legendHtml(true, d, data);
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
      if (isOn(s) !== isOn(prev) || isDepth(s) !== isDepth(prev)) await render(s);
    },
    deactivate() {
      ctx?.ui.legendExtra.removeEventListener("click", onClick);
      hide();
      ctx = null;
    },
  };
}
