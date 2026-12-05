import uPlot from "uplot";
import "uplot/dist/uPlot.min.css";
import { loadJSON } from "../data";
import { declaredByLabel, escapeHtml, fmt, fmtDate } from "../labels";
import type { View } from "../router";
import { aggregate, topModels, type Bucket, type Period, type StrikesFile } from "./aggregate";
import { firmsMapUrl, hotspotsOutsideUa, sectorWeekly, type FiresFile } from "./fires";
import { colorFor, pathOf, projector, totalsByOblast, type AlertsFile, type OblastFeature } from "./regions";

const C_LAUNCHED = "#e5604f";
const C_DESTROYED = "#3d8fd6";
const PERIOD_LABEL: Record<Period, string> = { day: "Jour", week: "Semaine", month: "Mois" };
const pct = (x: number | null) => (x == null ? "—" : `${Math.round(x * 100)} %`);

function periodToTs(p: string): number {
  if (/^\d{4}-W\d{2}$/.test(p)) {
    const [y, w] = p.split("-W").map(Number);
    const jan4 = new Date(Date.UTC(y, 0, 4));
    const monday = jan4.getTime() - ((jan4.getUTCDay() + 6) % 7) * 86_400_000;
    return (monday + (w - 1) * 7 * 86_400_000) / 1000;
  }
  return Date.parse(p.length === 7 ? `${p}-01T00:00:00Z` : `${p}T00:00:00Z`) / 1000;
}

function chart(el: HTMLElement, title: string, buckets: Bucket[], kind: "drones" | "missiles"): uPlot {
  const xs = buckets.map((b) => periodToTs(b.period));
  const launched = buckets.map((b) => (kind === "drones" ? b.launched_drones : b.launched_missiles));
  const destroyed = buckets.map((b) => (kind === "drones" ? b.destroyed_drones : b.destroyed_missiles));
  const axis = { stroke: "#9aa3ad", grid: { stroke: "#2a3039", width: 1 }, ticks: { stroke: "#2a3039" } };
  return new uPlot({
    title,
    width: Math.max(320, el.clientWidth),
    height: 260,
    cursor: { points: { size: 8 } },
    scales: { x: { time: true } },
    axes: [axis, { ...axis, size: 56 }],
    series: [
      { label: "Période" },
      { label: "Lancés", stroke: C_LAUNCHED, width: 2, points: { show: buckets.length < 60, size: 6 } },
      { label: "Interceptés", stroke: C_DESTROYED, width: 2, points: { show: buckets.length < 60, size: 6 } },
    ],
  }, [xs, launched, destroyed], el);
}

