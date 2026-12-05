import uPlot from "uplot";
import "uplot/dist/uPlot.min.css";
import { loadJSON } from "../data";
import { declaredByLabel, escapeHtml, fmt, fmtDate } from "../labels";
import type { View } from "../router";
import {
  delta, monthly, oryxLabel, oryxRows, SUBJECT_LABEL, UAGS_FIELDS,
  type HistoryFile, type OryxFile, type Statement,
} from "./series";

const C_RU = "#e5604f";

const link = (s: { name: string; url: string }) =>
  `<a href="${escapeHtml(s.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(s.name)}</a>`;
const last = <T>(a: T[] | undefined): T | undefined => (a && a.length ? a[a.length - 1] : undefined);
const plus = (n: number | null) => (n == null ? "" : `+${fmt(n)}`);

function card(side: string, value: string, label: string, sub: string, src: string): string {
  return `<div class="tile loss"><span class="side">${side}</span><span class="v">${value}</span>
    <span class="l">${label}</span>${sub ? `<span class="l">${sub}</span>` : ""}<span class="src">${src}</span></div>`;
}

function monthlyChart(el: HTMLElement, title: string, rows: { month: string; value: number }[]): uPlot {
  const axis = { stroke: "#9aa3ad", grid: { stroke: "#2a3039", width: 1 }, ticks: { stroke: "#2a3039" } };
  return new uPlot({
    title, width: Math.max(320, el.clientWidth), height: 260,
    scales: { x: { time: true } },
    axes: [axis, { ...axis, size: 64 }],
    series: [{ label: "Mois" }, {
      label: "Pertes du mois", stroke: C_RU, fill: "rgba(229,96,79,.35)", width: 1,
      paths: uPlot.paths.bars!({ size: [0.8, 40] }), points: { show: false },
    }],
  }, [rows.map((r) => Date.parse(`${r.month}-15T00:00:00Z`) / 1000), rows.map((r) => r.value)], el);
}

