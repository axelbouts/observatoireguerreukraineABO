/**
 * Indicateurs côté ukrainien, dans le tiroir « Détails » (vue d'ensemble et mode bataille). Aucun symbole sur la carte.
 * - Combats par direction, déclarés par l'état-major ukrainien (front/gs_engagements.json).
 * - Brigades ukrainiennes signalées par direction : sources ukrainiennes publiques, délai ≥ 7 jours, jamais de position
 *   (forces/ua_sectors.json ; le pipeline ne publie rien de plus récent, l'interface filtre aussi sur la date).
 * - Formations ukrainiennes que le ministère russe dit avoir frappées : décomptes par groupement, sans localité
 *   (forces/ru_mod_claims_ua.json).
 * Toutes les fenêtres se terminent à la date de la frise.
 */
import { loadJSON } from "../../data";
import { escapeHtml, fmt, fmtDate } from "../../labels";
import type { TwinState } from "../state";
import { addDays } from "../timeline";
import type { Lens, LensContext } from "./types";

export const UA_SLOT = "ua-indicators";
export const DELAY_DAYS = 7;

export interface DirectionInfo { label: string; sector: string | null; battle: string | null }
export interface GsDay { date: string; total: number | null; by_direction: Record<string, number>; partial: boolean; url: string }
export interface GsFile { source: { name: string; url: string }; declared_by: "UA"; updated: string; directions: Record<string, DirectionInfo>; days: GsDay[] }
export interface UaUnit { unit: string; label: string; first_seen: string; last_seen: string; n_mentions: number; sources: { name: string; url: string; date: string }[] }
export interface UaSectorsFile { updated: string; delay_days: number; cutoff: string; directions_info: Record<string, DirectionInfo>; directions: Record<string, UaUnit[]> }
export interface ModGroup { label: string; sectors: string[]; battles: string[] }
export interface ModDay { date: string; by_group: Record<string, { formations: number; numbered: number }> }
export interface ModFile { updated: string; groups: Record<string, ModGroup>; last_summary: string | null; days: ModDay[] }

/** Clé de direction (« A + B » si l'état-major les annonce ensemble) -> directions élémentaires. */
const parts = (key: string) => key.split(" + ");
const label = (info: Record<string, DirectionInfo> | undefined, key: string) =>
  parts(key).map((k) => info?.[k]?.label ?? k).join(" + ");

/** Jours ≤ t, avec la moyenne glissante sur 7 jours du total (null tant qu'il manque des jours). */
export function totalSeries(days: GsDay[], t: string): { date: string; total: number | null; mean7: number | null }[] {
  const ds = days.filter((d) => d.date <= t);
  return ds.map((d, i) => {
    const win = ds.slice(Math.max(0, i - 6), i + 1).filter((x) => x.date > addDays(d.date, -7) && x.total != null);
    return { date: d.date, total: d.total, mean7: win.length >= 4 ? Math.round((win.reduce((a, x) => a + x.total!, 0) / win.length) * 10) / 10 : null };
  });
}

export interface DirRow { key: string; label: string; last7: number; prev7: number }

/** Attaques par direction : 7 jours jusqu'à t compris, contre les 7 jours précédents. */
export function topDirections(file: Pick<GsFile, "days" | "directions">, t: string, n = 8): DirRow[] {
  const from = addDays(t, -6), prevFrom = addDays(t, -13);
  const by = new Map<string, DirRow>();
  for (const d of file.days) {
    if (d.date < prevFrom || d.date > t) continue;
    for (const [k, v] of Object.entries(d.by_direction)) {
      const r = by.get(k) ?? { key: k, label: label(file.directions, k), last7: 0, prev7: 0 };
      if (d.date >= from) r.last7 += v; else r.prev7 += v;
      by.set(k, r);
    }
  }
  return [...by.values()].filter((r) => r.last7 || r.prev7).sort((a, b) => b.last7 - a.last7 || b.prev7 - a.prev7).slice(0, n);
}

/** Directions de l'état-major rattachées à une bataille. */
export function battleDirections(info: Record<string, DirectionInfo>, battleId: string): string[] {
  return Object.entries(info).filter(([, v]) => v.battle === battleId).map(([k]) => k).sort();
}

/** Attaques par jour sur les directions d'une bataille (clés combinées comprises si l'une en fait partie). */
export function directionSeries(days: GsDay[], dirs: string[], t: string, span = 60): { date: string; n: number }[] {
  const from = addDays(t, -(span - 1));
  return days.filter((d) => d.date >= from && d.date <= t).map((d) => ({
    date: d.date,
    n: Object.entries(d.by_direction).filter(([k]) => parts(k).some((p) => dirs.includes(p))).reduce((a, [, v]) => a + v, 0),
  }));
}

