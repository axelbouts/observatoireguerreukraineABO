/** Mode bataille : vol de caméra, front animé (fondu), localités clés, forces en présence, chronologie. */
import type { Layer } from "@deck.gl/core";
import { IconLayer, PolygonLayer, ScatterplotLayer, TextLayer } from "@deck.gl/layers";
import { tempoLabel, type Battle, type BattlesFile, type Locality, type Status } from "../../battles/battles";
import { loadJSON } from "../../data";
import { declaredByLabel, escapeHtml, fmt, fmtDate } from "../../labels";
import type { FiresFile } from "../../strikes/fires";
import { frameAt, type BattleFrame, type BattleFrames } from "../frames";
import type { SceneMode } from "../scene";
import type { Camera, TwinState } from "../state";
import { layoutUnits, unitIcon, unitsAt, type ForcesFile, type Unit } from "../units";
import { COLORS, toPolygons } from "./front";
import type { Lens, LensContext } from "./types";

type Loc = Locality & { aliases?: string[] };
const STATUS_FR: Record<Status, string> = { ukrainienne: "contrôle ukrainien", contestée: "contestée", occupée: "occupée" };
const CLAIM = /взял|занял|освобод|захопил|звільн|captur|liberat|\btook\b/i;
const FADE_MS = 300;
/** Le relief MapLibre masquerait les couches posées à l'altitude 0 : on les dessine par-dessus. */
const ON_TOP = { parameters: { depthCompare: "always" as const } };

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

function frameLayers(f: BattleFrame | null, suffix: string, opacity: number, mode: SceneMode): Layer[] {
  return [
    new PolygonLayer({ id: `battle-occupied-${suffix}`, data: toPolygons(f?.occupied), getPolygon: (d: { polygon: number[][][] }) => d.polygon,
      getFillColor: [170, 35, 28, mode === "3d" ? 140 : 170], getLineColor: [255, 107, 91, 230], lineWidthMinPixels: 1.5, opacity,
      extruded: false, ...ON_TOP }),
    new PolygonLayer({ id: `battle-contested-${suffix}`, data: toPolygons(f?.contested), getPolygon: (d: { polygon: number[][][] }) => d.polygon,
      getFillColor: [150, 150, 150, 120], getLineColor: [220, 220, 220, 200], lineWidthMinPixels: 1, opacity, extruded: false, ...ON_TOP }),
  ];
}

function localityLayers(b: Battle, t: string): Layer[] {
  const data = b.localities.map((l) => ({ ...l, st: localityStatusAt(l, t) }));
  const color = (s: Status | null): [number, number, number, number] => (s === "occupée" ? COLORS.ru : s === "contestée" ? COLORS.grey : s ? COLORS.ua : [90, 90, 90, 255]);
  return [
    new ScatterplotLayer({ id: "battle-localities", data, getPosition: (d: Loc) => [d.lon, d.lat], radiusUnits: "pixels", getRadius: 7,
      getFillColor: (d: { st: Status | null }) => color(d.st), stroked: true, getLineColor: [255, 255, 255, 230], lineWidthMinPixels: 2,
      updateTriggers: { getFillColor: t }, transitions: { getFillColor: 400 }, ...ON_TOP }),
    new TextLayer({ id: "battle-localities-label", data, getPosition: (d: Loc) => [d.lon, d.lat], characterSet: "auto",
      getText: (d: { name: string; st: Status | null }) => `${d.name}\n${d.st ? STATUS_FR[d.st] : "pas de donnée"}`,
      getSize: 13, getPixelOffset: [0, -24], getColor: [240, 240, 240, 255], fontFamily: "system-ui, sans-serif",
      outlineWidth: 3, outlineColor: [10, 12, 16, 230], fontSettings: { sdf: true }, updateTriggers: { getText: t }, ...ON_TOP }),
  ];
}

