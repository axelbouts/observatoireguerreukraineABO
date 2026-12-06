/**
 * Couche « Frappes sur la logistique » : la logistique vue par ses effets. Uniquement des frappes ou incendies déjà
 * publiés par une source attribuée (pipeline : strikes/logistics.json), à la position que donne la source (ville ou
 * localité citée) ; jamais de dépôt ou de site actif. Fenêtre : 30 jours avant la date de la frise.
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
export interface LogisticsEvent {
  id: string; date: string; lon: number; lat: number; place: string; precision: string; type: string; title: string;
  source: { name: string; url: string }; declared_by: string; origin: string; excerpt?: string;
  fire: { frp: number; lat: number; lon: number; km: number; date: string } | null;
}
export interface LogisticsFile {
  updated: string; types: Record<string, string>; fire_km: number; fire_days: number; firms_available: boolean;
  events: LogisticsEvent[];
}

/** Couleur par type de cible : tons chauds pour le pétrole, froids pour le reste. */
export const TYPE_COLORS: Record<string, string> = {
  raffinerie: "#ff8c1a", terminal_petrolier: "#ffd23f", depot_carburant: "#ff5d8f", petrole: "#d9a441",
  depot_munitions: "#e04cff", aerodrome: "#4cc9f0", pont: "#7ae582", ferroviaire: "#9d8df1", entrepot: "#c7d2dd",
};
const color = (type: string) => TYPE_COLORS[type] ?? "#c7d2dd";

/** Événements des `days` jours qui précèdent `t` (inclus), du plus ancien au plus récent. */
export function recentEvents(events: LogisticsEvent[], t: string, days = WINDOW_DAYS): LogisticsEvent[] {
  const from = addDays(t, -(days - 1));
  return events.filter((e) => e.date >= from && e.date <= t).sort((a, b) => a.date.localeCompare(b.date) || a.id.localeCompare(b.id));
}