export const lossesView: View = async (el) => {
  const [gs, oryx, mz, ual, st] = await Promise.all([
    loadJSON<HistoryFile>("losses/ua_gs.json"),
    loadJSON<OryxFile>("losses/oryx.json"),
    loadJSON<HistoryFile>("losses/mediazona.json"),
    loadJSON<HistoryFile>("losses/ualosses.json"),
    loadJSON<{ items: Statement[] }>("losses/statements.json"),
  ]);
  const recs = gs?.records ?? [];
  const gsLast = last(recs);
  const mzLast = last(mz?.history);
  const ualLast = last(ual?.history);
  const civ = st?.items.find((i) => i.subject === "civilians_UA");
  const statements = (st?.items ?? []).filter((i) => i !== civ);

  const cards = [
    gs && gsLast ? card(`<b class="ru">Russie</b> · ${declaredByLabel(gs.declared_by)}`, fmt(gsLast.personnel_units as number),
      "pertes (tués + blessés), cumul", `${plus(delta(recs, "personnel_units", 7))} sur 7 jours · au ${fmtDate(gsLast.date)}`,
      link(gs.source)) : "",
    mz && mzLast ? card(`<b class="ru">Russie</b> · ${declaredByLabel(mz.declared_by)}`, fmt(mzLast.killed as number),
      "militaires tués identifiés nominativement", `au ${fmtDate(mzLast.date)} · plancher, pas une estimation`, link(mz.source)) : "",
    ual && ualLast ? card(`<b class="ua">Ukraine</b> · ${declaredByLabel(ual.declared_by)}`, fmt(ualLast.dead as number),
      "militaires tués identifiés nominativement",
      `+ ${fmt(ualLast.missing as number)} disparus · ${fmt(ualLast.prisoner as number)} prisonniers · relevé du ${fmtDate(ualLast.date)}`,
      link(ual.source)) : "",
    civ ? card(`Civils en Ukraine · ${declaredByLabel(civ.declared_by)}`, fmt(civ.killed),
      `tués · ${fmt(civ.wounded)} blessés`, escapeHtml(civ.period ?? ""), link(civ.source)) : "",
  ].join("");

  const oRows = oryx ? oryxRows(oryx) : [];
  const ot = oryx?.current;
  const ratio = ot ? (ot.RU.totals.total / ot.UA.totals.total).toFixed(1).replace(".", ",") : "";

  el.innerHTML = `
    <div class="page">
      <div class="page-head">
        <h2>Pertes humaines et matérielles</h2>
        <p class="src">Chaque chiffre reste attaché à sa source et au camp qui le publie ; les séries ne sont jamais additionnées ni fusionnées.
          Les décomptes nominatifs (Mediazona, UALosses) sont des planchers : ils ne comptent que les morts identifiés publiquement.</p>
      </div>
      <h3>Pertes humaines</h3>
      <section class="tiles">${cards || `<p class="empty">Aucune donnée de pertes collectée pour l'instant.</p>`}</section>
      ${recs.length ? `
      <div class="filters"><label class="muted" for="gs-field">Pertes russes par mois, selon l'Ukraine :</label>
        <select id="gs-field">${UAGS_FIELDS.map(([k, l]) => `<option value="${k}">${escapeHtml(l)}</option>`).join("")}</select></div>
      <section class="charts"><div id="c-gs"></div></section>` : ""}
      ${statements.length ? `
      <h3>Déclarations officielles</h3>
      <table class="tbl"><thead><tr><th>Date</th><th>Qui</th><th>Sur</th><th class="num">Tués</th><th class="num">Blessés</th><th class="num">Tués + blessés</th><th class="num">Disparus</th><th></th></tr></thead><tbody>
      ${statements.map((s) => `<tr><td>${fmtDate(s.date)}</td><td>${declaredByLabel(s.declared_by)}</td><td>${SUBJECT_LABEL[s.subject]}${s.note ? ` <span class="muted">— ${escapeHtml(s.note)}</span>` : ""}</td>
        <td class="num">${fmt(s.killed)}</td><td class="num">${fmt(s.wounded)}</td><td class="num">${fmt(s.killed_or_wounded)}</td><td class="num">${fmt(s.missing)}</td>
        <td>${link({ name: "source", url: s.source.url })}</td></tr>`).join("")}
      </tbody></table>` : ""}

      <h3>Pertes matérielles</h3>
      <section class="two-col eq">
        ${oryx && ot ? `<div>
          <p class="src">Matériel détruit, endommagé, abandonné ou capturé <b>documenté par photo ou vidéo</b> — ${declaredByLabel(oryx.declared_by)} (${link(oryx.source)}), relevé du ${fmtDate(oryx.updated)}.
            Ratio Russie / Ukraine : <b>${ratio}</b>.</p>
          <table class="tbl"><thead><tr><th>Catégorie</th><th class="num ru">Russie</th><th class="num ua">Ukraine</th></tr></thead><tbody>
            <tr><td><b>Total</b></td><td class="num"><b>${fmt(ot.RU.totals.total)}</b></td><td class="num"><b>${fmt(ot.UA.totals.total)}</b></td></tr>
            ${oRows.map((r) => `<tr><td>${escapeHtml(oryxLabel(r.name))}</td><td class="num">${fmt(r.RU?.total)}</td><td class="num">${fmt(r.UA?.total)}</td></tr>`).join("")}
          </tbody></table></div>` : ""}
        ${gs && gsLast ? `<div>
          <p class="src">Pertes russes <b>${declaredByLabel(gs.declared_by)}</b> (${link(gs.source)}), cumul au ${fmtDate(gsLast.date)}. Non vérifiées de manière indépendante.</p>
          <table class="tbl"><thead><tr><th>Catégorie</th><th class="num">Cumul</th><th class="num">30 derniers jours</th></tr></thead><tbody>
          ${UAGS_FIELDS.filter(([k]) => k !== "personnel_units").map(([k, l]) => `<tr><td>${escapeHtml(l)}</td><td class="num">${fmt(gsLast[k] as number)}</td><td class="num">${plus(delta(recs, k, 30))}</td></tr>`).join("")}
          </tbody></table></div>` : ""}
      </section>
    </div>`;

  if (recs.length) {
    const host = el.querySelector<HTMLElement>("#c-gs")!;
    const select = el.querySelector<HTMLSelectElement>("#gs-field")!;
    let plot: uPlot | null = null;
    const render = () => {
      plot?.destroy();
      const label = UAGS_FIELDS.find(([k]) => k === select.value)![1];
      plot = monthlyChart(host, `${label} — par mois (selon l'Ukraine)`, monthly(recs, select.value));
    };
    select.addEventListener("change", render);
    render();
  }
};
