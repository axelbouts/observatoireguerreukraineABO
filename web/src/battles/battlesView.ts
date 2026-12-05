import uPlot from "uplot";
import "uplot/dist/uPlot.min.css";
import { loadJSON } from "../data";
import { declaredByLabel, escapeHtml, fmt, fmtDate } from "../labels";
import type { View } from "../router";
import { PLACE_FR, recentTotals, solid, type LocalitiesFile } from "./localities";
import { byIntensity, lastChange, tempoLabel, type Battle, type BattlesFile, type Status } from "./battles";

const STATUS_CLASS: Record<Status, string> = { "occupée": "st-ru", "contestée": "st-cont", "ukrainienne": "st-ua" };
const axis = { stroke: "#9aa3ad", grid: { stroke: "#2a3039", width: 1 }, ticks: { stroke: "#2a3039" } };

function card(b: Battle): string {
  const pct = b.share_occupied == null ? "—" : `${Math.round(b.share_occupied * 100)} %`;
  const last = b.series[b.series.length - 1];
  return `
    <article class="battle" id="b-${escapeHtml(b.id)}">
      <h3>${escapeHtml(b.name)}</h3>
      <p class="muted">Suivie depuis le ${fmtDate(b.since)} · zone de ${fmt(b.radius_km)} km de rayon (${fmt(Math.round(b.area_km2))} km²). ${escapeHtml(b.summary)}</p>
      <section class="tiles">
        <div class="tile"><span class="v">${pct}</span><span class="l">de la zone occupée</span></div>
        <div class="tile"><span class="v">${fmt(last ? Math.round(last.contested_km2) : null)} km²</span><span class="l">zone grise / contestée</span></div>
        <div class="tile"><span class="v tempo">${tempoLabel(b.tempo_4w)}</span><span class="l">rythme moyen · 4 semaines</span></div>
      </section>
      <div class="chart" data-id="${escapeHtml(b.id)}"></div>
      <div class="two-col">
        <div><h4>Localités clés</h4><table class="tbl"><tbody>
          ${b.localities.map((l) => {
            const ch = lastChange(l);
            return `<tr><td>${escapeHtml(l.name)}</td>
              <td><span class="st ${l.status ? STATUS_CLASS[l.status] : ""}">${escapeHtml(l.status ?? "—")}</span></td>
              <td class="muted">${ch ? `depuis le ${fmtDate(ch.since)} (avant : ${escapeHtml(ch.from)})` : l.history[0] ? `inchangé depuis au moins le ${fmtDate(l.history[0].since)}` : ""}</td></tr>`;
          }).join("")}
        </tbody></table></div>
        <div><h4>Fil OSINT dans la zone · 30 j</h4>
          ${b.osint.length ? `<ul class="links">${b.osint.map((o) => `<li><span class="muted">${fmtDate(o.date.slice(0, 10))} · ${escapeHtml(o.source)} (${declaredByLabel(o.declared_by)})</span><br>
            <a href="${escapeHtml(o.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(o.title)}</a></li>`).join("")}</ul>` : `<p class="muted">Aucun item localisé dans la zone.</p>`}
        </div>
      </div>
    </article>`;
}

function plot(el: HTMLElement, b: Battle): void {
  const xs = b.series.map((s) => Date.parse(`${s.snapshot}T00:00:00Z`) / 1000);
  new uPlot({
    width: Math.max(320, el.clientWidth), height: 200, scales: { x: { time: true } },
    axes: [axis, { ...axis, size: 60 }],
    series: [{ label: "Semaine" },
      { label: "Occupé (km²)", stroke: "#e5604f", width: 2, fill: "rgba(229,96,79,0.12)" },
      { label: "Contesté (km²)", stroke: "#d9a33c", width: 1.5 }],
  }, [xs, b.series.map((s) => s.occupied_km2), b.series.map((s) => s.contested_km2)], el);
}

