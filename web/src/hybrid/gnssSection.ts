import * as maplibregl from "maplibre-gl";
import uPlot from "uplot";
import "uplot/dist/uPlot.min.css";
import { loadJSON } from "../data";
import { declaredByLabel, escapeHtml, fmt, fmtDate } from "../labels";
import { cellsGeoJSON, fmtChange, movingAverage, zoneSummaries, type GnssDailyFile, type GnssLatestFile } from "./gnss";

const STYLE_URL = "https://tiles.openfreemap.org/styles/dark";
const axis = { stroke: "#9aa3ad", grid: { stroke: "#2a3039", width: 1 }, ticks: { stroke: "#2a3039" } };
const COLORS: Record<string, string> = {
  baltic: "#5aa9e6", poland: "#e5604f", black_sea: "#d9a33c", north: "#9b7fd1", east_med: "#6cc08b",
};
const C_HIGH = "#e5534b", C_MEDIUM = "#e0a83a";
const link = (s: { name: string; url: string }) =>
  `<a href="${escapeHtml(s.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(s.name)}</a>`;

function chart(el: HTMLElement, f: GnssDailyFile): void {
  const zones = f.zones.filter((z) => z.id in COLORS);  // « Europe (total) », d'un autre ordre de grandeur : tableau seulement
  new uPlot({
    title: "Cellules à brouillage fort par zone (moyenne glissante 7 jours)",
    width: Math.max(320, el.clientWidth), height: 280, scales: { x: { time: true } },
    cursor: { points: { size: 6 } },
    axes: [axis, { ...axis, size: 50 }],
    series: [{ label: "Jour" }, ...zones.map((z) => ({ label: z.name, stroke: COLORS[z.id], width: 1.5, points: { show: false } }))],
  }, [f.dates.map((d) => Date.parse(`${d}T00:00:00Z`) / 1000), ...zones.map((z) => movingAverage(f.dates, z.high))], el);
}

function map(el: HTMLElement, f: GnssLatestFile): void {
  const m = new maplibregl.Map({ container: el, style: STYLE_URL, center: [22, 54], zoom: 2.7,
    attributionControl: { compact: true } });
  m.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
  m.on("load", () => {
    m.addSource("gnss", { type: "geojson", data: cellsGeoJSON(f) });
    m.addLayer({ id: "gnss-f", type: "fill", source: "gnss", paint: {
      "fill-color": ["match", ["get", "level"], "high", C_HIGH, C_MEDIUM], "fill-opacity": 0.55 } });
    const popup = new maplibregl.Popup({ closeButton: false, closeOnClick: false });
    m.on("mousemove", "gnss-f", (e) => {
      const p = e.features?.[0]?.properties;
      if (!p) return;
      popup.setLngLat(e.lngLat).setHTML(`${p.level === "high" ? "Fort" : "Moyen"} · ${Math.round(Number(p.bad_share) * 100)} % d'avions
        à navigation dégradée · ${fmt(Number(p.aircraft))} avions`).addTo(m);
    });
    m.on("mouseleave", "gnss-f", () => popup.remove());
  });
}

/** Section « Brouillage GPS mesuré » de la page Guerre hybride (GPSJam). */
export async function renderGnss(el: HTMLElement): Promise<void> {
  const [daily, latest] = await Promise.all([
    loadJSON<GnssDailyFile>("hybrid/gnss_daily.json"), loadJSON<GnssLatestFile>("hybrid/gnss_latest.json")]);
  if (!daily || !daily.dates.length) {
    el.innerHTML = `<h3>Brouillage GPS mesuré</h3><p class="muted">Pas encore de données GPSJam collectées.</p>`;
    return;
  }
  const last = daily.dates[daily.dates.length - 1];
  const rows = zoneSummaries(daily);
  el.innerHTML = `
    <h3>Brouillage GPS mesuré</h3>
    <p class="src">Part des avions dont le signal ADS-B indique une navigation satellite dégradée, par cellule hexagonale
      d'environ 1 800 km² : moyen de ${Math.round(daily.method.medium * 100)} à ${Math.round(daily.method.high * 100)} %, fort au-delà
      (cellules vues par moins de ${daily.method.min_aircraft} avions ignorées). C'est l'effet d'un brouillage, pas son auteur :
      l'émetteur peut être à des centaines de kilomètres, et seules les zones survolées par des avions sont mesurées.
      Source : ${link(daily.source)} (${declaredByLabel(daily.declared_by)}), à partir des données ${link(daily.upstream)},
      du ${fmtDate(daily.dates[0])} au ${fmtDate(last)}${daily.backfill_complete ? "" : ` (historique en cours de rattrapage, ${fmt(daily.pending_days)} jours restants)`}.</p>
    <table class="tbl"><thead><tr><th>Zone · ${fmtDate(last)}</th><th class="num">Cellules fortes</th><th class="num">Cellules moyennes</th>
      <th class="num">Part des cellules fortes</th><th class="num">Fortes · moyenne 30 j précédents</th><th class="num">Variation</th></tr></thead>
      <tbody>${rows.map((r) => `<tr><td>${COLORS[r.id] ? `<span style="color:${COLORS[r.id]}">■</span> ` : ""}${escapeHtml(r.name)}</td>
        <td class="num">${fmt(r.high)}</td><td class="num">${fmt(r.medium)}</td><td class="num">${fmt(Math.round(r.share_high * 1000) / 10)} %</td>
        <td class="num">${r.prev30 == null ? "—" : fmt(Math.round(r.prev30 * 10) / 10)}</td><td class="num">${fmtChange(r.change)}</td></tr>`).join("")}</tbody></table>
    <div class="two-col eq">
      <div class="charts"><div id="gnss-chart"></div></div>
      ${latest ? `<div><div id="gnss-map" style="height:320px;border-radius:6px;overflow:hidden"></div>
        <p class="src">Cellules du ${fmtDate(latest.date)} : <span style="color:${C_HIGH}">■</span> fort,
          <span style="color:${C_MEDIUM}">■</span> moyen.</p></div>` : ""}
    </div>`;
  chart(el.querySelector<HTMLElement>("#gnss-chart")!, daily);
  if (latest) map(el.querySelector<HTMLElement>("#gnss-map")!, latest);
}
