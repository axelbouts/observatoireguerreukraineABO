/** Mode bataille : vol de caméra, front en fondu, localités clés, unités en symboles, cartouche principal, tiroir. */
import type { LayerSpecification } from "maplibre-gl";
import { tempoLabel, type Battle, type BattlesFile, type Locality, type Status } from "../../battles/battles";
import { loadJSON } from "../../data";
import { declaredByLabel, escapeHtml, fmt, fmtDate } from "../../labels";
import type { FiresFile } from "../../strikes/fires";
import { BEFORE_LABELS, FONT, FONT_BOLD, placesFilter, TERRAIN_BATTLE, TERRAIN_OVERVIEW } from "../basemap";
import { frameAt, type BattleFrame, type BattleFrames } from "../frames";
import { areaKm2, BATTLE_STYLE, createFader, frontFeatures, VIGNETTE_LAYER, vignetteFeatures } from "../layers";
import { shortName } from "../overlays";
import { DEFAULT_CAM } from "../scene";
import type { Camera, TwinState } from "../state";
import { unitFeatures, unitIcon, unitRank, unitsAt, type ForcesFile, type Unit } from "../units";
import { SOURCE_FRONT, STATUS_COLOR, STATUS_FR } from "./front";
import type { Lens, LensContext } from "./types";

type Loc = Locality & { aliases?: string[] };
export const DS_UNITS_LAYER = "battle-units-ds";
const UNIT_LAYERS = ["battle-units", DS_UNITS_LAYER];
export const DS_POSITION_NOTE = "position indicative publiée par DeepStateMap";
const CLAIM = /взял|занял|освобод|захопил|звільн|captur|liberat|\btook\b/i;

export function battleFrame(bf: BattleFrames | null, battleId: string, t: string): BattleFrame | null {
  if (!bf || bf.id !== battleId) return null;
  const d = frameAt(bf.frames.map((f) => f.date), t);
  return d ? bf.frames.find((f) => f.date === d) ?? null : null;
}

export function localityStatusAt(l: Locality, t: string): Status | null {
  let s: Status | null = null;
  for (const h of l.history) if (h.since <= t) s = h.status;
  return s;
}

const distKm = (a: [number, number], b: [number, number]) =>
  Math.hypot((a[0] - b[0]) * 111.32 * Math.cos((b[1] * Math.PI) / 180), (a[1] - b[1]) * 110.57);

export interface ChronoEvent { date: string; kind: "localité" | "osint" | "feu"; text: string; declared_by: string; url?: string }

export function chronology(b: Battle, fires: FiresFile | null, t: string): ChronoEvent[] {
  const ev: ChronoEvent[] = [];
  for (const l of b.localities) {
    l.history.slice(1).forEach((h, i) => ev.push({ date: h.since, kind: "localité", declared_by: "independent",
      text: `${l.name} : ${STATUS_FR[l.history[i].status]} → ${STATUS_FR[h.status]} (carte du front)` }));
  }
  for (const o of b.osint) ev.push({ date: o.date.slice(0, 10), kind: "osint", text: o.title, declared_by: o.declared_by, url: o.url });
  for (const f of fires?.points ?? []) {
    if (distKm([f.lon, f.lat], b.center) <= 2 * b.radius_km) {
      ev.push({ date: f.date, kind: "feu", declared_by: "independent", text: `Feu détecté par satellite (${fmt(f.frp)} MW)` });
    }
  }
  return ev.filter((e) => e.date <= t).sort((a, z) => (a.date < z.date ? 1 : a.date > z.date ? -1 : 0));
}

export function claimsVsMap(b: Battle) {
  const out: { date: string; claim: string; declared_by: string; locality: string; status_on_map: Status | null; url: string }[] = [];
  for (const o of b.osint) {
    if (!CLAIM.test(o.title)) continue;
    const low = o.title.toLowerCase();
    const loc = (b.localities as Loc[]).find((l) => [l.name, ...(l.aliases ?? [])].some((a) => low.includes(a.toLowerCase())));
    if (!loc) continue;
    const date = o.date.slice(0, 10);
    out.push({ date, claim: o.title, declared_by: o.declared_by, locality: loc.name, status_on_map: localityStatusAt(loc, date), url: o.url });
  }
  return out;
}

