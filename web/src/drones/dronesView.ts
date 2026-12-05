import uPlot from "uplot";
import "uplot/dist/uPlot.min.css";
import { loadJSON, loadText } from "../data";
import type { HistoryFile, OryxFile } from "../losses/series";
import { monthly } from "../losses/series";
import { declaredByLabel, escapeHtml, fmt, fmtDate } from "../labels";
import { renderMarkdown } from "../markdown";
import type { View } from "../router";
import { aggregate, type StrikesFile } from "../strikes/aggregate";
import { byMonth, dailyTotals, KIND_LABEL, lastDays, record, type Production, type RuModFile } from "./series";

const link = (s: { name: string; url: string }, text = s.name) =>
  `<a href="${escapeHtml(s.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(text)}</a>`;
const ts = (month: string) => Date.parse(`${month}-15T00:00:00Z`) / 1000;
const axis = { stroke: "#9aa3ad", grid: { stroke: "#2a3039", width: 1 }, ticks: { stroke: "#2a3039" } };

function bars(el: HTMLElement, title: string, rows: { month: string; value: number }[], color: string, label: string): uPlot {
  return new uPlot({
    title, width: Math.max(320, el.clientWidth), height: 240, scales: { x: { time: true } },
    axes: [axis, { ...axis, size: 60 }],
    series: [{ label: "Mois" }, { label, stroke: color, fill: `${color}66`, width: 1,
      paths: uPlot.paths.bars!({ size: [0.8, 40] }), points: { show: false } }],
  }, [rows.map((r) => ts(r.month)), rows.map((r) => r.value)], el);
}

function tile(v: string, l: string): string {
  return `<div class="tile"><span class="v">${v}</span><span class="l">${l}</span></div>`;
}

