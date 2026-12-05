/** Lentille Front : territoire occupé, zone grise, gains de la semaine, localités ayant changé de mains. */
import type { Layer } from "@deck.gl/core";
import { PolygonLayer, ScatterplotLayer } from "@deck.gl/layers";
import { byIntensity, tempoLabel, type BattlesFile } from "../../battles/battles";
import { PLACE_FR, solid, type Change, type LocalitiesFile } from "../../battles/localities";
import { loadJSON } from "../../data";
import { sectorTempo, type WeeklyFile } from "../../front/tempo";
import { escapeHtml, fmt, fmtDate } from "../../labels";
import { frameAt, type MP, type OverviewFrame } from "../frames";
import type { SceneMode } from "../scene";
import type { TwinState } from "../state";
import type { Lens, LensContext } from "./types";

type RGBA = [number, number, number, number];
export const COLORS: Record<string, RGBA> = {
  occupied: [150, 30, 25, 150], contested: [140, 140, 140, 110], gained: [255, 70, 50, 230], lost: [46, 134, 222, 220],
  ua: [46, 134, 222, 255], ru: [192, 57, 43, 255], grey: [141, 141, 141, 255],
};
const STATUS_FR: Record<string, string> = { ukrainienne: "contrôle ukrainien", contestée: "contestée", occupée: "occupée" };

export const toPolygons = (mp: MP | undefined): { polygon: number[][][] }[] => (mp ?? []).map((polygon) => ({ polygon }));

export function weekChanges(loc: Pick<LocalitiesFile, "weeks"> | null, frameDate: string | null): Change[] {
  if (!loc || !frameDate) return [];
  return loc.weeks.find((w) => w.snapshot === frameDate)?.changes ?? [];
}

const poly = (id: string, data: { polygon: number[][][] }[], fill: RGBA, line: RGBA, height: number, mode: SceneMode) =>
  new PolygonLayer({
    id, data, getPolygon: (d: { polygon: number[][][] }) => d.polygon, getFillColor: fill, getLineColor: line,
    lineWidthMinPixels: 1, stroked: true, filled: true, extruded: mode === "3d" && height > 0,
    getElevation: height, transitions: { getFillColor: 300 },
  });

export function frontLayers(frame: OverviewFrame | null, changes: Change[], mode: SceneMode): Layer[] {
  const l = frame?.layers;
  const moved = solid(changes).map((c) => ({
    ...c, tooltip: `${c.name} (${PLACE_FR[c.place] ?? c.place}) : ${STATUS_FR[c.from]} → ${STATUS_FR[c.to]}`,
  }));
  return [
    poly("front-occupied", toPolygons(l?.occupied), COLORS.occupied, [255, 107, 91, 200], 2000, mode),
    poly("front-contested", toPolygons(l?.contested), COLORS.contested, [200, 200, 200, 160], 0, mode),
    poly("front-gained", toPolygons(l?.gained), COLORS.gained, [255, 120, 100, 255], 0, mode),
    poly("front-lost", toPolygons(l?.lost), COLORS.lost, [120, 180, 240, 255], 0, mode),
    new ScatterplotLayer({
      id: "front-localities", data: moved, pickable: true, radiusUnits: "pixels", getRadius: 6, stroked: true,
      getPosition: (c: Change) => [c.lon, c.lat], getFillColor: (c: Change) => (c.to === "occupée" ? COLORS.ru : c.to === "contestée" ? COLORS.grey : COLORS.ua),
      getLineColor: [15, 18, 22, 255], lineWidthMinPixels: 1.5,
    }),
  ];
}

export function legendHtml(frameDate: string | null): string {
  const sw = (c: RGBA, label: string) => `<li><i class="sw" style="background:rgba(${c.slice(0, 3).join(",")},.9)"></i>${label}</li>`;
  return `<ul class="tw-legend">
    ${sw(COLORS.occupied, "Territoire sous contrôle russe")}${sw(COLORS.contested, "Zone grise / contestée")}
    ${sw(COLORS.gained, "Avancée russe de la semaine")}${sw(COLORS.lost, "Reprise ukrainienne de la semaine")}
    <li><i class="sw dot"></i>Localité ayant changé de mains (point coloré selon le nouveau statut)</li></ul>
    <p class="src">${frameDate ? `Carte du front au ${fmtDate(frameDate)} — DeepStateMap (indépendant)` : "<b>Pas de données du front à cette date</b> (premier instantané : 03/04/2022)."}</p>`;
}

