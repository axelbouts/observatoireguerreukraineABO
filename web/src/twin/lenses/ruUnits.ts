/**
 * Couche « Unités russes (DeepStateMap) » de la vue d'ensemble : marqueurs d'unités russes publiés par DeepStateMap
 * (pipeline : forces/ru_units), au jour de l'image du front affichée, en petits symboles dont MapLibre écarte ceux qui
 * se chevauchent (grands échelons d'abord). Positions INDICATIVES publiées par DeepStateMap, pas des positions précises.
 * Rien sur les unités ukrainiennes : DeepStateMap n'en publie pas et l'Observatoire n'en déduit aucune.
 * En mode bataille, la couche s'efface : les unités de la zone sont dans les forces en présence.
 */
import type { LayerSpecification } from "maplibre-gl";
import { loadJSON } from "../../data";
import { escapeHtml, fmt, fmtDate } from "../../labels";
import { FONT } from "../basemap";
import { isOn } from "../toggles";
import type { TwinState } from "../state";
import { unitIcon } from "../units";
import { arrowDay } from "./attacks";
import type { Lens, LensContext } from "./types";

export const RU_UNITS = "unites-ru";
export const RU_UNITS_LAYER = "ru-units";
export const POSITION_NOTE = "position indicative publiée par DeepStateMap";
const ECHELONS = ["armée", "corps", "division", "brigade", "régiment", "bataillon", "détachement", "autre"];
const ECHELON_PLURAL: Record<string, string> = {
  "armée": "armées", corps: "corps", division: "divisions", brigade: "brigades", "régiment": "régiments",
  bataillon: "bataillons", "détachement": "détachements", autre: "autres marqueurs",
};

export interface RuMeta {
  label: string; echelon: string; kind: string; number: number | null; parent: string | null;
  name_en: string; name_uk: string; token: string | null; belarus?: true; named_on: string;
}
export interface RuIndex {
  updated: string; source: { name: string; url: string }; declared_by: string; note: string; days: string[];
  snapshot_ids: Record<string, number | null>; units: Record<string, RuMeta>;
}
export interface RuDay { date: string; snapshot_url: string | null; declared_by: string; positions: [string, number, number][] }
export interface RuTrack {
  first_seen: string; last_seen: string; days_seen: number; points: [string, number, number][]; track_km: number; multi?: true;
}
export interface RuTracks { threshold_km: number; tracks: Record<string, RuTrack> }
export interface RuPoint { id: string; meta: RuMeta; lon: number; lat: number }

export const distKm = (a: [number, number], b: [number, number]) =>
  Math.hypot((a[0] - b[0]) * 111.32 * Math.cos((((a[1] + b[1]) / 2) * Math.PI) / 180), (a[1] - b[1]) * 110.57);

/** Positions du jour reliées à leur fiche (identifiants inconnus du catalogue ignorés). */
export function ruPoints(day: RuDay | null, index: RuIndex | null): RuPoint[] {
  if (!day || !index) return [];
  return day.positions.flatMap(([id, lon, lat]) => (index.units[id] ? [{ id, meta: index.units[id], lon, lat }] : []));
}

/** Priorité de placement : les grands échelons d'abord (MapLibre masque ensuite les symboles qui se chevauchent). */
export const echelonRank = (e: string) => { const i = ECHELONS.indexOf(e); return i < 0 ? ECHELONS.length : i; };

export const ruIcon = (m: Pick<RuMeta, "kind" | "echelon">) =>
  unitIcon({ side: "RU", kind: m.kind, echelon: m.echelon, confidence: "probable" });

export function ruFeatures(points: RuPoint[]): GeoJSON.FeatureCollection {
  return { type: "FeatureCollection", features: points.map((p, i) => ({
    type: "Feature", geometry: { type: "Point", coordinates: [p.lon, p.lat] },
    properties: { i, icon: ruIcon(p.meta).id, rank: echelonRank(p.meta.echelon), label: p.meta.label },
  })) };
}

