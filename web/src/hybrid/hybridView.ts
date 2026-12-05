import * as maplibregl from "maplibre-gl";
import type { GeoJSONSource } from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url";
import { loadJSON } from "../data";
import { declaredByLabel, escapeHtml, fmt, fmtDate } from "../labels";
import type { View } from "../router";
import { renderGnss } from "./gnssSection";
import { countryPoints, filterItems, matrix, type HybridFile, type HybridFilters } from "./hybrid";

maplibregl.setWorkerUrl(workerUrl);
const STYLE_URL = "https://tiles.openfreemap.org/styles/dark";
const PERIODS = [7, 30, 90, 365];

export const hybridView: View = async (el) => {
  const data = await loadJSON<HybridFile>("hybrid/incidents.json");
  if (!data) {
    el.innerHTML = `<p class="empty">Aucun incident collecté pour l'instant.</p>`;
    return;
  }
  const flt: HybridFilters = { days: 90, category: null, country: null };
  el.innerHTML = `
    <div class="page">
      <div class="page-head">
        <h2>Guerre hybride en Europe</h2>
        <p class="src">Sabotages, survols de drones, brouillage GNSS, câbles, cyberattaques, désinformation, espionnage, flotte fantôme.
          Repérage automatique par mots-clés dans la presse et les flux officiels, complété à la main (<code>data/hybrid/incidents.yaml</code>).
          « Russie évoquée » signifie que l'article cite la Russie : ce n'est pas une attribution établie.
          ${Object.keys(data.source_errors).length ? `<br><span class="warn">Sources indisponibles à la dernière collecte : ${Object.keys(data.source_errors).map(escapeHtml).join(", ")}.</span>` : ""}</p>
      </div>
      <section id="gnss"></section>
      <div class="filters" role="group" aria-label="Période">${PERIODS.map((d) => `<button data-d="${d}">${d} j</button>`).join("")}</div>
      <div class="filters" role="group" aria-label="Catégorie">${[null, ...data.categories].map((c) => `<button data-c="${escapeHtml(c ?? "")}">${escapeHtml(c ?? "toutes catégories")}</button>`).join("")}</div>
      <div class="two-col">
        <div id="hmap" class="hmap"></div>
        <div id="hmatrix"></div>
      </div>
      <div id="hlist"></div>
    </div>`;

  const map = new maplibregl.Map({ container: el.querySelector<HTMLElement>("#hmap")!, style: STYLE_URL,
    center: [17, 53], zoom: 3.2, attributionControl: { compact: true } });
  map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
  let ready = false;

  const render = () => {
    const items = filterItems(data, flt);
    const forMap = filterItems(data, { ...flt, country: null });
    el.querySelectorAll<HTMLButtonElement>("button[data-d]").forEach((b) => b.classList.toggle("active", Number(b.dataset.d) === flt.days));
    el.querySelectorAll<HTMLButtonElement>("button[data-c]").forEach((b) => b.classList.toggle("active", (b.dataset.c || null) === flt.category));
    if (ready) (map.getSource("hyb") as GeoJSONSource).setData(countryPoints(data, forMap));
    const m = matrix(forMap);
    const cats = data.categories.filter((c) => m.some((r) => r.by[c]));
    el.querySelector("#hmatrix")!.innerHTML = m.length ? `<table class="tbl matrix"><thead><tr><th>Pays</th><th class="num">Total</th>${cats.map((c) => `<th class="num">${escapeHtml(c)}</th>`).join("")}</tr></thead><tbody>
      ${m.map((r) => `<tr class="${r.country === flt.country ? "sel" : ""}"><td><a href="#/hybride" data-country="${escapeHtml(r.country)}">${escapeHtml(data.countries[r.country]?.name ?? r.country)}</a></td><td class="num">${fmt(r.total)}</td>
        ${cats.map((c) => `<td class="num">${r.by[c] ? fmt(r.by[c]) : ""}</td>`).join("")}</tr>`).join("")}</tbody></table>`
      : `<p class="muted">Aucun incident sur la période.</p>`;
    el.querySelectorAll<HTMLAnchorElement>("a[data-country]").forEach((a) => a.addEventListener("click", (e) => {
      e.preventDefault(); flt.country = flt.country === a.dataset.country ? null : a.dataset.country!; render();
    }));
    el.querySelector("#hlist")!.innerHTML = `<h3>${fmt(items.length)} incident(s)${flt.country ? ` · ${escapeHtml(data.countries[flt.country]?.name ?? flt.country)} <a href="#/hybride" data-clear>(tous les pays)</a>` : ""}</h3>
      <ul class="links">${items.slice(0, 200).map((i) => `<li><span class="muted">${fmtDate(i.date.slice(0, 10))} · ${i.countries.map((c) => escapeHtml(data.countries[c]?.name ?? c)).join(", ")}
        · ${i.categories.map(escapeHtml).join(", ")} · ${escapeHtml(i.attribution)} · ${escapeHtml(i.source.name)} (${declaredByLabel(i.declared_by)})${i.origin === "manual" ? " · saisie manuelle" : ""}</span><br>
        <a href="${escapeHtml(i.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(i.title)}</a></li>`).join("")}</ul>`;
    el.querySelector("a[data-clear]")?.addEventListener("click", (e) => { e.preventDefault(); flt.country = null; render(); });
  };

  map.on("load", () => {
    map.addSource("hyb", { type: "geojson", data: countryPoints(data, filterItems(data, { ...flt, country: null })) });
    map.addLayer({ id: "hyb-c", type: "circle", source: "hyb", paint: {
      "circle-color": "#e5604f", "circle-opacity": 0.7, "circle-stroke-color": "#fff", "circle-stroke-width": 1,
      "circle-radius": ["interpolate", ["linear"], ["sqrt", ["get", "count"]], 1, 7, 10, 30] } });
    map.addLayer({ id: "hyb-t", type: "symbol", source: "hyb", layout: { "text-field": ["to-string", ["get", "count"]], "text-size": 12 },
      paint: { "text-color": "#fff" } });
    map.on("click", "hyb-c", (e) => {
      const iso = e.features?.[0]?.properties?.iso as string | undefined;
      if (iso) { flt.country = flt.country === iso ? null : iso; render(); }
    });
    map.on("mouseenter", "hyb-c", () => (map.getCanvas().style.cursor = "pointer"));
    map.on("mouseleave", "hyb-c", () => (map.getCanvas().style.cursor = ""));
    ready = true;
  });
  el.querySelectorAll<HTMLButtonElement>("button[data-d]").forEach((b) => b.addEventListener("click", () => { flt.days = Number(b.dataset.d); render(); }));
  el.querySelectorAll<HTMLButtonElement>("button[data-c]").forEach((b) => b.addEventListener("click", () => { flt.category = b.dataset.c || null; render(); }));
  render();
  void renderGnss(el.querySelector<HTMLElement>("#gnss")!);
};
