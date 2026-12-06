/** Lentille Front : ligne de contact, voile du territoire occupé, zone contestée, changements de la semaine, batailles. */
import type { LayerSpecification } from "maplibre-gl";
import { byIntensity, tempoLabel, type BattlesFile } from "../../battles/battles";
import { solid, type Change, type LocalitiesFile } from "../../battles/localities";
import { loadJSON } from "../../data";
import { sectorTempo, type WeeklyFile } from "../../front/tempo";
import { escapeHtml, fmt, fmtDate } from "../../labels";
import { FONT_BOLD } from "../basemap";
import { frameAt, type OverviewFrame } from "../frames";
import { createFader, frontFeatures, OVERVIEW_STYLE, PALETTE } from "../layers";
import { mountCartouches } from "../overlays";
import type { TwinState } from "../state";
import type { Lens, LensContext } from "./types";

export const STATUS_FR: Record<string, string> = { ukrainienne: "contrôle ukrainien", contestée: "contestée", occupée: "occupée" };
export const STATUS_COLOR: Record<string, string> = { ukrainienne: PALETTE.ua, contestée: PALETTE.contested, occupée: PALETTE.ru };
export const SOURCE_FRONT = "DeepStateMap (source indépendante)";

export function weekChanges(loc: Pick<LocalitiesFile, "weeks"> | null, frameDate: string | null): Change[] {
  if (!loc || !frameDate) return [];
  return loc.weeks.find((w) => w.snapshot === frameDate)?.changes ?? [];
}

/** Nom en alphabet latin (le répertoire OSM porte le nom ukrainien en cyrillique dans `name`). */
export const locName = (c: Pick<Change, "name" | "name_en">) => c.name_en || c.name;

/** Points de la ligne de front, échantillonnés (au plus `max`) : obstacles pour le placement des cartouches. */
export function frontlineSamples(ml: number[][][] | undefined, max = 1500): [number, number][] {
  const all = (ml ?? []).flat();
  const step = Math.max(1, Math.ceil(all.length / max));
  return all.filter((_, i) => i % step === 0).map((p) => [p[0], p[1]]);
}

/** Localités ayant changé de mains (sans les allers-retours) : un point par localité, statut d'arrivée. */
export function changeFeatures(changes: Change[]): GeoJSON.FeatureCollection {
  return { type: "FeatureCollection", features: solid(changes).map((c) => ({
    type: "Feature", geometry: { type: "Point", coordinates: [c.lon, c.lat] },
    properties: { name: locName(c), to: c.to, from: c.from, color: STATUS_COLOR[c.to] ?? "#999" },
  })) };
}

export const LOC_LAYERS: LayerSpecification[] = [
  { id: "front-loc-dot", type: "circle", source: "front-loc",
    paint: { "circle-radius": 5, "circle-color": ["get", "color"], "circle-stroke-color": "#fff", "circle-stroke-width": 1.5,
             "circle-pitch-alignment": "map" } },
  { id: "front-loc-label", type: "symbol", source: "front-loc", minzoom: 6.5,
    layout: { "text-field": ["get", "name"], "text-font": FONT_BOLD, "text-size": 12, "text-offset": [0, 1.1],
              "text-anchor": "top", "text-padding": 4, "text-optional": true },
    paint: { "text-color": "#fff", "text-halo-color": "rgba(6,9,13,.9)", "text-halo-width": 1.5 } },
];

export interface FrontKpis { occupied: number | null; week: { ru: number; ua: number } | null; net4w: number | null }

/** Chiffres clés à la date de l'image : surface occupée, bilan de la semaine, solde moyen sur 4 semaines. */
export function frontKpis(weekly: WeeklyFile | null, frameDate: string | null): FrontKpis {
  const ws = weekly && frameDate ? weekly.weeks.filter((w) => w.snapshot <= frameDate) : [];
  const last = ws.at(-1);
  if (!last) return { occupied: null, week: null, net4w: null };
  const d = last.delta_km2;
  const four = ws.slice(-4).filter((w) => w.delta_km2);
  const net4w = four.length ? Math.round((four.reduce((a, w) => a + w.delta_km2!.ru_gain - w.delta_km2!.ua_gain, 0) / four.length) * 10) / 10 : null;
  return { occupied: last.occupied_km2, week: d ? { ru: d.ru_gain, ua: d.ua_gain } : null, net4w };
}

const signed = (n: number) => `${n > 0 ? "+" : n < 0 ? "−" : ""}${fmt(Math.abs(n))}`;

export function kpisHtml(k: FrontKpis): string {
  const by = `<small>DeepStateMap</small>`;
  return `
    <div class="kpi"><b>${k.occupied == null ? "—" : `${fmt(Math.round(k.occupied))} km²`}</b><span>sous contrôle russe</span>${by}</div>
    <div class="kpi"><b>${k.week ? `<span class="ru">+${fmt(k.week.ru)}</span> / <span class="ua">−${fmt(k.week.ua)}</span> km²` : "—"}</b><span>avancée russe / reprise ukr., semaine</span>${by}</div>
    <div class="kpi"><b class="${(k.net4w ?? 0) > 0 ? "ru" : (k.net4w ?? 0) < 0 ? "ua" : ""}">${k.net4w == null ? "—" : `${signed(k.net4w)} km²/sem.`}</b><span>solde moyen, 4 semaines</span>${by}</div>`;
}