export const strikesView: View = async (el) => {
  const data = await loadJSON<StrikesFile>("strikes/daily.json");
  if (!data || !data.days.length) {
    el.innerHTML = `<p class="empty">Aucun bilan de frappes collecté pour l'instant.</p>`;
    return;
  }
  const days = data.days;
  const lastDate = days[days.length - 1].date;
  const since = new Date(Date.parse(`${lastDate}T00:00:00Z`) - 6 * 86_400_000).toISOString().slice(0, 10);
  // 7 derniers jours ramenés à une seule période pour un total et un taux uniques
  const w7 = aggregate(days.filter((d) => d.date >= since).map((d) => ({ ...d, date: lastDate })), "day")[0];
  const top = topModels(days, 8);

  el.innerHTML = `
    <div class="page">
      <div class="page-head">
        <h2>Frappes aériennes russes sur l'Ukraine</h2>
        <p class="src">Chiffres <b>${declaredByLabel(data.declared_by)}</b> — bilans de
          <a href="${escapeHtml(data.source.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(data.source.name)}</a>.
          Couverture : du ${fmtDate(days[0].date)} au ${fmtDate(lastDate)}${data.backfill_complete ? "" : " (historique en cours de rattrapage)"}.</p>
      </div>
      <section class="tiles">
        <div class="tile"><span class="v">${fmt(w7.launched_drones)}</span><span class="l">drones lancés · 7 derniers jours</span></div>
        <div class="tile"><span class="v">${fmt(w7.launched_missiles)}</span><span class="l">missiles lancés · 7 derniers jours</span></div>
        <div class="tile"><span class="v">${pct(w7.intercept_rate_drones)}</span><span class="l">drones interceptés ou neutralisés · 7 j</span></div>
        <div class="tile"><span class="v">${pct(w7.intercept_rate_missiles)}</span><span class="l">missiles interceptés · 7 j</span></div>
      </section>
      <div class="filters" role="group" aria-label="Agrégation">
        ${(Object.keys(PERIOD_LABEL) as Period[]).map((p) => `<button data-p="${p}">${PERIOD_LABEL[p]}</button>`).join("")}
      </div>
      <section class="charts"><div id="c-drones"></div><div id="c-missiles"></div></section>
      <p class="src">Le taux d'interception ne compte que les bilans qui publient les interceptions (les bilans de journée ne les donnent souvent pas).
        Les drones « neutralisés » incluent le brouillage électronique (y compris les leurres « perdus en localisation » publiés à part en 2024-2025). « Lancés » inclut les leurres (Gerbera, « Parodiya »).</p>
      <section id="regions"></section>
      <section id="fires"></section>
      <section class="two-col">
        <div><h3>Missiles par type (cumul, quand le nombre est publié)</h3>
          <table class="tbl"><tbody>${top.map((t) => `<tr><td>${escapeHtml(t.model)}</td><td class="num">${fmt(t.launched)}</td></tr>`).join("") || `<tr><td>—</td></tr>`}</tbody></table></div>
        <div><h3>Derniers bilans</h3>
          <table class="tbl"><thead><tr><th>Date</th><th class="num">Drones</th><th class="num">Missiles</th><th class="num">Impacts</th><th></th></tr></thead><tbody>
          ${[...days].reverse().slice(0, 12).map((d) => `<tr>
            <td>${fmtDate(d.date)} · ${d.period === "day" ? "jour" : "nuit"}</td>
            <td class="num">${fmt(d.launched.drones)} <span class="muted">/ ${fmt(d.destroyed.drones)}</span></td>
            <td class="num">${fmt(d.launched.missiles)}${d.partial ? "*" : ""} <span class="muted">/ ${fmt(d.destroyed.missiles)}</span></td>
            <td class="num">${fmt(d.hits_locations)}</td>
            <td><a href="${escapeHtml(d.post_url)}" target="_blank" rel="noopener noreferrer">source</a></td></tr>`).join("")}
          </tbody></table>
          <p class="src">lancés <span class="muted">/ interceptés</span> · * missiles cités sans nombre (souvent balistiques) : total sous-estimé · impacts = localités touchées.</p></div>
      </section>
    </div>`;

  let plots: uPlot[] = [];
  const render = (p: Period) => {
    plots.forEach((u) => u.destroy());
    const b = aggregate(days, p);
    plots = [
      chart(el.querySelector("#c-drones")!, `Drones d'attaque et leurres — par ${PERIOD_LABEL[p].toLowerCase()}`, b, "drones"),
      chart(el.querySelector("#c-missiles")!, `Missiles — par ${PERIOD_LABEL[p].toLowerCase()}`, b, "missiles"),
    ];
    el.querySelectorAll<HTMLButtonElement>("button[data-p]").forEach((btn) => btn.classList.toggle("active", btn.dataset.p === p));
  };
  el.querySelectorAll<HTMLButtonElement>("button[data-p]").forEach((btn) =>
    btn.addEventListener("click", () => render(btn.dataset.p as Period)));
  render(days.length > 120 ? "week" : "day");
  await Promise.all([regionsSection(el.querySelector<HTMLElement>("#regions")!), firesSection(el.querySelector<HTMLElement>("#fires")!)]);
};

