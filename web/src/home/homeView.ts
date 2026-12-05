import { loadJSON } from "../data";
import { declaredByLabel, escapeHtml, fmt, fmtDate } from "../labels";
import type { View } from "../router";
import { tempoLabel, type BattlesFile } from "../battles/battles";
import { solid, type LocalitiesFile } from "../battles/localities";
import { sectorTempo, type WeeklyFile } from "../front/tempo";
import type { HistoryFile } from "../losses/series";
import { delta } from "../losses/series";
import type { OsintFile } from "../osint/feed";
import type { GeoFile } from "../geopolitics/geo";
import type { StrikesFile } from "../strikes/aggregate";
import { totalsByOblast, type AlertsFile } from "../strikes/regions";
import { pctChange, recentLocalityChanges, shift, strikesWeekOverWeek } from "./summary";

const signed = (n: number | null) => (n == null ? "" : `${n > 0 ? "+" : n < 0 ? "−" : "±"}${Math.abs(n)} %`);
const link = (url: string, text: string) => `<a href="${escapeHtml(url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(text)}</a>`;

function spark(values: number[], w = 120, h = 26): string {
  if (values.length < 2) return "";
  const max = Math.max(1, ...values.map(Math.abs));
  const pts = values.map((v, i) => `${((i / (values.length - 1)) * w).toFixed(1)},${(h / 2 - (v / max) * (h / 2 - 1)).toFixed(1)}`).join(" ");
  return `<svg class="spark" viewBox="0 0 ${w} ${h}" width="${w}" height="${h}" aria-hidden="true"><line x1="0" y1="${h / 2}" x2="${w}" y2="${h / 2}"/><polyline points="${pts}"/></svg>`;
}