/** Points visibles à l'écran (`project` : coordonnées écran, null sans carte). */
export function inView<T extends { lon: number; lat: number }>(pts: T[], project: (ll: [number, number]) => { x: number; y: number } | null,
  width: number, height: number): T[] {
  return pts.filter((p) => {
    const q = project([p.lon, p.lat]);
    return !!q && q.x >= 0 && q.y >= 0 && q.x <= width && q.y <= height;
  });
}

/** Décompte par échelon (ordre hiérarchique) et par type (décroissant). */
export function countBy(points: RuPoint[]): { echelons: [string, number][]; kinds: [string, number][] } {
  const e = new Map<string, number>();
  const k = new Map<string, number>();
  for (const p of points) {
    e.set(p.meta.echelon, (e.get(p.meta.echelon) ?? 0) + 1);
    k.set(p.meta.kind, (k.get(p.meta.kind) ?? 0) + 1);
  }
  return {
    echelons: [...e].sort((a, z) => echelonRank(a[0]) - echelonRank(z[0])),
    kinds: [...k].sort((a, z) => z[1] - a[1] || a[0].localeCompare(z[0], "fr")),
  };
}

const MS_DAY = 86_400_000;

/**
 * Distance parcourue par le marqueur dans les `days` jours avant `t` (inclus) : somme des sauts entre points retenus
 * (déplacements de plus du seuil du pipeline, 2 km), en comptant le saut depuis la dernière position antérieure.
 */
export function movedKm(track: RuTrack, t: string, days = 30): number {
  const from = new Date(Date.parse(`${t}T00:00:00Z`) - days * MS_DAY).toISOString().slice(0, 10);
  const pts = track.points.filter((p) => p[0] <= t);
  let km = 0;
  for (let i = 1; i < pts.length; i++) {
    if (pts[i][0] > from) km += distKm([pts[i - 1][1], pts[i - 1][2]], [pts[i][1], pts[i][2]]);
  }
  return Math.round(km * 10) / 10;
}

/** Unités (parmi `ids`) dont le marqueur a le plus bougé sur 30 jours ; marqueurs génériques (`multi`) exclus. */
export function movedMost(tracks: RuTracks | null, ids: Iterable<string>, t: string, n = 5): { id: string; km: number }[] {
  if (!tracks) return [];
  const out: { id: string; km: number }[] = [];
  for (const id of new Set(ids)) {
    const tr = tracks.tracks[id];
    if (!tr || tr.multi) continue;
    const km = movedKm(tr, t);
    if (km > 0) out.push({ id, km });
  }
  return out.sort((a, z) => z.km - a.km || a.id.localeCompare(z.id)).slice(0, n);
}

export const RU_LAYERS: LayerSpecification[] = [
  { id: RU_UNITS_LAYER, type: "symbol", source: RU_UNITS_LAYER,
    layout: {
      "icon-image": ["get", "icon"], "symbol-sort-key": ["get", "rank"],
      "icon-size": ["interpolate", ["linear"], ["zoom"], 5, 0.3, 7, 0.4, 9, 0.52, 12, 0.66],
      "icon-allow-overlap": false, "icon-padding": 1,
      "text-field": ["step", ["zoom"], "", 8.5, ["get", "label"]], "text-optional": true,
      "text-font": FONT, "text-size": 10.5, "text-anchor": "left", "text-offset": [0.9, 0],
      "text-max-width": 9,
    },
    paint: { "text-color": "#ffd9d2", "text-halo-color": "rgba(6,9,13,.9)", "text-halo-width": 1.4 } },
];
/** Sous les flèches d'attaque et au-dessus des noms de villes (premier niveau d'étiquettes). */
export const RU_BEFORE = "lbl-places-abroad";

export function ruTip(p: RuPoint, day: RuDay, track: RuTrack | undefined): string {
  return `<b class="ru">Russie</b> · ${escapeHtml(p.meta.label)}${p.meta.parent ? `<br/><span class="muted">Rattachement : ${escapeHtml(p.meta.parent)}</span>` : ""}
    <br/><span class="muted">${escapeHtml(p.meta.kind)}, ${escapeHtml(p.meta.echelon)}${track ? ` · marqueur vu depuis le ${fmtDate(track.first_seen)}` : ""}</span>
    <br/><span class="muted">Carte du ${fmtDate(day.date)} · ${POSITION_NOTE} (source indépendante), pas une position précise</span>`;
}