function unitLayer(units: Unit[], t: string, onPick: (u: Unit) => void): Layer {
  return new IconLayer({ id: "battle-units", data: layoutUnits(unitsAt(units, t)), pickable: true,
    getPosition: (d: { position: [number, number] }) => d.position, getIcon: (d: { unit: Unit }) => unitIcon(d.unit),
    sizeUnits: "pixels", getSize: 40, updateTriggers: { getPosition: t }, ...ON_TOP,
    onClick: (info: { object?: { unit: Unit } }) => { if (info.object) onPick(info.object.unit); } }) as unknown as Layer;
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
      <path d="${path((x) => x.occupied_km2 + x.contested_km2)}" fill="rgba(160,160,160,.45)"/>
      <path d="${path((x) => x.occupied_km2)}" fill="rgba(192,57,43,.75)"/>
      ${ci >= 0 ? `<line x1="${X(ci)}" x2="${X(ci)}" y1="0" y2="60" stroke="#fff" stroke-width=".6" vector-effect="non-scaling-stroke"/>` : ""}</svg>
    <p class="src">${cur ? `Semaine du ${fmtDate(cur.snapshot)} : <b class="ru">${fmt(cur.occupied_km2)} km² occupés</b>, ${fmt(cur.contested_km2)} km² contestés sur ${fmt(b.area_km2)} km²` : "Avant le début du suivi."} — DeepStateMap (indépendant).</p>`;
}

function unitCard(u: Unit): string {
  return `<div class="tw-unit-card"><button type="button" class="close" data-close-unit aria-label="Fermer">×</button>
    <b class="${u.side === "UA" ? "ua" : "ru"}">${u.side === "UA" ? "Ukraine" : "Russie"}</b> · ${escapeHtml(u.unit)}
    <dl><dt>Type, échelon</dt><dd>${escapeHtml(u.kind)}, ${escapeHtml(u.echelon)}</dd>
      <dt>Secteur indicatif</dt><dd>${escapeHtml(u.anchor_label)}</dd>
      <dt>Présence</dt><dd>depuis le ${fmtDate(u.start)}${u.end ? ` jusqu'au ${fmtDate(u.end)}` : ""}</dd>
      <dt>Confiance</dt><dd>${escapeHtml(u.confidence)}${u.origin === "osint" ? " (relevé automatique)" : ""}</dd>
      <dt>Déclaré par</dt><dd>${declaredByLabel(u.declared_by)}</dd></dl>
    ${u.note ? `<p class="src">${escapeHtml(u.note)}</p>` : ""}
    <p class="src"><a href="${escapeHtml(u.source.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(u.source.name)}</a></p></div>`;
}

function sourcingNote(units: Unit[]): string {
  const ru = units.filter((u) => u.side === "RU");
  const byUa = ru.filter((u) => u.declared_by === "UA").length;
  const byRu = ru.filter((u) => u.declared_by === "RU").length;
  return `Positions indicatives par secteur, pas de positions précises. Unités russes : ${byUa} de sources ukrainiennes, ${byRu} de sources russes.`;
}