export function logisticsFeatures(events: LogisticsEvent[], t: string): GeoJSON.FeatureCollection {
  // les plus récents dessinés en dernier (au-dessus)
  return { type: "FeatureCollection", features: recentEvents(events, t).map((e) => ({
    type: "Feature", geometry: { type: "Point", coordinates: [e.lon, e.lat] },
    properties: { id: e.id, color: color(e.type), age: daysBetween(e.date, t), fire: e.fire ? 1 : 0 },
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

export const LOGI_LAYER = "logistics-strikes";
export const LOGI_LAYERS: LayerSpecification[] = [
  { id: LOGI_LAYER, type: "circle", source: LOGI_LAYER,
    paint: {
      // plus gros et plus opaque quand l'événement est récent (0 jour) que quand il approche des 30 jours
      "circle-radius": ["interpolate", ["linear"], ["get", "age"], 0, 9, WINDOW_DAYS, 3.5],
      "circle-color": ["get", "color"],
      "circle-opacity": ["interpolate", ["linear"], ["get", "age"], 0, 0.95, WINDOW_DAYS, 0.45],
      "circle-stroke-color": ["case", ["==", ["get", "fire"], 1], "#ffffff", "rgba(8,10,14,.85)"],
      "circle-stroke-width": ["case", ["==", ["get", "fire"], 1], 2.4, 1.2],
      "circle-pitch-alignment": "map",
    } },
];

const declarers = (d: Record<string, number>) =>
  Object.entries(d).sort((a, b) => b[1] - a[1]).map(([k, n]) => `${fmt(n)} ${declaredByLabel(k)}`).join(", ");

export function eventTip(e: LogisticsEvent, labels: Record<string, string>): string {
  return `<b>${escapeHtml(labels[e.type] ?? e.type)}</b> · ${escapeHtml(e.place)}<br>
    ${escapeHtml(fmtDate(e.date))} · <b>${escapeHtml(declaredByLabel(e.declared_by))}</b> (${escapeHtml(e.source.name)})<br>
    <span class="muted">${escapeHtml(e.title.slice(0, 140))}</span><br>
    ${e.fire ? `<b>Feu confirmé par satellite</b> (NASA FIRMS, ${fmt(e.fire.frp)} MW à ${fmt(e.fire.km)} km, ${escapeHtml(fmtDate(e.fire.date))})<br>` : ""}
    <span class="muted">Position : ${escapeHtml(e.precision)}</span>`;
}

export function legendSlot(file: LogisticsFile | null, events: LogisticsEvent[], t: string): string {
  if (!file) return "Données indisponibles";
  const present = new Set(events.map((e) => e.type));
  const types = Object.entries(file.types).filter(([k]) => present.has(k));
  return `${types.length ? `<div class="lg-types">${types.map(([k, l]) =>
      `<span class="lg-row"><i class="lg-dot" style="background:${color(k)}"></i>${escapeHtml(l)}</span>`).join("")}</div>` : ""}
    <div class="lg-row"><i class="lg-dot fire"></i>Feu confirmé par satellite (NASA FIRMS)</div>
    <div>${fmt(events.length)} frappe${events.length > 1 ? "s" : ""} signalée${events.length > 1 ? "s" : ""}, 30 jours avant le ${escapeHtml(fmtDate(t))} · taille : récence</div>`;
}

export function drawerBlock(file: LogisticsFile | null, t: string): string {
  if (!file) return `<h3>Frappes sur la logistique</h3><p class="src">Données indisponibles.</p>`;
  const events = recentEvents(file.events, t);
  const counts = countsByType(file.events, t, file.types);
  const latest = [...events].reverse().slice(0, 8);
  return `<h3>Frappes sur la logistique <span class="muted">(30 jours avant le ${escapeHtml(fmtDate(t))})</span></h3>
    ${counts.length ? `<table class="tw-table"><tbody>${counts.map((c) => `<tr>
        <td><i class="lg-dot" style="background:${color(c.type)}"></i>${escapeHtml(c.label)}</td>
        <td class="num">${fmt(c.count)}</td>
        <td class="decl">${escapeHtml(declarers(c.declarers))}${c.fires ? ` · ${fmt(c.fires)} feu${c.fires > 1 ? "x" : ""} confirmé${c.fires > 1 ? "s" : ""}` : ""}</td></tr>`).join("")}</tbody></table>
      <ul class="tw-list tw-logi-list">${latest.map((e) => `<li>${escapeHtml(fmtDate(e.date))} · <b>${escapeHtml(e.place)}</b> —
        ${escapeHtml(file.types[e.type] ?? e.type)} <span class="muted">(${escapeHtml(declaredByLabel(e.declared_by))},
        <a href="${escapeHtml(e.source.url)}" target="_blank" rel="noopener">${escapeHtml(e.source.name)}</a>)</span></li>`).join("")}</ul>`
      : `<p class="src">Aucune frappe sur la logistique signalée dans nos sources sur cette période.</p>`}
    <p class="src">Uniquement des frappes déjà publiées par une source attribuée, à la ville ou localité qu'elle cite ;
      aucun site actif n'est localisé. Classement par mots-clés sur le texte de la source. « Feu confirmé » : feu de forte
      puissance NASA FIRMS à moins de ${fmt(file.fire_km)} km, à ± ${fmt(file.fire_days)} jours — une concordance, pas une preuve.
      ${file.firms_available ? "" : "<b>Feux satellite non disponibles dans cette collecte.</b>"}</p>`;
}

export function createLogisticsLens(): Lens {
  let ctx: LensContext | null = null;
  let file: LogisticsFile | null = null;
  let loaded = false;
  let token = 0;
  const offs: (() => void)[] = [];

  const hide = () => {
    ctx?.scene.removeLayers([LOGI_LAYER]);
    if (ctx) {
      ctx.ui.slot(LOGISTICS, "legend").innerHTML = "";
      ctx.ui.slot(LOGISTICS, "drawer").innerHTML = "";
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
      offs.push(
        c.scene.onLayer("mousemove", LOGI_LAYER, (e) => {
          const id = e.features?.[0]?.properties.id;
          const ev = file?.events.find((x) => x.id === id);
          const p = e.lngLat ? c.scene.project([e.lngLat.lng, e.lngLat.lat]) : null;
          c.scene.setCursor(ev ? "help" : "");
          c.ui.tip(ev && file ? eventTip(ev, file.types) : null, p ?? undefined);
        }),
        c.scene.onLayer("mouseleave", LOGI_LAYER, () => { c.scene.setCursor(""); c.ui.tip(null); }),
      );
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