/** Brigades signalées sur ces directions, publiées au plus tard t − 7 jours (double garde : le pipeline retient déjà). */
export function brigadesFor(file: UaSectorsFile, dirs: string[], t: string): (UaUnit & { direction: string })[] {
  const limit = addDays(t, -DELAY_DAYS);
  const out: (UaUnit & { direction: string })[] = [];
  for (const d of dirs) {
    for (const u of file.directions[d] ?? []) {
      const sources = u.sources.filter((s) => s.date <= limit);
      if (u.first_seen > limit || !sources.length) continue;
      out.push({ ...u, sources, last_seen: u.last_seen > limit ? limit : u.last_seen, direction: d });
    }
  }
  return out.sort((a, b) => b.last_seen.localeCompare(a.last_seen) || b.n_mentions - a.n_mentions);
}

export interface ModRow { group: string; label: string; sectors: string[]; d7: number; d30: number; numbered30: number }

/** Formations revendiquées frappées par groupement russe, 7 et 30 jours jusqu'à t. */
export function modCounts(file: ModFile, t: string, groups?: string[]): ModRow[] {
  const f7 = addDays(t, -6), f30 = addDays(t, -29);
  const keys = groups ?? Object.keys(file.groups);
  const rows = keys.map((g) => ({ group: g, label: file.groups[g]?.label ?? g, sectors: file.groups[g]?.sectors ?? [], d7: 0, d30: 0, numbered30: 0 }));
  for (const d of file.days) {
    if (d.date < f30 || d.date > t) continue;
    for (const r of rows) {
      const v = d.by_group[r.group];
      if (!v) continue;
      r.d30 += v.formations;
      r.numbered30 += v.numbered;
      if (d.date >= f7) r.d7 += v.formations;
    }
  }
  return rows;
}

export const modGroupsForBattle = (file: ModFile, battleId: string) =>
  Object.entries(file.groups).filter(([, g]) => g.battles.includes(battleId)).map(([k]) => k);

const GS_LABEL = "déclaré par l'état-major ukrainien";
const UNITS_TITLE = "Brigades ukrainiennes signalées sur cette direction (sources ukrainiennes publiques, délai ≥ 7 jours)";
const MOD_TITLE = "Formations ukrainiennes revendiquées frappées par le ministère russe de la Défense (revendication non vérifiée)";

const delta = (a: number, b: number) => {
  const d = a - b;
  return `<span class="${d > 0 ? "ru" : d < 0 ? "ua" : "muted"}">${d > 0 ? "+" : d < 0 ? "−" : "±"}${fmt(Math.abs(d))}</span>`;
};

function unitList(units: (UaUnit & { direction: string })[], info: Record<string, DirectionInfo>, withDir: boolean): string {
  if (!units.length) return `<p class="src">Aucune brigade nommée avec cette direction dans nos sources (hors 7 derniers jours).</p>`;
  return `<ul class="tw-list tw-ua-units">${units.slice(0, 12).map((u) => `<li><b>${escapeHtml(u.label)}</b>
    <span class="muted">${withDir ? `${escapeHtml(label(info, u.direction))} · ` : ""}${u.first_seen === u.last_seen
      ? escapeHtml(fmtDate(u.last_seen)) : `${escapeHtml(fmtDate(u.first_seen))} → ${escapeHtml(fmtDate(u.last_seen))}`}
    · ${fmt(u.n_mentions)} mention${u.n_mentions > 1 ? "s" : ""} ·
    <a href="${escapeHtml(u.sources[u.sources.length - 1].url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(u.sources[u.sources.length - 1].name)}</a></span></li>`).join("")}</ul>`;
}

function modTable(file: ModFile | null, t: string, groups?: string[]): string {
  if (!file) return `<p class="src">Données indisponibles.</p>`;
  const rows = modCounts(file, t, groups);
  const any = rows.some((r) => r.d30);
  const stale = file.last_summary && file.last_summary < addDays(t, -29);
  return `${any ? `<table class="tw-table tw-ua-mod"><thead><tr><th>Groupement russe</th><th class="num">7 j</th><th class="num">30 j</th></tr></thead><tbody>${rows.map((r) =>
      `<tr><td>« ${escapeHtml(r.label)} » <span class="muted">(${escapeHtml(r.sectors.join(", "))})</span></td><td class="num">${fmt(r.d7)}</td><td class="num">${fmt(r.d30)}</td></tr>`).join("")}</tbody></table>`
    : `<p class="src">Aucune revendication de ce type dans les 30 jours avant le ${escapeHtml(fmtDate(t))}.</p>`}
    <p class="src">Selon la Russie : nombre de formations (brigades, régiments, bataillons…) que le bilan quotidien du ministère
      dit avoir « frappées », par groupement ; ni localités ni désignations conservées.${stale
        ? ` <b>Dernier bilan détaillé publié sur Telegram : ${escapeHtml(fmtDate(file.last_summary!))}</b> (la suite est publiée sur la messagerie MAX, hors de nos sources) ; reculez la frise pour voir la série.` : ""}</p>`;
}

