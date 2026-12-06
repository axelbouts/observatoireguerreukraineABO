/**
 * Couche « Frappes sur la logistique » : la logistique des deux camps vue par ses effets. Uniquement des frappes ou
 * incendies déjà publiés par une source attribuée (pipeline : strikes/logistics.json), à la position que donne la
 * source — ville citée, sinon centre de l'oblast citée ; jamais de dépôt ou de site actif. Couleur : type de cible ;
 * forme : camp qui frappe (rond = frappe ukrainienne, carré = frappe russe). Fenêtre : 30 jours avant la date de la
 * frise.
 */
import type { LayerSpecification } from "maplibre-gl";
import { loadJSON } from "../../data";
import { declaredByLabel, escapeHtml, fmt, fmtDate } from "../../labels";
import { isOn } from "../toggles";
import { addDays, daysBetween } from "../timeline";
import type { TwinState } from "../state";
import type { Lens, LensContext } from "./types";

export const LOGISTICS = "logistique";
export const WINDOW_DAYS = 30;
export type Side = "UA" | "RU";
export interface LogisticsEvent {
  id: string; date: string; lon: number; lat: number; place: string; precision: string; type: string; title: string;
  source: { name: string; url: string }; declared_by: string; origin: string; excerpt?: string;
  /** camp qui frappe : UA (cible côté russe) ou RU (cible en Ukraine) */
  side?: Side;
  /** « ville » : centre de la ville citée ; « oblast » : la source ne cite qu'une région */
  level?: "ville" | "oblast";
  /** mention « revendication …, non vérifiée » d'un communiqué militaire */
  claim?: string | null;
  fire: { frp: number; lat: number; lon: number; km: number; date: string } | null;
}
export interface LogisticsFile {
  updated: string; types: Record<string, string>; fire_km: number; fire_days: number; firms_available: boolean;
  claims_since?: string; events: LogisticsEvent[];
}

/** Couleur par type de cible : tons chauds pour le pétrole, froids pour le reste. */
export const TYPE_COLORS: Record<string, string> = {
  raffinerie: "#ff8c1a", terminal_petrolier: "#ffd23f", depot_carburant: "#ff5d8f", petrole: "#d9a441",
  depot_munitions: "#e04cff", aerodrome: "#4cc9f0", pont: "#7ae582", ferroviaire: "#9d8df1", entrepot: "#c7d2dd",
  port: "#2ec4b6", transport: "#8aa1b4",
};
const color = (type: string) => TYPE_COLORS[type] ?? "#c7d2dd";
export const SIDES: Side[] = ["UA", "RU"];
export const SIDE_LABELS: Record<Side, string> = {
  UA: "Frappes ukrainiennes (cibles en Russie et en zone occupée)",
  RU: "Frappes russes (cibles en Ukraine)",
};
/** Camp qui frappe ; un fichier antérieur sans `side` ne contenait que des frappes ukrainiennes sur le pétrole russe. */
export const sideOf = (e: LogisticsEvent): Side => e.side ?? "UA";

/** Événements des `days` jours qui précèdent `t` (inclus), du plus ancien au plus récent. */
export function recentEvents(events: LogisticsEvent[], t: string, days = WINDOW_DAYS): LogisticsEvent[] {
  const from = addDays(t, -(days - 1));
  return events.filter((e) => e.date >= from && e.date <= t).sort((a, b) => a.date.localeCompare(b.date) || a.id.localeCompare(b.id));
}

export function logisticsFeatures(events: LogisticsEvent[], t: string): GeoJSON.FeatureCollection {
  // les plus récents dessinés en dernier (au-dessus)
  return { type: "FeatureCollection", features: recentEvents(events, t).map((e) => ({
    type: "Feature", geometry: { type: "Point", coordinates: [e.lon, e.lat] },
    properties: { id: e.id, type: e.type, color: color(e.type), age: daysBetween(e.date, t), fire: e.fire ? 1 : 0, side: sideOf(e) },
  })) };
}

export interface TypeCount { type: string; label: string; count: number; declarers: Record<string, number>; fires: number }

/** Décompte par type sur la fenêtre, avec le nombre d'événements par déclarant et de feux confirmés. */
export function countsByType(events: LogisticsEvent[], t: string, labels: Record<string, string>): TypeCount[] {
  const by = new Map<string, TypeCount>();
  for (const e of recentEvents(events, t)) {
    const c = by.get(e.type) ?? { type: e.type, label: labels[e.type] ?? e.type, count: 0, declarers: {}, fires: 0 };
    c.count++;
    c.declarers[e.declared_by] = (c.declarers[e.declared_by] ?? 0) + 1;
    if (e.fire) c.fires++;
    by.set(e.type, c);
  }
  return [...by.values()].sort((a, b) => b.count - a.count || a.label.localeCompare(b.label, "fr"));
}