export const battlesView: View = async (el) => {
  const data = await loadJSON<BattlesFile>("battles/battles.json");
  if (!data || !data.battles.length) {
    el.innerHTML = `<p class="empty">Aucune bataille suivie pour l'instant.</p>`;
    return;
  }
  const battles = byIntensity(data.battles);
  el.innerHTML = `
    <div class="page">
      <div class="page-head">
        <h2>Grandes batailles en cours</h2>
        <p class="src">Contrôle calculé sur la carte du front (DeepStateMap, instantané hebdomadaire ; dernier : ${data.snapshot ? fmtDate(data.snapshot) : "—"}).
          Zones et localités définies dans <code>data/battles/battles.yaml</code>. Rythme = variation nette de la surface occupée dans la zone.</p>
        <nav class="chips">${battles.map((b) => `<a href="#/batailles" data-target="b-${escapeHtml(b.id)}">${escapeHtml(b.name)}</a>`).join("")}</nav>
      </div>
      ${battles.map(card).join("")}
      <section id="localities" class="battle"></section>
    </div>`;
  el.querySelectorAll<HTMLAnchorElement>(".chips a").forEach((a) => a.addEventListener("click", (e) => {
    e.preventDefault();
    el.querySelector(`#${a.dataset.target}`)?.scrollIntoView({ behavior: "smooth" });
  }));
  for (const b of battles) plot(el.querySelector<HTMLElement>(`.chart[data-id="${b.id}"]`)!, b);
  await localitiesSection(el.querySelector<HTMLElement>("#localities")!);
};

async function localitiesSection(box: HTMLElement): Promise<void> {
  const f = await loadJSON<LocalitiesFile>("front/localities.json");
  if (!f || !f.weeks.length) return;
  let wi = 0;
  let showReverted = false;
  const t4 = recentTotals(f, 4);
  const draw = () => {
    const w = f.weeks[wi];
    const cs = showReverted ? w.changes : solid(w.changes);
    box.innerHTML = `
      <h3>Localités ayant changé de mains</h3>
      <p class="muted">Sur 4 semaines : <b>${fmt(t4.ru)}</b> localités passées sous contrôle russe, <b>${fmt(t4.ua)}</b> reprises par l'Ukraine.
        Aujourd'hui, parmi les ${fmt(f.gazetteer.count)} localités de la zone : ${fmt(f.current["occupée"])} occupées, ${fmt(f.current["contestée"])} contestées.</p>
      <div class="filters">
        <select aria-label="Semaine">${f.weeks.slice(0, 26).map((x, i) => `<option value="${i}" ${i === wi ? "selected" : ""}>Semaine ${escapeHtml(x.week)} (instantané du ${fmtDate(x.snapshot)}) · ${x.ru_gained} / ${x.ua_regained}</option>`).join("")}</select>
        <label><input type="checkbox" ${showReverted ? "checked" : ""}/> afficher les allers-retours</label>
      </div>
      <table class="tbl"><thead><tr><th>Localité</th><th>Type</th><th class="num">Population</th><th>Secteur</th><th>Changement</th></tr></thead><tbody>
      ${cs.map((c) => `<tr><td>${escapeHtml(c.name)}${c.name_en && c.name_en !== c.name ? ` <span class="muted">${escapeHtml(c.name_en)}</span>` : ""}</td>
        <td>${escapeHtml(PLACE_FR[c.place] ?? c.place)}</td><td class="num">${fmt(c.population)}</td><td>${escapeHtml(c.sector ?? "—")}</td>
        <td>${escapeHtml(c.from)} → <span class="st ${c.to === "occupée" ? "st-ru" : c.to === "contestée" ? "st-cont" : "st-ua"}">${escapeHtml(c.to)}</span>${c.reverted ? ' <span class="muted">(aller-retour)</span>' : ""}</td></tr>`).join("")
        || `<tr><td colspan="5" class="muted">Aucun changement cette semaine.</td></tr>`}
      </tbody></table>
      <p class="src">Statut d'après la carte DeepStateMap ; localités d'OpenStreetMap (${escapeHtml(f.gazetteer.license)}, répertoire du ${fmtDate(f.gazetteer.fetched)}).
        Un aller-retour d'une semaine sur l'autre traduit souvent un redessin de la carte plutôt qu'un combat.</p>`;
    box.querySelector("select")!.addEventListener("change", (e) => { wi = Number((e.target as HTMLSelectElement).value); draw(); });
    box.querySelector<HTMLInputElement>("input[type=checkbox]")!.addEventListener("change", (e) => { showReverted = (e.target as HTMLInputElement).checked; draw(); });
  };
  draw();
}