export const homeView: View = async (el) => {
  const [weekly, battles, strikes, alerts, gs, osint, geo, geoNames, locs] = await Promise.all([
    loadJSON<WeeklyFile>("front/weekly.json"), loadJSON<BattlesFile>("battles/battles.json"),
    loadJSON<StrikesFile>("strikes/daily.json"), loadJSON<AlertsFile>("strikes/alerts_by_oblast.json"),
    loadJSON<HistoryFile>("losses/ua_gs.json"), loadJSON<OsintFile>("osint/feed.json"), loadJSON<GeoFile>("geopolitics/feed.json"),
    loadJSON<{ features: { properties: { iso: string; fr: string } }[] }>("geo/oblasts.geojson"),
    loadJSON<LocalitiesFile>("front/localities.json"),
  ]);
  const blocks: string[] = [];

  if (weekly?.weeks.length) {
    const last = weekly.weeks[weekly.weeks.length - 1];
    const tempo = sectorTempo(weekly).slice(0, 6);
    blocks.push(`<section class="card"><h3>Front · semaine ${escapeHtml(last.week)}</h3>
      <p>${last.delta_km2 ? `Gains russes <b>${fmt(last.delta_km2.ru_gain)} km²</b> · gains ukrainiens <b>${fmt(last.delta_km2.ua_gain)} km²</b>` : ""}
        <span class="muted">(DeepStateMap, instantané du ${fmtDate(last.snapshot)})</span></p>
      ${locs?.weeks.length ? (() => {
        const w = locs.weeks[0];
        const top = solid(w.changes).filter((c) => c.to !== "contestée").slice(0, 6);
        return `<p>Localités : <b>${fmt(w.ru_gained)}</b> passées sous contrôle russe, <b>${fmt(w.ua_regained)}</b> reprises par l'Ukraine${top.length ? ` — ${top.map((c) => `${escapeHtml(c.name_en || c.name)} (${c.to === "occupée" ? "RU" : "UA"})`).join(", ")}` : ""}.
          <a href="#/batailles">Détail →</a></p>`;
      })() : ""}
      <h4>Axes les plus actifs · moyenne 4 semaines</h4>
      <table class="tbl"><thead><tr><th>Secteur</th><th class="num">Russie</th><th class="num">Ukraine</th><th class="num">Solde</th><th>Tendance</th></tr></thead><tbody>
      ${tempo.map((t) => `<tr><td>${escapeHtml(t.sector)}</td><td class="num">+${fmt(t.ru_4w)}</td><td class="num">+${fmt(t.ua_4w)}</td>
        <td class="num">${t.net_4w > 0 ? "+" : ""}${fmt(t.net_4w)}</td><td>${spark(t.series.slice(-26))}</td></tr>`).join("")}
      </tbody></table><p class="src">km² par semaine. Solde positif = avance russe. Tendance : solde glissant sur 6 mois.</p></section>`);
  }

  if (battles?.battles.length) {
    const since = shift(battles.snapshot ?? battles.updated, -30);
    const ch = recentLocalityChanges(battles, since);
    const hot = [...battles.battles].filter((b) => b.tempo_4w != null).sort((a, b) => (b.tempo_4w ?? 0) - (a.tempo_4w ?? 0)).slice(0, 4);
    blocks.push(`<section class="card"><h3>Batailles · 30 derniers jours</h3>
      ${ch.length ? `<ul class="links">${ch.map((c) => `<li><b>${escapeHtml(c.name)}</b> (${escapeHtml(c.battle)}) : ${escapeHtml(c.from)} → <b>${escapeHtml(c.to)}</b> <span class="muted">· ${fmtDate(c.date)}</span></li>`).join("")}</ul>`
        : `<p class="muted">Aucune localité clé n'a changé de mains.</p>`}
      <h4>Rythme par bataille</h4><ul class="links">${hot.map((b) => `<li>${escapeHtml(b.name)} : ${tempoLabel(b.tempo_4w)}</li>`).join("")}</ul>
      <p><a href="#/batailles">Toutes les batailles →</a></p></section>`);
  }

  if (strikes?.days.length) {
    const end = strikes.days[strikes.days.length - 1].date;
    const { cur, prev } = strikesWeekOverWeek(strikes.days, end);
    const names = Object.fromEntries((geoNames?.features ?? []).map((f) => [f.properties.iso, f.properties.fr]));
    const top = alerts ? Object.entries(totalsByOblast(alerts, 1, null).totals).sort((a, b) => b[1] - a[1]).slice(0, 5) : [];
    blocks.push(`<section class="card"><h3>Frappes · 7 jours au ${fmtDate(end)}</h3>
      <section class="tiles">
        <div class="tile"><span class="v">${fmt(cur.drones)}</span><span class="l">drones lancés ${signed(pctChange(cur.drones, prev.drones))} vs sem. précédente</span></div>
        <div class="tile"><span class="v">${fmt(cur.missiles)}</span><span class="l">missiles lancés ${signed(pctChange(cur.missiles, prev.missiles))}</span></div>
      </section>
      ${top.length ? `<p>Régions les plus visées (dernier jour) : ${top.map(([iso, n]) => `${escapeHtml(names[iso] ?? iso)} (${fmt(n)})`).join(", ")}.</p>` : ""}
      <p class="src">${declaredByLabel(strikes.declared_by)} · <a href="#/frappes">détail →</a></p></section>`);
  }

  if (gs?.records?.length) {
    const recs = gs.records;
    blocks.push(`<section class="card"><h3>Pertes russes déclarées</h3>
      <p>Personnel : <b>+${fmt(delta(recs, "personnel_units", 1))}</b> sur 24 h, <b>+${fmt(delta(recs, "personnel_units", 7))}</b> sur 7 jours ·
        drones : +${fmt(delta(recs, "uav_systems", 7))} · artillerie : +${fmt(delta(recs, "artillery_systems", 7))} (7 j).</p>
      <p class="src">${declaredByLabel(gs.declared_by)} (État-major ukrainien) · <a href="#/pertes">toutes les sources →</a></p></section>`);
  }

  if (osint?.items.length) {
    const d1 = new Date(Date.parse(osint.items[0].date) - 86_400_000).toISOString();
    const recent = osint.items.filter((i) => i.date >= d1);
    const confirmed = recent.filter((i) => i.confidence === "confirmé");
    blocks.push(`<section class="card"><h3>Fil OSINT · 24 h</h3>
      <p>${fmt(recent.length)} items, dont ${fmt(confirmed.length)} recoupés par au moins deux sources.</p>
      <ul class="links">${(confirmed.length ? confirmed : recent).slice(0, 5).map((i) => `<li><span class="muted">${escapeHtml(i.source.name)} (${declaredByLabel(i.declared_by)})</span><br>${link(i.url, i.title)}</li>`).join("")}</ul>
      <p><a href="#/osint">Tout le fil →</a></p></section>`);
  }

  if (geo?.items.length) {
    const official = geo.items.filter((i) => i.origin === "official").slice(0, 5);
    blocks.push(`<section class="card"><h3>Déclarations récentes</h3>
      <ul class="links">${official.map((i) => `<li><span class="muted">${fmtDate(i.date.slice(0, 10))} · ${escapeHtml(geo.actors[i.actor] ?? i.actor)}</span><br>${link(i.url, i.title)}</li>`).join("")}</ul>
      <p><a href="#/geopolitique">Observatoire géopolitique →</a></p></section>`);
  }

  el.innerHTML = `<div class="page"><div class="page-head"><h2>Ce qui a changé</h2>
    <p class="src">Synthèse automatique des dernières données collectées. Chaque chiffre indique qui le déclare.</p></div>
    <div class="cards">${blocks.join("") || `<p class="empty">Aucune donnée pour l'instant.</p>`}</div></div>`;
};