export function legendHtml(frameDate: string | null): string {
  return `<ul>
    <li><i class="lg-front"></i>Ligne de front (contact)</li>
    <li><i class="lg-occ"></i>Sous contrôle russe</li>
    <li><i class="lg-cont"></i>Zone contestée</li>
    <li><i class="lg-gain"></i>Avancée russe de la semaine</li>
    <li><i class="lg-lost"></i>Reprise ukrainienne de la semaine</li></ul>
    <p>${frameDate ? `Carte du front au ${fmtDate(frameDate)} · ${SOURCE_FRONT}` : "<b>Pas de données du front à cette date</b> (premier instantané : 3 avril 2022)."}</p>`;
}

function drawerHtml(s: TwinState, frameDate: string | null, weekly: WeeklyFile | null, changes: Change[], battles: BattlesFile | null): string {
  const tempo = weekly && frameDate ? sectorTempo({ weeks: weekly.weeks.filter((w) => w.snapshot <= frameDate) }).slice(0, 6) : [];
  const moved = solid(changes);
  const bs = battles ? byIntensity(battles.battles) : [];
  return `
    <h2>Front <span class="muted">· ${fmtDate(s.t)}</span></h2>
    <p class="src">${frameDate ? `Carte du front au ${fmtDate(frameDate)} — ${SOURCE_FRONT}.` : "Pas de données du front à cette date (premier instantané : 3 avril 2022)."}</p>
    <h3>Grandes batailles</h3>
    <ul class="tw-battles">${bs.map((b) => `<li><button type="button" data-battle="${escapeHtml(b.id)}">
      <b>${escapeHtml(b.name)}</b><span class="muted">${escapeHtml(tempoLabel(b.tempo_4w))} · DeepStateMap</span></button></li>`).join("")}</ul>
    <h3>Rythme par secteur <span class="muted">(moyenne 4 semaines)</span></h3>
    ${tempo.length ? `<table class="tw-table"><tbody>${tempo.map((x) =>
      `<tr><td>${escapeHtml(x.sector)}</td><td class="num ${x.net_4w > 0 ? "ru" : x.net_4w < 0 ? "ua" : ""}">${x.net_4w > 0 ? "+" : ""}${fmt(x.net_4w)} km²/sem.</td></tr>`).join("")}</tbody></table>
      <p class="src">Solde net : avancée russe (+) ou reprise ukrainienne (−). Calcul de l'Observatoire sur les cartes ${SOURCE_FRONT}.</p>` : `<p class="src">Pas de bilan hebdomadaire à cette date.</p>`}
    <h3>Localités ayant changé de mains cette semaine</h3>
    ${moved.length ? `<ul class="tw-list">${moved.slice(0, 12).map((c) =>
      `<li>${escapeHtml(locName(c))} <span class="muted">${escapeHtml(STATUS_FR[c.from])} → <b class="${c.to === "occupée" ? "ru" : c.to === "ukrainienne" ? "ua" : ""}">${escapeHtml(STATUS_FR[c.to])}</b></span></li>`).join("")}</ul>
      ${moved.length > 12 ? `<p class="src">… et ${moved.length - 12} autres.</p>` : ""}<p class="src">Selon les cartes ${SOURCE_FRONT}.</p>` : `<p class="src">Aucune (ou données non disponibles à cette date).</p>`}`;
}

export function createFrontLens(): Lens {
  let ctx: LensContext | null = null;
  let weekly: WeeklyFile | null = null;
  let loc: LocalitiesFile | null = null;
  let battles: BattlesFile | null = null;
  let dates: string[] = [];
  let token = 0;
  let fader: ReturnType<typeof createFader> | null = null;
  let carts: ReturnType<typeof mountCartouches> | null = null;
  let shownDate: string | null | undefined;
  let obstacles: [number, number][] = [];

  const onClick = (e: Event) => {
    const b = (e.target as HTMLElement).closest<HTMLElement>("[data-battle]");
    if (b && ctx) ctx.store.set({ battle: b.dataset.battle! });
  };
  const hideOverview = () => {
    fader?.clear();
    shownDate = undefined;
    ctx?.scene.removeLayers(LOC_LAYERS.map((l) => l.id));
    carts?.remove();
    carts = null;
  };
  const render = async (s: TwinState) => {
    if (!ctx) return;
    const my = ++token;
    if (s.battle) { hideOverview(); return; } // le mode bataille a ses propres couches
    const fd = frameAt(dates, s.t);
    const frame: OverviewFrame | null = fd ? await ctx.frames.overview(fd) : null;
    if (my !== token || !ctx) return;
    const changes = weekChanges(loc, fd);
    const { scene, ui } = ctx;
    if (shownDate !== (frame ? fd : null)) {
      shownDate = frame ? fd : null;
      fader!.show(frontFeatures(frame ? { ...frame.layers, frontline: frame.frontline } : null));
      scene.setSource("front-loc", changeFeatures(changes));
      scene.addLayers(LOC_LAYERS);
    }
    obstacles = frontlineSamples(frame?.frontline);
    if (!carts && battles) carts = mountCartouches(scene, battles.battles, (id) => ctx?.store.set({ battle: id }), () => obstacles);
    ui.setTitle("Front");
    ui.setKpis(kpisHtml(frontKpis(weekly, frame ? fd : null)));
    ui.setLegend(legendHtml(frame ? fd : null));
    ui.drawer.innerHTML = drawerHtml(s, frame ? fd : null, weekly, changes, battles);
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
      fader = createFader(c.scene, "front", OVERVIEW_STYLE);
      c.ui.drawer.addEventListener("click", onClick);
      await render(c.store.get());
    },
    async update(s, prev) {
      if (s.t !== prev.t || s.battle !== prev.battle) await render(s);
    },
    deactivate() {
      ctx?.ui.drawer.removeEventListener("click", onClick);
      hideOverview();
      ctx = null;
    },
  };
}