export interface SideTypeRow { type: string; label: string; UA: number; RU: number }

/** Tableau camp × type sur la fenêtre (lignes triées par total décroissant) et totaux par camp. */
export function countsBySideType(events: LogisticsEvent[], t: string, labels: Record<string, string>):
    { rows: SideTypeRow[]; totals: Record<Side, number>; regional: number } {
  const by = new Map<string, SideTypeRow>();
  const totals: Record<Side, number> = { UA: 0, RU: 0 };
  let regional = 0;
  for (const e of recentEvents(events, t)) {
    const r = by.get(e.type) ?? { type: e.type, label: labels[e.type] ?? e.type, UA: 0, RU: 0 };
    r[sideOf(e)]++;
    totals[sideOf(e)]++;
    if (e.level === "oblast") regional++;
    by.set(e.type, r);
  }
  const rows = [...by.values()].sort((a, b) => b.UA + b.RU - a.UA - a.RU || a.label.localeCompare(b.label, "fr"));
  return { rows, totals, regional };
}

export const LOGI_LAYER = "logistics-strikes";
export const LOGI_SQUARES = "logistics-strikes-ru";
export const LOGI_LAYER_IDS = [LOGI_LAYER, LOGI_SQUARES];
/** Image d'un carré (frappe russe) : `logi-sq-<type>-<feu 0|1>`. */
export const squareImage = (type: string, fire: number) => `logi-sq-${type}-${fire}`;
const SQUARE_PX = 28;

export const LOGI_LAYERS: LayerSpecification[] = [
  { id: LOGI_LAYER, type: "circle", source: LOGI_LAYER, filter: ["==", ["get", "side"], "UA"],
    paint: {
      // plus gros et plus opaque quand l'événement est récent (0 jour) que quand il approche des 30 jours
      "circle-radius": ["interpolate", ["linear"], ["get", "age"], 0, 9, WINDOW_DAYS, 3.5],
      "circle-color": ["get", "color"],
      "circle-opacity": ["interpolate", ["linear"], ["get", "age"], 0, 0.95, WINDOW_DAYS, 0.45],
      "circle-stroke-color": ["case", ["==", ["get", "fire"], 1], "#ffffff", "rgba(8,10,14,.85)"],
      "circle-stroke-width": ["case", ["==", ["get", "fire"], 1], 2.4, 1.2],
      "circle-pitch-alignment": "map",
    } },
  { id: LOGI_SQUARES, type: "symbol", source: LOGI_LAYER, filter: ["==", ["get", "side"], "RU"],
    layout: {
      "icon-image": ["concat", "logi-sq-", ["get", "type"], "-", ["to-string", ["get", "fire"]]],
      // carré de 14 px à taille 1 : ~20 px récent, ~7 px à 30 jours (comme le diamètre des ronds)
      "icon-size": ["interpolate", ["linear"], ["get", "age"], 0, 1.35, WINDOW_DAYS, 0.5],
      "icon-allow-overlap": true, "icon-ignore-placement": true, "icon-pitch-alignment": "map",
    },
    paint: { "icon-opacity": ["interpolate", ["linear"], ["get", "age"], 0, 0.95, WINDOW_DAYS, 0.45] } },
];

/** Carré plein de la couleur du type, liseré sombre (ou blanc si feu confirmé) ; null hors navigateur. */
export function squarePixels(fill: string, fire: boolean, px = SQUARE_PX): ImageData | null {
  if (typeof ImageData === "undefined") return null;
  const hex = (s: string) => [1, 3, 5].map((i) => parseInt(s.slice(i, i + 2), 16));
  const [r, g, b] = hex(fill);
  const edge = fire ? [255, 255, 255, 255] : [8, 10, 14, 217];
  const border = fire ? 5 : 3;
  const data = new Uint8ClampedArray(px * px * 4);
  for (let y = 0; y < px; y++) for (let x = 0; x < px; x++) {
    const onEdge = x < border || y < border || x >= px - border || y >= px - border;
    data.set(onEdge ? edge : [r, g, b, 255], (y * px + x) * 4);
  }
  return new ImageData(data, px, px);
}