function panelHtml(b: Battle, s: TwinState, units: Unit[], fires: FiresFile | null, picked: Unit | null): string {
  const here = unitsAt(units, s.t);
  const chrono = chronology(b, fires, s.t).slice(0, 25);
  const claims = claimsVsMap(b);
  const side = (k: "UA" | "RU") => here.filter((u) => u.side === k).map((u) =>
    `<li><button type="button" data-unit="${escapeHtml(u.unit)}">${escapeHtml(u.unit)}</button> <span class="muted">${escapeHtml(u.confidence)}</span></li>`).join("");
  return `
    <button type="button" class="tw-back" data-exit>← Théâtre</button>
    <h2>${escapeHtml(b.name)} <span class="muted">· ${fmtDate(s.t)}</span></h2>
    <p class="src">${escapeHtml(b.summary)} Suivie depuis le ${fmtDate(b.since)}.</p>
    ${picked ? unitCard(picked) : ""}
    <h3>Contrôle de la zone</h3>${areaSvg(b, s.t)}
    <p>Rythme (4 semaines) : <b>${escapeHtml(tempoLabel(b.tempo_4w))}</b></p>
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

export function createBattleLens(): Lens {
  let ctx: LensContext | null = null;
  let battles: BattlesFile | null = null;
  let forces: ForcesFile | null = null;
  let fires: FiresFile | null = null;
  let bf: BattleFrames | null = null;
  let current: string | null = null;
  let shown: BattleFrame | null = null;
  let picked: Unit | null = null;
  let before: Camera | null = null;
  let fadeRaf = 0;
  let token = 0;

  const units = () => (current && forces?.battles[current]) || [];
  const battle = () => battles?.battles.find((b) => b.id === current) ?? null;

  const draw = (frameNow: BattleFrame | null, prev: BattleFrame | null, k: number) => {
    const b = battle();
    if (!ctx || !b) return;
    const s = ctx.store.get();
    ctx.scene.setLayers("battle", [
      ...(prev && k < 1 ? frameLayers(prev, "prev", 1 - k, ctx.scene.mode) : []),
      ...frameLayers(frameNow, "cur", prev ? k : 1, ctx.scene.mode),
      ...localityLayers(b, s.t),
      unitLayer(units(), s.t, (u) => { picked = u; renderPanel(); }),
    ]);
  };
  const renderPanel = () => {
    const b = battle();
    if (ctx && b) ctx.panel.innerHTML = panelHtml(b, ctx.store.get(), units(), fires, picked);
  };
  const show = (t: string) => {
    const next = battleFrame(bf, current ?? "", t);
    const prev = shown;
    shown = next;
    cancelAnimationFrame(fadeRaf);
    if (!prev || !next || prev.date === next.date) { draw(next, null, 1); return; }
    const t0 = performance.now();
    const step = (now: number) => {
      const k = Math.min(1, (now - t0) / FADE_MS);
      draw(next, prev, k);
      if (k < 1) fadeRaf = requestAnimationFrame(step);
    };
    fadeRaf = requestAnimationFrame(step);
  };
  const enter = async (id: string) => {
    if (!ctx) return;
    const my = ++token;
    if (!current) before = ctx.scene.camera();
    current = id;
    picked = null;
    shown = null;
    const b = battle();
    if (!b) return;
    const s = ctx.store.get();
    if (s.t < b.since) ctx.store.set({ t: b.since }, { replace: true });
    ctx.scene.flyTo({ lon: b.center[0], lat: b.center[1] - 0.06, zoom: 10.6 - Math.log2(b.radius_km / 16), pitch: 60, bearing: -15 },
                    { terrain: 1.6, duration: 2500 });
    bf = null;
    renderPanel();
    draw(null, null, 1);
    const loaded = await ctx.frames.battle(id);
    if (my !== token || current !== id) return; // une autre bataille a été choisie entre-temps
    bf = loaded;
    show(ctx.store.get().t);
  };
  const exit = () => {
    if (!ctx) return;
    token++;
    cancelAnimationFrame(fadeRaf);
    current = null; bf = null; shown = null; picked = null;
    ctx.scene.setLayers("battle", []);
    ctx.scene.flyTo({ ...(before ?? { lon: 34.0, lat: 48.3, zoom: 5.3, bearing: 0 }), pitch: 0 }, { terrain: 1, duration: 1800 });
  };
  const onClick = (e: Event) => {
    const el = e.target as HTMLElement;
    if (!ctx || !current) return;
    if (el.closest("[data-exit]")) ctx.store.set({ battle: null });
    else if (el.closest("[data-close-unit]")) { picked = null; renderPanel(); }
    else {
      const u = el.closest<HTMLElement>("[data-unit]");
      if (u) { picked = units().find((x) => x.unit === u.dataset.unit) ?? null; renderPanel(); }
    }
  };
  const onKey = (e: KeyboardEvent) => { if (e.key === "Escape" && ctx && current) ctx.store.set({ battle: null }); };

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
      c.panel.addEventListener("click", onClick);
      window.addEventListener("keydown", onKey);
      const s = c.store.get();
      if (s.battle) await enter(s.battle);
    },
    async update(s, prev) {
      if (s.battle !== prev.battle) {
        if (s.battle) await enter(s.battle); else exit();
        return;
      }
      if (current && s.t !== prev.t) { show(s.t); renderPanel(); }
    },
    deactivate() {
      exit();
      ctx?.panel.removeEventListener("click", onClick);
      window.removeEventListener("keydown", onKey);
      ctx = null;
    },
  };
}