async function firesSection(box: HTMLElement): Promise<void> {
  const f = await loadJSON<FiresFile>("firms/fires.json");
  if (!f || !Object.keys(f.days).length) return;
  const rows = sectorWeekly(f);
  const hot = hotspotsOutsideUa(f).slice(0, 12);
  box.innerHTML = `
    <h3>Feux détectés par satellite</h3>
    <div class="two-col">
      <div><h4>Zone du front · 7 derniers jours</h4>
        <table class="tbl"><thead><tr><th>Secteur</th><th class="num">7 j</th><th class="num">7 j précédents</th></tr></thead><tbody>
        ${rows.map((r) => `<tr><td>${escapeHtml(r.sector)}</td><td class="num">${fmt(r.cur)}</td><td class="num muted">${fmt(r.prev)}</td></tr>`).join("") || `<tr><td>—</td></tr>`}
        </tbody></table></div>
      <div><h4>Feux puissants hors d'Ukraine (≥ ${fmt(f.high_frp_mw)} MW) · 7 j</h4>
        ${hot.length ? `<table class="tbl"><thead><tr><th>Position</th><th class="num">Puissance max.</th><th class="num">Détections</th><th>Dernière</th></tr></thead><tbody>
          ${hot.map((h) => `<tr><td><a href="${firmsMapUrl(h.lat, h.lon)}" target="_blank" rel="noopener noreferrer">${h.lat.toFixed(2)}° N, ${h.lon.toFixed(2)}° E</a></td>
            <td class="num">${fmt(Math.round(h.frp))} MW</td><td class="num">${fmt(h.n)}</td><td>${fmtDate(h.date)}</td></tr>`).join("")}</tbody></table>`
          : `<p class="muted">Aucun.</p>`}</div>
    </div>
    <p class="src">${escapeHtml(f.source.name)} (${declaredByLabel(f.declared_by)}). Un feu détecté n'est pas une frappe : brûlis agricoles, incendies et torchères sont aussi captés.
      Une forte puissance radiative isolée hors d'Ukraine signale plutôt un site industriel en feu (dépôt, raffinerie) — à recouper avec le fil OSINT.
      ${Object.keys(f.source_errors).length ? `Fichiers indisponibles : ${Object.keys(f.source_errors).map(escapeHtml).join(", ")}.` : ""}</p>`;
}

const WINDOWS = [1, 7, 30, 90];

async function regionsSection(box: HTMLElement): Promise<void> {
  const [alerts, geo] = await Promise.all([
    loadJSON<AlertsFile>("strikes/alerts_by_oblast.json"),
    loadJSON<{ features: OblastFeature[] }>("geo/oblasts.geojson"),
  ]);
  if (!alerts || !geo || !Object.keys(alerts.days).length) return;
  const proj = projector(640);
  const names = Object.fromEntries(geo.features.map((f) => [f.properties.iso, f.properties.fr]));
  let win = 7;
  let weapon: string | null = null;
  const draw = () => {
    const { totals, from, to } = totalsByOblast(alerts, win, weapon);
    const max = Math.max(0, ...Object.values(totals));
    const rank = Object.entries(totals).sort((a, b) => b[1] - a[1]);
    box.innerHTML = `
      <h3>Régions visées — alertes de menace aérienne</h3>
      <div class="filters" role="group" aria-label="Période">${WINDOWS.map((w) =>
        `<button data-w="${w}" class="${w === win ? "active" : ""}">${w === 1 ? "Dernier jour" : `${w} j`}</button>`).join("")}</div>
      <div class="filters" role="group" aria-label="Arme">${[null, ...alerts.weapons].map((w) =>
        `<button data-a="${escapeHtml(w ?? "")}" class="${w === weapon ? "active" : ""}">${escapeHtml(w ?? "toutes armes")}</button>`).join("")}</div>
      <div class="two-col">
        <svg class="choro" viewBox="0 0 ${640} ${proj.height}" role="img" aria-label="Carte des alertes par région">
          ${geo.features.map((f) => {
            const n = totals[f.properties.iso] ?? 0;
            return `<path d="${pathOf(f.geometry, proj.xy)}" fill="${colorFor(n, max)}"><title>${escapeHtml(f.properties.fr)} : ${fmt(n)} alerte(s)</title></path>`;
          }).join("")}
        </svg>
        <table class="tbl"><thead><tr><th>Région</th><th class="num">Alertes</th></tr></thead><tbody>
          ${rank.slice(0, 12).map(([iso, n]) => `<tr><td>${escapeHtml(names[iso] ?? iso)}</td><td class="num">${fmt(n)}</td></tr>`).join("") || `<tr><td>—</td></tr>`}
        </tbody></table>
      </div>
      <p class="src">Du ${fmtDate(from)} au ${fmtDate(to)}. Messages d'alerte en temps réel publiés par
        <a href="${escapeHtml(alerts.source.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(alerts.source.name)}</a>
        (${declaredByLabel(alerts.declared_by)}) : une alerte = une région nommée comme cible ou survolée, pas un impact confirmé.
        Kyiv-ville est comptée avec sa région.</p>`;
    box.querySelectorAll<HTMLButtonElement>("button[data-w]").forEach((b) => b.addEventListener("click", () => { win = Number(b.dataset.w); draw(); }));
    box.querySelectorAll<HTMLButtonElement>("button[data-a]").forEach((b) => b.addEventListener("click", () => { weapon = b.dataset.a || null; draw(); }));
  };
  draw();
}