/** Localité qui donne son nom à la bataille (à défaut la première). */
export function mainLocality(b: Battle): Locality | null {
  const first = b.name.split(/[–(-]/)[0].trim().toLowerCase();
  return b.localities.find((l) => l.name.toLowerCase() === first) ?? b.localities[0] ?? null;
}

const MS_WEEK = 7 * 86_400_000;
export interface BattleKpi { gained: number; lost: number; gained4w: number; lost4w: number }

/** Surfaces gagnées (avancée russe) et perdues (reprise ukrainienne) dans la zone affichée, depuis `since` et sur 4 semaines. */
export function battleKpi(bf: BattleFrames | null, since: string, t: string): BattleKpi {
  const out = { gained: 0, lost: 0, gained4w: 0, lost4w: 0 };
  const recent = new Date(Date.parse(`${t}T00:00:00Z`) - 4 * MS_WEEK).toISOString().slice(0, 10);
  for (const f of bf?.frames ?? []) {
    if (f.date <= since || f.date > t) continue;
    const g = areaKm2(f.gained);
    const l = areaKm2(f.lost);
    out.gained += g; out.lost += l;
    if (f.date > recent) { out.gained4w += g; out.lost4w += l; }
  }
  const r = (x: number) => Math.round(x * 10) / 10;
  return { gained: r(out.gained), lost: r(out.lost), gained4w: r(out.gained4w), lost4w: r(out.lost4w) };
}

export function localityFeatures(b: Battle, t: string): GeoJSON.FeatureCollection {
  return { type: "FeatureCollection", features: b.localities.map((l) => {
    const st = localityStatusAt(l, t);
    return { type: "Feature", geometry: { type: "Point", coordinates: [l.lon, l.lat] },
      properties: { name: l.name, status: st ? STATUS_FR[st] : "pas de donnée", color: st ? STATUS_COLOR[st] : "#8a8f96" } };
  }) };
}

export const BATTLE_POINT_LAYERS: LayerSpecification[] = [
  { id: "battle-loc-dot", type: "circle", source: "battle-loc",
    paint: { "circle-radius": 6.5, "circle-color": ["get", "color"], "circle-stroke-color": "#fff", "circle-stroke-width": 2,
             "circle-color-transition": { duration: 400, delay: 0 } } },
  { id: "battle-loc-label", type: "symbol", source: "battle-loc",
    layout: {
      "text-field": ["format", ["get", "name"], { "text-font": ["literal", FONT_BOLD] }, "\n", {},
                     ["get", "status"], { "font-scale": 0.78, "text-color": ["get", "color"] }],
      "text-font": FONT, "text-size": 14, "text-anchor": "bottom", "text-offset": [0, -0.9], "text-padding": 3,
      "text-max-width": 12, "text-allow-overlap": true, // 3 à 5 localités clés : toujours lisibles
    },
    paint: { "text-color": "#fff", "text-halo-color": "rgba(6,9,13,.92)", "text-halo-width": 1.6 } },
  // marqueurs DeepStateMap (nombreux) : plus petits, masqués s'ils se chevauchent, grands échelons placés d'abord
  { id: DS_UNITS_LAYER, type: "symbol", source: "battle-units", filter: ["==", ["get", "origin"], "deepstate"],
    layout: { "icon-image": ["get", "icon"], "icon-size": ["interpolate", ["linear"], ["zoom"], 9, 0.46, 12, 0.62],
              "icon-allow-overlap": false, "icon-padding": 1, "symbol-sort-key": ["get", "rank"] },
    paint: { "icon-opacity": 0.92 } },
  { id: "battle-units", type: "symbol", source: "battle-units", filter: ["!=", ["get", "origin"], "deepstate"],
    // toujours affichées ; les étiquettes (fond de carte, localités) s'écartent pour elles
    layout: { "icon-image": ["get", "icon"], "icon-size": 0.72, "icon-allow-overlap": true, "icon-ignore-placement": false, "icon-padding": 2,
              "symbol-sort-key": ["get", "rank"] } },
];

/** Rasterise un symbole SVG d'unité en ImageData (2x) pour `addImage` ; null sans canvas (tests). */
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

function areaSvg(b: Battle, t: string): string {
  const s = b.series;
  if (s.length < 2) return `<p class="src">Pas assez de semaines pour une courbe.</p>`;
  const max = Math.max(...s.map((x) => x.occupied_km2 + x.contested_km2), 1);
  const X = (i: number) => (i / (s.length - 1)) * 100;
  const Y = (v: number) => 60 - (v / max) * 56;
  const path = (k: (x: Battle["series"][number]) => number) =>
    `M0,60 ${s.map((x, i) => `L${X(i).toFixed(2)},${Y(k(x)).toFixed(2)}`).join(" ")} L100,60 Z`;
  const ci = s.reduce((acc, x, i) => (x.snapshot <= t ? i : acc), -1);
  const cur = ci >= 0 ? s[ci] : null;
  return `<svg class="tw-area" viewBox="0 0 100 60" preserveAspectRatio="none" role="img"
      aria-label="Surface occupée et contestée dans la zone, par semaine">
      <path d="${path((x) => x.occupied_km2 + x.contested_km2)}" fill="rgba(217,180,106,.45)"/>
      <path d="${path((x) => x.occupied_km2)}" fill="rgba(232,67,47,.75)"/>
      ${ci >= 0 ? `<line x1="${X(ci)}" x2="${X(ci)}" y1="0" y2="60" stroke="#fff" stroke-width=".6" vector-effect="non-scaling-stroke"/>` : ""}</svg>
    <p class="src">${cur ? `Semaine du ${fmtDate(cur.snapshot)} : <b class="ru">${fmt(cur.occupied_km2)} km² occupés</b>, ${fmt(cur.contested_km2)} km² contestés sur ${fmt(b.area_km2)} km²` : "Avant le début du suivi."} — ${SOURCE_FRONT}.</p>`;
}

function unitCard(u: Unit): string {
  const ds = u.origin === "deepstate";
  return `<div class="tw-unit-card"><button type="button" class="close" data-close-unit aria-label="Fermer">×</button>
    <b class="${u.side === "UA" ? "ua" : "ru"}">${u.side === "UA" ? "Ukraine" : "Russie"}</b> · ${escapeHtml(u.unit)}
    <dl><dt>Type, échelon</dt><dd>${escapeHtml(u.kind)}, ${escapeHtml(u.echelon)}</dd>
      ${u.parent ? `<dt>Rattachement</dt><dd>${escapeHtml(u.parent)}</dd>` : ""}
      <dt>Secteur indicatif</dt><dd>${escapeHtml(u.anchor_label)}</dd>
      <dt>Présence</dt><dd>${ds ? "dans la zone " : ""}depuis le ${fmtDate(u.start)}${u.end ? ` jusqu'au ${fmtDate(u.end)}` : ""}</dd>
      <dt>Confiance</dt><dd>${escapeHtml(u.confidence)}${u.origin === "osint" ? " (relevé automatique)" : ds ? " (marqueur DeepStateMap, relevé automatique)" : ""}</dd>
      <dt>Déclaré par</dt><dd>${declaredByLabel(u.declared_by)}</dd></dl>
    ${u.note ? `<p class="src">${escapeHtml(u.note)}</p>` : ""}
    <p class="src"><a href="${escapeHtml(u.source.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(u.source.name)}</a></p></div>`;
}

export function unitTip(u: Unit): string {
  if (u.origin === "deepstate") {
    return `<b class="ru">Russie</b> · ${escapeHtml(u.unit)}${u.parent ? `<br/><span class="muted">Rattachement : ${escapeHtml(u.parent)}</span>` : ""}<br/>
      <span class="muted">Dans la zone depuis le ${fmtDate(u.start)}${u.end ? ` jusqu'au ${fmtDate(u.end)}` : ""} · ${DS_POSITION_NOTE}</span><br/>
      <span class="muted">${escapeHtml(u.source.name)} — ${declaredByLabel(u.declared_by)}</span>`;
  }
  return `<b class="${u.side === "UA" ? "ua" : "ru"}">${u.side === "UA" ? "Ukraine" : "Russie"}</b> · ${escapeHtml(u.unit)}<br/>
    <span class="muted">${escapeHtml(u.anchor_label)} · confiance ${escapeHtml(u.confidence)}</span><br/>
    <span class="muted">Déclaré ${declaredByLabel(u.declared_by)} — ${escapeHtml(u.source.name)}</span>`;
}

function sourcingNote(units: Unit[]): string {
  const ru = units.filter((u) => u.side === "RU");
  const byUa = ru.filter((u) => u.declared_by === "UA").length;
  const byRu = ru.filter((u) => u.declared_by === "RU").length;
  const ds = new Set(ru.filter((u) => u.origin === "deepstate").map((u) => u.ru_id)).size;
  return `Positions indicatives par secteur, pas de positions précises. Unités russes : ${byUa} de sources ukrainiennes, ${byRu} de sources russes` +
    (ds ? `, ${ds} d'après les marqueurs de DeepStateMap (source indépendante, ${DS_POSITION_NOTE}, à moins de deux rayons du centre). ` +
      "DeepStateMap ne publie pas de positions d'unités ukrainiennes : celles-ci ne viennent que de saisies sourcées." : ".");
}

const signed = (n: number, cls: string) => `<b class="${cls}">${n > 0 ? "+" : ""}${fmt(n)} km²</b>`;

/** Cartouche principal (position fixe à droite de l'écran) : statut, km² gagnés/perdus depuis le début du suivi et sur 4 semaines. */
export function kpiCartouche(b: Battle, t: string, k: BattleKpi): string {
  const main = mainLocality(b);
  const st = main ? localityStatusAt(main, t) : null;
  return `<div class="tw-kpi-card">
    <header><b>${escapeHtml(shortName(b.name))}</b>${main ? `<span class="st" style="--c:${st ? STATUS_COLOR[st] : "#8a8f96"}">${escapeHtml(main.name)} : ${st ? STATUS_FR[st] : "pas de donnée"}</span>` : ""}</header>
    <table><thead><tr><th></th><th>Avancée russe</th><th>Reprise ukr.</th></tr></thead><tbody>
      <tr><th>Depuis le ${fmtDate(b.since)}</th><td>${signed(k.gained, "ru")}</td><td>${signed(k.lost, "ua")}</td></tr>
      <tr><th>4 dernières semaines</th><td>${signed(k.gained4w, "ru")}</td><td>${signed(k.lost4w, "ua")}</td></tr></tbody></table>
    <small>Zone de ${fmt(2 * b.radius_km)} km autour du centre · calcul de l'Observatoire sur ${SOURCE_FRONT}</small></div>`;
}

function kpisHtml(b: Battle, t: string): string {
  const cur = [...b.series].reverse().find((x) => x.snapshot <= t);
  const by = `<small>DeepStateMap</small>`;
  return `
    <div class="kpi"><b class="ru">${cur ? `${fmt(cur.occupied_km2)} km²` : "—"}</b><span>occupés dans la zone</span>${by}</div>
    <div class="kpi"><b>${cur ? `${fmt(cur.contested_km2)} km²` : "—"}</b><span>contestés</span>${by}</div>
    <div class="kpi"><b class="${(b.tempo_4w ?? 0) > 0 ? "ru" : (b.tempo_4w ?? 0) < 0 ? "ua" : ""}">${escapeHtml(tempoLabel(b.tempo_4w).replace(/ \(.*\)$/, ""))}</b><span>rythme, 4 semaines</span>${by}</div>`;
}

function legendHtml(frameDate: string | null): string {
  return `<ul>
    <li><i class="lg-front"></i>Ligne de front (contact)</li>
    <li><i class="lg-occ"></i>Sous contrôle russe</li>
    <li><i class="lg-cont"></i>Zone contestée</li>
    <li><i class="lg-gain"></i>Avancée russe de la semaine</li>
    <li><i class="lg-lost"></i>Reprise ukrainienne de la semaine</li>
    <li><i class="lg-unit ua"></i><i class="lg-unit ru"></i>Unités UA / RU (secteur indicatif ; petits losanges : ${DS_POSITION_NOTE})</li></ul>
    <p>${frameDate ? `Carte du front au ${fmtDate(frameDate)} · ${SOURCE_FRONT}` : "Pas d'image du front à cette date pour cette zone."}</p>`;
}

function drawerHtml(b: Battle, s: TwinState, units: Unit[], fires: FiresFile | null, picked: Unit | null): string {
  const here = unitsAt(units, s.t);
  const chrono = chronology(b, fires, s.t).slice(0, 25);
  const claims = claimsVsMap(b);
  const side = (k: "UA" | "RU") => here.filter((u) => u.side === k).sort((a, z) => unitRank(a) - unitRank(z)).map((u) =>
    `<li><button type="button" data-unit="${units.indexOf(u)}">${escapeHtml(u.unit)}</button> <span class="muted">${escapeHtml(u.confidence)} · ${
      u.origin === "deepstate" ? `DeepStateMap, depuis le ${fmtDate(u.start)}` : declaredByLabel(u.declared_by)}</span></li>`).join("");
  return `
    <button type="button" class="tw-back" data-exit>← Vue d'ensemble</button>
    <h2>${escapeHtml(b.name)} <span class="muted">· ${fmtDate(s.t)}</span></h2>
    <p class="src">${escapeHtml(b.summary)} Suivie depuis le ${fmtDate(b.since)}.</p>
    ${picked ? unitCard(picked) : ""}
    <h3>Contrôle de la zone</h3>${areaSvg(b, s.t)}
    <p>Rythme (4 semaines) : <b>${escapeHtml(tempoLabel(b.tempo_4w))}</b> <span class="muted">· DeepStateMap</span></p>
    <h3>Forces en présence à cette date</h3>
    <p class="src">${escapeHtml(sourcingNote(units))}</p>
    <div class="tw-forces"><div><b class="ua">Ukraine</b><ul>${side("UA") || "<li class='muted'>aucune saisie</li>"}</ul></div>
      <div><b class="ru">Russie</b><ul>${side("RU") || "<li class='muted'>aucune saisie</li>"}</ul></div></div>
    <h3>Revendiqué / mesuré</h3>
    ${claims.length ? `<ul class="tw-claims">${claims.map((c) => `<li><span class="muted">${fmtDate(c.date)} · ${declaredByLabel(c.declared_by)}</span><br/>
      « <a href="${escapeHtml(c.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(c.claim)}</a> »<br/>
      Carte du front ce jour-là : ${escapeHtml(c.locality)} <b>${c.status_on_map ? STATUS_FR[c.status_on_map] : "pas de donnée"}</b></li>`).join("")}</ul>`
      : `<p class="src">Aucune annonce de prise ou de libération d'une localité clé dans le fil récent.</p>`}
    <h3>Chronologie</h3>
    ${chrono.length ? `<ol class="tw-chrono">${chrono.map((e) => `<li class="k-${e.kind === "localité" ? "loc" : e.kind}"><time>${fmtDate(e.date)}</time>
      ${e.url ? `<a href="${escapeHtml(e.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(e.text)}</a>` : escapeHtml(e.text)}
      <span class="muted">${declaredByLabel(e.declared_by)}</span></li>`).join("")}</ol>` : `<p class="src">Rien avant cette date.</p>`}`;
}

/** Caméra d'une bataille : inclinée, cadrée sur la zone (le relief se lit en oblique). */
export function battleCamera(b: Pick<Battle, "center" | "radius_km">): Camera {
  return { lon: b.center[0], lat: b.center[1] - 0.05, zoom: 10.3 - Math.log2(b.radius_km / 16), pitch: 56, bearing: -10 };
}

export function createBattleLens(): Lens {
  let ctx: LensContext | null = null;
  let battles: BattlesFile | null = null;
  let forces: ForcesFile | null = null;
  let fires: FiresFile | null = null;
  let bf: BattleFrames | null = null;
  let current: string | null = null;
  let shown: string | null | undefined;
  let picked: Unit | null = null;
  let before: Camera | null = null;
  let token = 0;
  let fader: ReturnType<typeof createFader> | null = null;
  const offs: (() => void)[] = [];
  const icons = new Set<string>();

  const units = () => (current && forces?.battles[current]) || [];
  const battle = () => battles?.battles.find((b) => b.id === current) ?? null;

  const ensureIcons = async (us: Unit[]) => {
    for (const u of us) {
      const ic = unitIcon(u);
      if (icons.has(ic.id)) continue;
      icons.add(ic.id);
      const data = await rasterize(ic.url);
      if (data && ctx) ctx.scene.addImage(ic.id, data, 2);
    }
  };
  const drawPoints = (b: Battle, t: string) => {
    if (!ctx) return;
    const us = units();
    void ensureIcons(us).then(() => {
      if (!ctx || current !== b.id) return;
      ctx.scene.setSource("battle-units", unitFeatures(us, ctx.store.get().t));
      ctx.scene.addLayers(BATTLE_POINT_LAYERS.slice(2));
    });
    ctx.scene.setSource("battle-loc", localityFeatures(b, t));
    // au-dessus des villes du fond de carte : celles-ci s'écartent des localités clés
    ctx.scene.addLayers(BATTLE_POINT_LAYERS.slice(0, 2), "lbl-places-abroad");
    ctx.scene.setFilter(BEFORE_LABELS, placesFilter(b.localities.map((l) => l.name)));
  };
  const renderUi = () => {
    const b = battle();
    if (!ctx || !b) return;
    const s = ctx.store.get();
    ctx.ui.setTitle(shortName(b.name), true);
    ctx.ui.setKpis(kpisHtml(b, s.t));
    const f = battleFrame(bf, b.id, s.t);
    ctx.ui.setLegend(legendHtml(f?.date ?? null));
    ctx.ui.drawer.innerHTML = drawerHtml(b, s, units(), fires, picked);
    // position fixe à l'écran (et non ancrée au terrain) : le cartouche ne cache plus le sud de la zone
    ctx.ui.setCard(kpiCartouche(b, s.t, battleKpi(bf, b.since, s.t)));
  };
  const show = (t: string) => {
    if (!ctx || !fader) return;
    const f = battleFrame(bf, current ?? "", t);
    if ((f?.date ?? null) === shown) return;
    shown = f?.date ?? null;
    fader.show(frontFeatures(f));
  };
  const clearMap = () => {
    fader?.clear();
    shown = undefined;
    ctx?.scene.removeLayers(BATTLE_POINT_LAYERS.map((l) => l.id));
    ctx?.scene.removeLayers([VIGNETTE_LAYER.id]);
    ctx?.scene.setFilter(BEFORE_LABELS, placesFilter());
    ctx?.ui.setCard(null);
    ctx?.ui.tip(null);
  };
  const enter = async (id: string) => {
    if (!ctx) return;
    const my = ++token;
    if (!current) before = ctx.scene.camera();
    if (current && current !== id) clearMap();
    current = id;
    picked = null;
    const b = battle();
    if (!b) return;
    const s = ctx.store.get();
    if (s.t < b.since) ctx.store.set({ t: b.since }, { replace: true });
    ctx.scene.flyTo(battleCamera(b), { terrain: TERRAIN_BATTLE, duration: 2600 });
    bf = null;
    // vignette au-dessus des données (le bord du cercle de découpe s'estompe), sous les étiquettes et symboles
    ctx.scene.setSource("battle-vignette", vignetteFeatures(b.center, 2 * b.radius_km));
    ctx.scene.addLayers([VIGNETTE_LAYER]);
    drawPoints(b, ctx.store.get().t);
    renderUi();
    const loaded = await ctx.frames.battle(id);
    if (my !== token || current !== id || !ctx) return; // une autre bataille a été choisie entre-temps
    bf = loaded;
    show(ctx.store.get().t);
    renderUi();
  };
  const exit = () => {
    if (!ctx) return;
    token++;
    current = null; bf = null; picked = null;
    clearMap();
    const back = before ?? DEFAULT_CAM;
    ctx.scene.flyTo({ ...back, pitch: Math.min(back.pitch, 45) }, { terrain: TERRAIN_OVERVIEW, duration: 2000 });
  };
  const pick = (u: Unit | null) => {
    picked = u;
    renderUi();
    if (u) ctx?.ui.openDrawer(true);
  };
  const onClick = (e: Event) => {
    const el = e.target as HTMLElement;
    if (!ctx || !current) return;
    if (el.closest("[data-exit]")) ctx.store.set({ battle: null });
    else if (el.closest("[data-close-unit]")) pick(null);
    else {
      const u = el.closest<HTMLElement>("[data-unit]");
      if (u) pick(units()[Number(u.dataset.unit)] ?? null);
    }
  };
  const onKey = (e: KeyboardEvent) => {
    if (e.key === "Escape" && ctx && current && !document.querySelector(".twin.drawer-open")) ctx.store.set({ battle: null });
  };

  return {
    id: "bataille",
    label: "Bataille",
    async activate(c) {
      ctx = c;
      [battles, forces, fires] = await Promise.all([
        loadJSON<BattlesFile>("battles/battles.json").catch(() => null),
        loadJSON<ForcesFile>("battles/forces.json").catch(() => null),
        loadJSON<FiresFile>("firms/fires.json").catch(() => null),
      ]);
      fader = createFader(c.scene, "battle", BATTLE_STYLE, VIGNETTE_LAYER.id); // données sous la vignette
      c.ui.drawer.addEventListener("click", onClick);
      window.addEventListener("keydown", onKey);
      const unitAt = (e: { features?: { properties: Record<string, unknown> }[] }) =>
        units()[Number(e.features?.[0]?.properties.idx ?? -1)] ?? null;
      for (const layer of UNIT_LAYERS) {
        offs.push(
          c.scene.onLayer("mousemove", layer, (e) => {
            const u = unitAt(e);
            c.scene.setCursor(u ? "pointer" : "");
            const p = e.lngLat ? c.scene.project([e.lngLat.lng, e.lngLat.lat]) : null;
            c.ui.tip(u ? unitTip(u) : null, p ?? undefined);
          }),
          c.scene.onLayer("mouseleave", layer, () => { c.scene.setCursor(""); c.ui.tip(null); }),
          c.scene.onLayer("click", layer, (e) => pick(unitAt(e))),
        );
      }
      const s = c.store.get();
      if (s.battle) await enter(s.battle);
    },
    async update(s, prev) {
      if (s.battle !== prev.battle) {
        if (s.battle) await enter(s.battle); else exit();
        return;
      }
      if (current && s.t !== prev.t) {
        show(s.t);
        const b = battle();
        if (b && ctx) {
          ctx.scene.setSource("battle-loc", localityFeatures(b, s.t));
          ctx.scene.setSource("battle-units", unitFeatures(units(), s.t));
          void ensureIcons(units());
        }
        renderUi();
      }
    },
    deactivate() {
      exit();
      offs.splice(0).forEach((f) => f());
      ctx?.ui.drawer.removeEventListener("click", onClick);
      window.removeEventListener("keydown", onKey);
      ctx = null;
    },
  };
}