const shape = (side: Side, type: string, cls = "") =>
  `<i class="lg-dot${side === "RU" ? " sq" : ""}${cls}" style="background:${color(type)}"></i>`;

export function eventTip(e: LogisticsEvent, labels: Record<string, string>): string {
  return `<b>${escapeHtml(labels[e.type] ?? e.type)}</b> · ${escapeHtml(e.place)}<br>
    ${escapeHtml(fmtDate(e.date))} · <b>${sideOf(e) === "RU" ? "Frappe russe" : "Frappe ukrainienne"}</b>
    · ${escapeHtml(declaredByLabel(e.declared_by))} (${escapeHtml(e.source.name)})<br>
    ${e.claim ? `<b>${escapeHtml(e.claim[0].toUpperCase() + e.claim.slice(1))}</b><br>` : ""}
    <span class="muted">${escapeHtml((e.excerpt ?? e.title).slice(0, 160))}</span><br>
    ${e.fire ? `<b>Feu confirmé par satellite</b> (NASA FIRMS, ${fmt(e.fire.frp)} MW à ${fmt(e.fire.km)} km, ${escapeHtml(fmtDate(e.fire.date))})<br>` : ""}
    <span class="muted">Position : ${escapeHtml(e.precision)}</span>`;
}

export function legendSlot(file: LogisticsFile | null, events: LogisticsEvent[], t: string): string {
  if (!file) return "Données indisponibles";
  const present = new Set(events.map((e) => e.type));
  const types = Object.entries(file.types).filter(([k]) => present.has(k));
  const n: Record<Side, number> = { UA: 0, RU: 0 };
  for (const e of events) n[sideOf(e)]++;
  return `${types.length ? `<div class="lg-types">${types.map(([k, l]) =>
      `<span class="lg-row"><i class="lg-dot" style="background:${color(k)}"></i>${escapeHtml(l)}</span>`).join("")}</div>` : ""}
    <div class="lg-row"><i class="lg-dot" style="background:#9fb0c0"></i>Rond : frappe ukrainienne</div>
    <div class="lg-row"><i class="lg-dot sq" style="background:#9fb0c0"></i>Carré : frappe russe (revendication du ministère russe, non vérifiée)</div>
    <div class="lg-row"><i class="lg-dot fire"></i>Feu confirmé par satellite (NASA FIRMS)</div>
    <div>${fmt(events.length)} frappe${events.length > 1 ? "s" : ""} signalée${events.length > 1 ? "s" : ""}, 30 jours avant le ${escapeHtml(fmtDate(t))}
      (${fmt(n.UA)} ukrainienne${n.UA > 1 ? "s" : ""}, ${fmt(n.RU)} russe${n.RU > 1 ? "s" : ""}) · taille : récence ·
      sans ville citée, point au centre de l'oblast</div>`;
}

export function drawerBlock(file: LogisticsFile | null, t: string): string {
  if (!file) return `<h3>Frappes sur la logistique</h3><p class="src">Données indisponibles.</p>`;
  const events = recentEvents(file.events, t);
  const { rows, totals, regional } = countsBySideType(file.events, t, file.types);
  const latest = [...events].reverse().slice(0, 8);
  const cell = (n: number) => `<td class="num">${n ? fmt(n) : "–"}</td>`;
  return `<h3>Frappes sur la logistique <span class="muted">(30 jours avant le ${escapeHtml(fmtDate(t))})</span></h3>
    ${rows.length ? `<table class="tw-table tw-logi-table"><thead><tr><th>Cible</th>
        <th class="num" title="${escapeHtml(SIDE_LABELS.UA)}">● ukr.</th><th class="num" title="${escapeHtml(SIDE_LABELS.RU)}">■ russes</th></tr></thead>
      <tbody>${rows.map((r) => `<tr>
        <td><i class="lg-dot" style="background:${color(r.type)}"></i>${escapeHtml(r.label)}</td>${cell(r.UA)}${cell(r.RU)}</tr>`).join("")}
        <tr class="total"><td>Total</td>${cell(totals.UA)}${cell(totals.RU)}</tr></tbody></table>
      <p class="src">● ${escapeHtml(SIDE_LABELS.UA)} · ■ ${escapeHtml(SIDE_LABELS.RU)}.
        ${regional ? `${fmt(regional)} frappe${regional > 1 ? "s" : ""} sans ville citée par la source, placée${regional > 1 ? "s" : ""} au centre de l'oblast.` : ""}</p>
      <ul class="tw-list tw-logi-list">${latest.map((e) => `<li>${escapeHtml(fmtDate(e.date))} · ${shape(sideOf(e), e.type)}<b>${escapeHtml(e.place)}</b> —
        ${escapeHtml(file.types[e.type] ?? e.type)} <span class="muted">(${escapeHtml(e.claim ?? declaredByLabel(e.declared_by))},
        <a href="${escapeHtml(e.source.url)}" target="_blank" rel="noopener">${escapeHtml(e.source.name)}</a>)</span></li>`).join("")}</ul>`
      : `<p class="src">Aucune frappe sur la logistique signalée dans nos sources sur cette période.</p>`}
    <p class="src">Uniquement des frappes déjà publiées par une source attribuée, à la ville qu'elle cite ou, à défaut,
      au centre de l'oblast citée ; aucun site actif n'est localisé. Les frappes russes sont des revendications du
      ministère russe de la Défense, non vérifiées ; les frappes ukrainiennes, des revendications de l'état-major
      ukrainien${file.claims_since ? ` (communiqués lus depuis le ${escapeHtml(fmtDate(file.claims_since))})` : ""} et de la presse.
      Les volumes reflètent ce que chaque camp choisit de publier, pas l'intensité réelle des frappes.
      Classement par mots-clés sur le texte de la source. « Feu confirmé » : feu de forte puissance NASA FIRMS à moins
      de ${fmt(file.fire_km)} km, à ± ${fmt(file.fire_days)} jours — une concordance, pas une preuve.
      ${file.firms_available ? "" : "<b>Feux satellite non disponibles dans cette collecte.</b>"}</p>`;
}