export function legendSlot(day: RuDay | null, shown: number, battle: boolean): string {
  const icon = `<img class="lg-arrow" alt="" src="${ruIcon({ kind: "motorisé", echelon: "brigade" }).url}">`;
  if (battle) return `<div class="lg-row">${icon}Unités russes (DeepStateMap)</div><div>En mode bataille : voir les forces en présence.</div>`;
  return `<div class="lg-row">${icon}Unité russe : ${POSITION_NOTE}</div>
    <div>${day ? `${fmt(shown)} marqueur${shown > 1 ? "s" : ""} · carte du ${escapeHtml(fmtDate(day.date))} · source indépendante ; symboles qui se chevauchent masqués`
      : "Pas de marqueurs à cette date"}</div>`;
}

export function drawerBlock(day: RuDay | null, index: RuIndex | null, visible: RuPoint[], tracks: RuTracks | null, t: string): string {
  const title = `<h3>Unités russes (DeepStateMap)${day ? ` <span class="muted">· carte du ${escapeHtml(fmtDate(day.date))}</span>` : ""}</h3>`;
  if (!day || !index) return `${title}<p class="src">Pas de marqueurs d'unités à cette date.</p>`;
  const c = countBy(visible);
  const moved = movedMost(tracks, visible.map((p) => p.id), t);
  return `${title}
    <p class="src">${fmt(visible.length)} marqueur${visible.length > 1 ? "s" : ""} dans la vue (${fmt(day.positions.length)} sur la carte).
      Chaque point est une ${POSITION_NOTE} (secteur de l'unité ou de son état-major), pas une position précise — source indépendante.
      DeepStateMap ne publie pas les positions des unités ukrainiennes ; l'Observatoire n'en déduit aucune.</p>
    ${visible.length ? `<table class="tw-table"><tbody>${c.echelons.map(([e, n]) => `<tr><td>${escapeHtml(ECHELON_PLURAL[e] ?? e)}</td><td class="num">${fmt(n)}</td></tr>`).join("")}</tbody></table>
    <p class="src">Par type : ${c.kinds.slice(0, 8).map(([k, n]) => `${escapeHtml(k)} ${fmt(n)}`).join(" · ")}</p>` : ""}
    <h4>Plus grands déplacements sur 30 jours</h4>
    ${moved.length ? `<ol class="tw-list tw-ru-moved">${moved.map((m) => `<li><b>${escapeHtml(index.units[m.id]?.label ?? m.id)}</b> — ${fmt(m.km)} km</li>`).join("")}</ol>
      <p class="src">Somme des sauts du marqueur de plus de ${fmt(tracks?.threshold_km ?? 2)} km entre deux cartes, calcul de l'Observatoire sur DeepStateMap.</p>`
      : `<p class="src">Aucun marqueur de la vue n'a bougé de plus de ${fmt(tracks?.threshold_km ?? 2)} km en 30 jours.</p>`}`;
}

async function rasterize(url: string): Promise<ImageData | null> {
  const img = new Image();
  img.src = url;
  try { await img.decode(); } catch { return null; }
  const c = document.createElement("canvas");
  c.width = c.height = 96;
  const g = c.getContext("2d");
  if (!g) return null;
  g.drawImage(img, 0, 0, 96, 96);
  return g.getImageData(0, 0, 96, 96);
}

export function createRuUnitsLens(): Lens {
  let ctx: LensContext | null = null;
  let index: RuIndex | null = null;
  let tracks: RuTracks | null = null;
  let frameDates: string[] = [];
  let day: RuDay | null = null;
  let points: RuPoint[] = [];
  let shownDay: string | null | undefined;
  let token = 0;
  let moveTimer = 0;
  const offs: (() => void)[] = [];
  const icons = new Set<string>();
  const cache = new Map<string, Promise<RuDay | null>>();
  const load = (d: string) => {
    if (!cache.has(d)) cache.set(d, loadJSON<RuDay>(`forces/ru_units/${d}.json`).catch(() => null));
    return cache.get(d)!;
  };
  const ensureIcons = async (pts: RuPoint[]) => {
    for (const p of pts) {
      const ic = ruIcon(p.meta);
      if (icons.has(ic.id)) continue;
      icons.add(ic.id);
      const data = await rasterize(ic.url);
      if (data && ctx) ctx.scene.addImage(ic.id, data, 2);
    }
  };
  const visible = () => {
    if (!ctx) return [];
    if (ctx.scene.mode === "none" || !ctx.scene.loaded()) return points; // sans carte : toute la carte du jour
    const c = ctx;
    return inView(points, (ll) => c.scene.project(ll), window.innerWidth, window.innerHeight);
  };
  const renderDrawer = () => {
    if (!ctx || !isOn(ctx.store.get(), RU_UNITS) || ctx.store.get().battle) return;
    ctx.ui.slot(RU_UNITS, "drawer").innerHTML = drawerBlock(day, index, visible(), tracks, ctx.store.get().t);
  };
  const hide = () => {
    shownDay = undefined;
    ctx?.scene.removeLayers([RU_UNITS_LAYER]);
    if (ctx) {
      ctx.ui.slot(RU_UNITS, "legend").innerHTML = "";
      ctx.ui.slot(RU_UNITS, "drawer").innerHTML = "";
    }
  };
  const render = async (s: TwinState) => {
    if (!ctx) return;
    const my = ++token;
    if (!isOn(s, RU_UNITS)) { hide(); return; }
    const c = ctx;
    if (s.battle) {
      hide();
      c.ui.slot(RU_UNITS, "legend").innerHTML = legendSlot(null, 0, true);
      return;
    }
    if (!index) {
      const [idx, tr, fi] = await Promise.all([
        loadJSON<RuIndex>("forces/ru_units/index.json").catch(() => null),
        loadJSON<RuTracks>("forces/ru_units_tracks.json").catch(() => null),
        c.frames.index(),
      ]);
      index = idx; tracks = tr; frameDates = fi?.dates ?? [];
    }
    const d = index ? arrowDay(index.days, frameDates, s.t) : null;
    const f = d ? await load(d) : null;
    const pts = ruPoints(f, index);
    await ensureIcons(pts);
    if (my !== token || !ctx) return;
    day = f; points = pts;
    if (shownDay !== d) {
      shownDay = d;
      c.scene.setSource(RU_UNITS_LAYER, ruFeatures(pts));
    }
    c.scene.addLayers(RU_LAYERS, RU_BEFORE);
    c.ui.slot(RU_UNITS, "legend").innerHTML = legendSlot(f, pts.length, false);
    renderDrawer();
  };
  return {
    id: "couche",
    label: "Unités russes (DeepStateMap)",
    async activate(c) {
      ctx = c;
      offs.push(
        c.scene.onLayer("mousemove", RU_UNITS_LAYER, (e) => {
          const p = points[Number(e.features?.[0]?.properties.i ?? -1)];
          const q = e.lngLat ? c.scene.project([e.lngLat.lng, e.lngLat.lat]) : null;
          c.scene.setCursor(p ? "help" : "");
          c.ui.tip(p && day ? ruTip(p, day, tracks?.tracks[p.id]) : null, q ?? undefined);
        }),
        c.scene.onLayer("mouseleave", RU_UNITS_LAYER, () => { c.scene.setCursor(""); c.ui.tip(null); }),
        c.scene.onMove(() => {
          window.clearTimeout(moveTimer);
          moveTimer = window.setTimeout(renderDrawer, 250);
        }),
      );
      void c.scene.ready.then(() => { if (ctx === c) renderDrawer(); });
      await render(c.store.get());
    },
    async update(s, prev) {
      if (s.t !== prev.t || s.battle !== prev.battle || isOn(s, RU_UNITS) !== isOn(prev, RU_UNITS)) await render(s);
    },
    deactivate() {
      token++;
      window.clearTimeout(moveTimer);
      hide();
      offs.splice(0).forEach((f) => f());
      ctx = null;
    },
  };
}