export const dronesView: View = async (el) => {
  const [strikes, ruMod, gs, oryx, prod, guide] = await Promise.all([
    loadJSON<StrikesFile>("strikes/daily.json"),
    loadJSON<RuModFile>("strikes/ru_mod_drones.json"),
    loadJSON<HistoryFile>("losses/ua_gs.json"),
    loadJSON<OryxFile>("losses/oryx.json"),
    loadJSON<{ items: Production[] }>("drones/production.json"),
    loadText("drones/guide.md"),
  ]);

  const ruDays = strikes ? dailyTotals(strikes.days, (d) => d.date, (d) => d.launched.drones) : [];
  const ruRec = record(ruDays);
  const ruMonths = strikes ? aggregate(strikes.days, "month") : [];
  const lastMonth = ruMonths[ruMonths.length - 1];
  const uaDays = ruMod ? dailyTotals(ruMod.claims, (c) => c.date, (c) => c.drones) : [];
  const uaRec = record(uaDays);
  const ucav = (side: "RU" | "UA") => oryx?.current[side].categories.find((c) => /unmanned combat/i.test(c.name));

  el.innerHTML = `
    <div class="page">
      <div class="page-head">
        <h2>Drones</h2>
        <p class="src">Volumes tirés des jeux de données de l'observatoire, chacun avec sa source et le camp qui le déclare ; contenu éditorial en bas de page.</p>
      </div>

      <h3>Drones d'attaque longue portée russes (Shahed/Geran et leurres) sur l'Ukraine</h3>
      ${strikes && ruDays.length ? `
      <p class="src">Chiffres <b>${declaredByLabel(strikes.declared_by)}</b> — ${link(strikes.source)}, du ${fmtDate(ruDays[0].date)} au ${fmtDate(ruDays[ruDays.length - 1].date)}${strikes.backfill_complete ? "" : " (historique en cours de rattrapage)"}.</p>
      <section class="tiles">
        ${tile(fmt(lastDays(ruDays, 7)), "lancés · 7 derniers jours")}
        ${tile(fmt(lastDays(ruDays, 30)), "lancés · 30 derniers jours")}
        ${tile(fmt(Math.round(lastDays(ruDays, 30) / 30)), "moyenne par jour · 30 j")}
        ${ruRec ? tile(fmt(ruRec.value), `record sur la période · ${fmtDate(ruRec.date)}`) : ""}
        ${lastMonth?.intercept_rate_drones != null ? tile(`${Math.round(lastMonth.intercept_rate_drones * 100)} %`, "interceptés ou neutralisés · mois en cours") : ""}
      </section>
      <section class="charts"><div id="c-ru"></div></section>` : `<p class="empty">Pas encore de bilans collectés.</p>`}

      <h3>Drones ukrainiens au-dessus de la Russie</h3>
      ${ruMod && uaDays.length ? `
      <p class="src">Drones « interceptés et détruits » <b>${declaredByLabel(ruMod.declared_by)}</b> — communiqués du ${link(ruMod.source, "ministère russe de la Défense")}
        (interceptions au-dessus du territoire russe et de la Crimée, hors zone des combats), du ${fmtDate(uaDays[0].date)} au ${fmtDate(uaDays[uaDays.length - 1].date)}.
        Moscou ne publie ni le nombre lancé ni les impacts : c'est un minorant de l'activité ukrainienne.</p>
      <section class="tiles">
        ${tile(fmt(lastDays(uaDays, 7)), "déclarés abattus · 7 derniers jours")}
        ${tile(fmt(lastDays(uaDays, 30)), "déclarés abattus · 30 derniers jours")}
        ${uaRec ? tile(fmt(uaRec.value), `record · ${fmtDate(uaRec.date)}`) : ""}
      </section>
      <section class="charts"><div id="c-ua"></div></section>` : `<p class="empty">Pas encore de communiqués collectés.</p>`}

      <h3>Pertes de drones</h3>
      <section class="two-col eq">
        ${gs?.records?.length ? `<div><div id="c-gs"></div>
          <p class="src">Drones russes « de niveau opératif-tactique » détruits, <b>${declaredByLabel(gs.declared_by)}</b> (${link(gs.source)}). Exclut FPV et Shahed.</p></div>` : ""}
        ${oryx ? `<div><table class="tbl"><thead><tr><th>Drones de combat documentés (Oryx)</th><th class="num ru">Russie</th><th class="num ua">Ukraine</th></tr></thead>
          <tbody><tr><td>Détruits, endommagés ou capturés</td><td class="num">${fmt(ucav("RU")?.total)}</td><td class="num">${fmt(ucav("UA")?.total)}</td></tr></tbody></table>
          <p class="src">${declaredByLabel(oryx.declared_by)} — ${link(oryx.source)}. Ne couvre que les drones de combat de grande taille (Orion, Bayraktar…), documentés par photo/vidéo.</p></div>` : ""}
      </section>

      <h3>Production et objectifs annoncés</h3>
      ${prod?.items.length ? `<table class="tbl"><thead><tr><th>Date</th><th>Concerne</th><th>Type</th><th class="num">Volume</th><th>Unité</th><th>Selon</th><th></th></tr></thead><tbody>
        ${prod.items.map((p) => `<tr><td>${fmtDate(p.date)}</td><td class="${p.about === "RU" ? "ru" : "ua"}">${p.about === "RU" ? "Russie" : "Ukraine"}</td>
          <td>${KIND_LABEL[p.kind]}</td><td class="num">${fmt(p.quantity)}</td><td>${escapeHtml(p.unit)}${p.note ? ` <span class="muted">— ${escapeHtml(p.note)}</span>` : ""}</td>
          <td>${declaredByLabel(p.declared_by)}</td><td>${link(p.source, "source")}</td></tr>`).join("")}
      </tbody></table>
      <p class="src">Capacités, plans et livraisons ne sont pas des productions mesurées. Saisie manuelle : <code>data/drones/production.yaml</code>.</p>` : `<p class="empty">Aucune annonce saisie.</p>`}

      ${guide ? `<article class="md">${renderMarkdown(guide)}</article>` : ""}
    </div>`;

  if (strikes && ruDays.length) bars(el.querySelector("#c-ru")!, "Drones lancés contre l'Ukraine — par mois (selon l'Ukraine)", byMonth(ruDays, (d) => d.date, (d) => d.value), "#e5604f", "Lancés");
  if (ruMod && uaDays.length) bars(el.querySelector("#c-ua")!, "Drones ukrainiens déclarés abattus — par mois (selon la Russie)", byMonth(uaDays, (d) => d.date, (d) => d.value), "#3d8fd6", "Déclarés abattus");
  if (gs?.records?.length) bars(el.querySelector("#c-gs")!, "Drones russes détruits — par mois (selon l'Ukraine)", monthly(gs.records, "uav_systems"), "#e0a83a", "Détruits");
};