export function createLogisticsLens(): Lens {
  let ctx: LensContext | null = null;
  let file: LogisticsFile | null = null;
  let loaded = false;
  let imagesReady = false;
  let token = 0;
  const offs: (() => void)[] = [];

  const hide = () => {
    ctx?.scene.removeLayers(LOGI_LAYER_IDS);
    if (ctx) {
      ctx.ui.slot(LOGISTICS, "legend").innerHTML = "";
      ctx.ui.slot(LOGISTICS, "drawer").innerHTML = "";
    }
  };
  const addSquares = (c: LensContext) => {
    if (imagesReady) return;
    imagesReady = true;
    for (const type of Object.keys(TYPE_COLORS)) for (const fire of [0, 1]) {
      const img = squarePixels(color(type), fire === 1);
      if (img) c.scene.addImage(squareImage(type, fire), img, 2);
    }
  };
  const render = async (s: TwinState) => {
    if (!ctx) return;
    const my = ++token;
    if (!isOn(s, LOGISTICS)) { hide(); return; }
    if (!loaded) {
      file = await loadJSON<LogisticsFile>("strikes/logistics.json").catch(() => null);
      loaded = true;
    }
    if (my !== token || !ctx) return;
    addSquares(ctx);
    const events = file ? recentEvents(file.events, s.t) : [];
    ctx.scene.setSource(LOGI_LAYER, logisticsFeatures(file?.events ?? [], s.t));
    ctx.scene.addLayers(LOGI_LAYERS, "lbl-places-abroad");
    ctx.ui.slot(LOGISTICS, "legend").innerHTML = legendSlot(file, events, s.t);
    ctx.ui.slot(LOGISTICS, "drawer").innerHTML = drawerBlock(file, s.t);
  };
  return {
    id: "couche",
    label: "Frappes sur la logistique",
    async activate(c) {
      ctx = c;
      for (const layer of LOGI_LAYER_IDS) {
        offs.push(
          c.scene.onLayer("mousemove", layer, (e) => {
            const id = e.features?.[0]?.properties.id;
            const ev = file?.events.find((x) => x.id === id);
            const p = e.lngLat ? c.scene.project([e.lngLat.lng, e.lngLat.lat]) : null;
            c.scene.setCursor(ev ? "help" : "");
            c.ui.tip(ev && file ? eventTip(ev, file.types) : null, p ?? undefined);
          }),
          c.scene.onLayer("mouseleave", layer, () => { c.scene.setCursor(""); c.ui.tip(null); }),
        );
      }
      await render(c.store.get());
    },
    async update(s, prev) {
      if (s.t !== prev.t || isOn(s, LOGISTICS) !== isOn(prev, LOGISTICS)) await render(s);
    },
    deactivate() {
      token++;
      hide();
      offs.splice(0).forEach((f) => f());
      ctx = null;
    },
  };
}