function panelHtml(s: TwinState, frameDate: string | null, weekly: WeeklyFile | null, changes: Change[], battles: BattlesFile | null): string {
  const tempo = weekly && frameDate ? sectorTempo({ weeks: weekly.weeks.filter((w) => w.snapshot <= frameDate) }).slice(0, 6) : [];
  const moved = solid(changes);
  const bs = battles ? byIntensity(battles.battles) : [];
  return `
    <h2>Front <span class="muted">· ${fmtDate(s.t)}</span></h2>
    ${legendHtml(frameDate)}
    <h3>Rythme par secteur <span class="muted">(moyenne 4 semaines)</span></h3>
    ${tempo.length ? `<table class="tw-table"><tbody>${tempo.map((x) =>
      `<tr><td>${escapeHtml(x.sector)}</td><td class="num ${x.net_4w > 0 ? "ru" : x.net_4w < 0 ? "ua" : ""}">${x.net_4w > 0 ? "+" : ""}${fmt(x.net_4w)} km²/sem.</td></tr>`).join("")}</tbody></table>
      <p class="src">Solde net : avancée russe (+) ou reprise ukrainienne (−).</p>` : `<p class="src">Pas de bilan hebdomadaire à cette date.</p>`}
    <h3>Localités ayant changé de mains cette semaine</h3>
    ${moved.length ? `<ul class="tw-list">${moved.slice(0, 12).map((c) =>
      `<li>${escapeHtml(c.name)} <span class="muted">${escapeHtml(STATUS_FR[c.from])} → <b class="${c.to === "occupée" ? "ru" : c.to === "ukrainienne" ? "ua" : ""}">${escapeHtml(STATUS_FR[c.to])}</b></span></li>`).join("")}</ul>
      ${moved.length > 12 ? `<p class="src">… et ${moved.length - 12} autres.</p>` : ""}` : `<p class="src">Aucune (ou données non disponibles à cette date).</p>`}
    <h3>Grandes batailles</h3>
    <ul class="tw-battles">${bs.map((b) => `<li><button type="button" data-battle="${escapeHtml(b.id)}">
      <b>${escapeHtml(b.name)}</b><span class="muted">${escapeHtml(tempoLabel(b.tempo_4w))}</span></button></li>`).join("")}</ul>`;
}

export function createFrontLens(): Lens {
  let ctx: LensContext | null = null;
  let weekly: WeeklyFile | null = null;
  let loc: LocalitiesFile | null = null;
  let battles: BattlesFile | null = null;
  let dates: string[] = [];
  let token = 0;
  const onClick = (e: Event) => {
    const b = (e.target as HTMLElement).closest<HTMLElement>("[data-battle]");
    if (b && ctx) ctx.store.set({ battle: b.dataset.battle! });
  };
  const render = async (s: TwinState) => {
    if (!ctx) return;
    const my = ++token;
    if (s.battle) { ctx.scene.setLayers("lens", []); return; } // le mode bataille a ses propres couches
    const fd = frameAt(dates, s.t);
    const frame = fd ? await ctx.frames.overview(fd) : null;
    if (my !== token || !ctx) return;
    const changes = weekChanges(loc, fd);
    ctx.scene.setLayers("lens", frontLayers(frame, changes, ctx.scene.mode));
    ctx.panel.innerHTML = panelHtml(s, frame ? fd : null, weekly, changes, battles);
  };
  return {
    id: "front",
    label: "Front",
    async activate(c) {
      ctx = c;
      const [idx, w, l, b] = await Promise.all([c.frames.index(), loadJSON<WeeklyFile>("front/weekly.json").catch(() => null),
        loadJSON<LocalitiesFile>("front/localities.json").catch(() => null), loadJSON<BattlesFile>("battles/battles.json").catch(() => null)]);
      dates = idx?.dates ?? [];
      weekly = w; loc = l; battles = b;
      c.panel.addEventListener("click", onClick);
      await render(c.store.get());
    },
    async update(s, prev) {
      if (s.t !== prev.t || s.battle !== prev.battle) await render(s);
    },
    deactivate() {
      ctx?.panel.removeEventListener("click", onClick);
      ctx?.scene.setLayers("lens", []);
      ctx = null;
    },
  };
}