/** Bloc de la vue d'ensemble. Le graphique est dessiné ensuite dans `.tw-ua-chart`. */
export function overviewBlock(gs: GsFile | null, ua: UaSectorsFile | null, mod: ModFile | null, t: string): string {
  const rows = gs ? topDirections(gs, t) : [];
  const series = gs ? totalSeries(gs.days, t) : [];
  const last = series.at(-1);
  const info = { ...(ua?.directions_info ?? {}), ...(gs?.directions ?? {}) };
  const dirs = ua ? Object.keys(ua.directions) : [];
  const byDir = ua ? dirs.map((d) => ({ d, units: brigadesFor(ua, [d], t) })).filter((x) => x.units.length) : [];
  return `<h3>Combats par direction <span class="muted">(${GS_LABEL})</span></h3>
    ${gs && series.length ? `<div class="tw-ua-chart" data-kind="total" aria-label="Combats par jour, moyenne sur 7 jours"></div>
      <p class="src"><span style="color:#9fb0c0">━</span> combats par jour · <span style="color:#4cc9f0">━</span> moyenne sur 7 jours</p>
      <p class="src">${last ? `Le ${escapeHtml(fmtDate(last.date))} : <b>${last.total == null ? "—" : fmt(last.total)}</b> combats${last.mean7 != null ? ` (moyenne 7 jours : ${fmt(last.mean7)})` : ""}.` : ""}
        Selon l'Ukraine (<a href="${escapeHtml(gs.source.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(gs.source.name)}</a>, bilan de 08:00 du lendemain).</p>
      ${rows.length ? `<table class="tw-table tw-ua-dirs"><thead><tr><th>Attaques repoussées</th><th class="num">7 j</th><th class="num">7 j préc.</th><th class="num">écart</th></tr></thead><tbody>${rows.map((r) =>
        `<tr><td>${escapeHtml(r.label)}</td><td class="num">${fmt(r.last7)}</td><td class="num">${fmt(r.prev7)}</td><td class="num">${delta(r.last7, r.prev7)}</td></tr>`).join("")}</tbody></table>
        <p class="src">La somme des directions est inférieure au total des combats publié par l'état-major.</p>` : ""}`
      : `<p class="src">Pas de bilan de l'état-major ukrainien à cette date.</p>`}
    <h3>Brigades ukrainiennes signalées par direction <span class="muted">(sources ukrainiennes publiques, délai ≥ 7 jours)</span></h3>
    ${byDir.length ? `<table class="tw-table tw-ua-sectors"><tbody>${byDir.map((x) => `<tr><td>${escapeHtml(label(info, x.d))}</td>
        <td class="decl">${x.units.slice(0, 6).map((u) => escapeHtml(u.label.replace(/^(\d+)e /, "$1e "))).join(" · ")}${x.units.length > 6 ? ` · +${x.units.length - 6}` : ""}</td></tr>`).join("")}</tbody></table>`
      : `<p class="src">Aucune brigade signalée avant le ${escapeHtml(fmtDate(addDays(t, -DELAY_DAYS)))}.</p>`}
    <p class="src">Brigades nommées avec une direction par l'état-major ou des médias ukrainiens. Aucune position : seulement la direction, et rien de moins de 7 jours.</p>
    <h3>${MOD_TITLE}</h3>${modTable(mod, t)}`;
}

/** Bloc du mode bataille : série des directions de la bataille, brigades signalées, revendications russes. */
export function battleBlock(battleId: string, gs: GsFile | null, ua: UaSectorsFile | null, mod: ModFile | null, t: string): string {
  const info = { ...(ua?.directions_info ?? {}), ...(gs?.directions ?? {}) };
  const dirs = battleDirections(info, battleId);
  const series = gs ? directionSeries(gs.days, dirs, t) : [];
  const n7 = series.filter((d) => d.date > addDays(t, -7)).reduce((a, d) => a + d.n, 0);
  const units = ua ? brigadesFor(ua, dirs, t) : [];
  const names = dirs.map((d) => info[d]?.label ?? d).join(", ");
  return `<h3>Combats sur la direction${dirs.length > 1 ? "s" : ""} ${escapeHtml(names || "—")} <span class="muted">(${GS_LABEL})</span></h3>
    ${dirs.length && series.length ? `<div class="tw-ua-chart" data-kind="battle" aria-label="Attaques par jour sur la direction"></div>
      <p class="src"><span style="color:#4cc9f0">━</span> attaques repoussées par jour (60 jours)</p>
      <p class="src">${fmt(n7)} attaques repoussées en 7 jours jusqu'au ${escapeHtml(fmtDate(t))}, selon l'Ukraine.</p>`
      : `<p class="src">Pas de série de l'état-major pour cette bataille à cette date.</p>`}
    <h3>${UNITS_TITLE}</h3>${ua ? unitList(units, info, dirs.length > 1) : `<p class="src">Données indisponibles.</p>`}
    <p class="src">Aucun symbole sur la carte : une brigade est seulement associée à la direction citée par la source.</p>
    <h3>${MOD_TITLE}</h3>${mod ? modTable(mod, t, modGroupsForBattle(mod, battleId)) : `<p class="src">Données indisponibles.</p>`}`;
}

async function drawChart(el: HTMLElement, xs: string[], ys: (number | null)[][], labels: string[], colors: string[]): Promise<{ destroy(): void }> {
  const { default: uPlot } = await import("uplot");
  await import("uplot/dist/uPlot.min.css");
  const axis = { stroke: "#9aa3ad", grid: { stroke: "#2a3039", width: 1 }, ticks: { stroke: "#2a3039" }, font: "10px system-ui" };
  return new uPlot({
    width: Math.max(260, el.clientWidth || 300), height: 130, legend: { show: false },
    cursor: { points: { size: 6 } }, scales: { x: { time: true } },
    axes: [axis, { ...axis, size: 36 }],
    series: [{ label: "Jour" }, ...labels.map((l, i) => ({ label: l, stroke: colors[i], width: i === labels.length - 1 ? 2 : 1, points: { show: false } }))],
  }, [xs.map((d) => Date.parse(`${d}T12:00:00Z`) / 1000), ...ys] as never, el);
}

export function createUkraineLens(): Lens {
  let ctx: LensContext | null = null;
  let gs: GsFile | null = null, ua: UaSectorsFile | null = null, mod: ModFile | null = null;
  let plot: { destroy(): void } | null = null;
  let token = 0;
  let loading: Promise<void> = Promise.resolve();

  const render = async (s: TwinState) => {
    if (!ctx) return;
    const my = ++token;
    await loading;
    if (my !== token || !ctx) return;
    const slot = ctx.ui.slot(UA_SLOT, "drawer");
    plot?.destroy();
    plot = null;
    slot.innerHTML = `<section class="tw-ua">${s.battle ? battleBlock(s.battle, gs, ua, mod, s.t) : overviewBlock(gs, ua, mod, s.t)}</section>`;
    const el = slot.querySelector<HTMLElement>(".tw-ua-chart");
    if (!el || !gs) return;
    try {
      let p: { destroy(): void };
      if (el.dataset.kind === "total") {
        const ser = totalSeries(gs.days, s.t).slice(-120);
        p = await drawChart(el, ser.map((d) => d.date), [ser.map((d) => d.total), ser.map((d) => d.mean7)],
          ["Combats / jour", "Moyenne 7 j"], ["rgba(159,176,192,.55)", "#4cc9f0"]);
      } else {
        const ser = directionSeries(gs.days, battleDirections({ ...(ua?.directions_info ?? {}), ...gs.directions }, s.battle!), s.t);
        p = await drawChart(el, ser.map((d) => d.date), [ser.map((d) => d.n)], ["Attaques / jour"], ["#4cc9f0"]);
      }
      if (my !== token) p.destroy(); else plot = p;
    } catch { /* graphique facultatif : le tableau reste lisible */ }
  };
  return {
    id: "couche",
    label: "Indicateurs ukrainiens",
    async activate(c) {
      ctx = c;
      // chargement et dessin en arrière-plan : la scène ne les attend pas (fichiers et graphique facultatifs)
      loading = Promise.all([
        loadJSON<GsFile>("front/gs_engagements.json").catch(() => null),
        loadJSON<UaSectorsFile>("forces/ua_sectors.json").catch(() => null),
        loadJSON<ModFile>("forces/ru_mod_claims_ua.json").catch(() => null),
      ]).then(([a, b, m]) => { gs = a; ua = b; mod = m; });
      void render(c.store.get());
    },
    async update(s, prev) {
      if (s.t !== prev.t || s.battle !== prev.battle) await render(s);
    },
    deactivate() {
      token++;
      plot?.destroy();
      plot = null;
      if (ctx) ctx.ui.slot(UA_SLOT, "drawer").innerHTML = "";
      ctx = null;
    },
  };
}
