import * as maplibregl from "maplibre-gl";
import type { GeoJSONSource, MapLayerMouseEvent } from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
// MapLibre 6 charge son worker depuis un fichier séparé : Vite le regroupe (avec ses dépendances) et donne son URL.
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url";
import { loadJSON } from "../data";
import { declaredByLabel, escapeHtml, fmt, fmtDate } from "../labels";
import type { View } from "../router";
import { LAYERS, LAYER_STYLE, type Layer } from "./layers";
import { sectorPanelHtml, type SectorForces } from "./sectorPanel";
import type { FrontFC, Weekly } from "./types";
import { weekIndex, weekLabel } from "./weekSlider";
import { placePoints, type OsintFile } from "../osint/feed";
import type { FiresFile } from "../strikes/fires";

maplibregl.setWorkerUrl(workerUrl);

const STYLE_URL = "https://tiles.openfreemap.org/styles/dark";
const EMPTY: GeoJSON.FeatureCollection = { type: "FeatureCollection", features: [] };
const ISW_LAYERS: Layer[] = ["claimed", "infiltration"];

function legendHtml(): string {
  return LAYERS.map((l) => {
    const s = LAYER_STYLE[l];
    const swatch = l === "occupied_outline"
      ? `<i class="sw line" style="border-color:${s.color}"></i>`
      : `<i class="sw" style="background:${s.color}"></i>`;
    return `<label><input type="checkbox" data-layer="${l}" ${s.defaultOn ? "checked" : ""}/>${swatch}${s.label}</label>`;
  }).join("");
}

export const mapView: View = async (el) => {
  const [weekly, sectors, isw, osint, forces, fires] = await Promise.all([
    loadJSON<Weekly>("front/weekly.json"),
    loadJSON<GeoJSON.FeatureCollection>("forces/sectors.geojson"),
    loadJSON<FrontFC>("front/isw.geojson"),
    loadJSON<OsintFile>("osint/feed.json"),
    loadJSON<{ sectors: Record<string, SectorForces> }>("forces/by_sector.json"),
    loadJSON<FiresFile>("firms/fires.json"),
  ]);
  const weeks = weekly ? weekIndex(weekly) : [];
  if (!weeks.length) {
    el.innerHTML = `<p class="empty">Aucun bilan hebdomadaire du front pour l'instant.</p>`;
    return;
  }
  el.innerHTML = `
    <div class="map-wrap">
      <div id="map"></div>
      <aside class="legend"><h2>Couches</h2>${legendHtml()}<div class="src" id="map-src"></div></aside>
      <aside class="sector-panel" hidden></aside>
      <div class="timebar">
        <input type="range" min="0" max="${weeks.length - 1}" value="${weeks.length - 1}" aria-label="Semaine"/>
        <span class="week-label"></span><span class="delta"></span>
      </div>
    </div>`;
  const slider = el.querySelector<HTMLInputElement>(".timebar input")!;
  const panel = el.querySelector<HTMLElement>(".sector-panel")!;
  let idx = weeks.length - 1;
  let openSector: string | null = null;

  const map = new maplibregl.Map({
    container: el.querySelector<HTMLElement>("#map")!,
    style: STYLE_URL,
    center: [35.8, 48.6],
    zoom: 5.4,
    attributionControl: { compact: true },
  });
  map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");

  const updateTexts = () => {
    const w = weeks[idx];
    el.querySelector(".week-label")!.textContent = `${weekLabel(w.week)} · snapshot du ${fmtDate(w.snapshot)}`;
    el.querySelector(".delta")!.innerHTML = w.delta_km2
      ? `<b class="ru">+${fmt(w.delta_km2.ru_gain)} km² Russie</b> / <b class="ua">+${fmt(w.delta_km2.ua_gain)} km² Ukraine</b> cette semaine · ${fmt(w.occupied_km2)} km² sous contrôle russe`
      : `${fmt(w.occupied_km2)} km² sous contrôle russe`;
    if (openSector) panel.innerHTML = sectorPanelHtml(openSector, weeks, idx, forces?.sectors[openSector]);
  };

  let loadToken = 0;
  const loadWeek = async () => {
    const token = ++loadToken;
    const fc = await loadJSON<FrontFC>(`front/daily/${weeks[idx].snapshot}.geojson`);
    if (token !== loadToken || !fc) return;
    (map.getSource("front") as GeoJSONSource | undefined)?.setData(fc);
    const p = fc.features[0]?.properties;
    const iswDate = isw?.features[0]?.properties.source_updated;
    el.querySelector("#map-src")!.innerHTML =
      (p ? `Front : <a href="${escapeHtml(p.source.url)}" rel="noopener noreferrer" target="_blank">${escapeHtml(p.source.name)}</a> (${declaredByLabel(p.declared_by)})` : "") +
      (iswDate ? `<br/>ISW : état au ${fmtDate(iswDate)}` : "");
  };

  map.on("load", async () => {
    map.addSource("front", { type: "geojson", data: EMPTY });
    map.addSource("isw", { type: "geojson", data: isw ?? EMPTY });
    map.addSource("sectors", { type: "geojson", data: sectors ?? EMPTY });
    for (const l of LAYERS) {
      const s = LAYER_STYLE[l];
      const src = ISW_LAYERS.includes(l) ? "isw" : "front";
      const vis = s.defaultOn ? "visible" : "none";
      if (l === "osint") {
        map.addSource("osint", { type: "geojson", data: osint ? placePoints(osint) : EMPTY });
        map.addLayer({ id: l, type: "circle", source: "osint", layout: { visibility: vis }, paint: {
          "circle-color": s.color, "circle-opacity": s.opacity, "circle-stroke-color": "#111", "circle-stroke-width": 1,
          "circle-radius": ["interpolate", ["linear"], ["get", "n"], 1, 4, 10, 9, 40, 16] } });
        map.on("click", l, (e: MapLayerMouseEvent) => {
          const p = e.features?.[0]?.properties;
          if (!p) return;
          new maplibregl.Popup({ closeButton: true }).setLngLat(e.lngLat).setHTML(
            `<b>${escapeHtml(String(p.place))}</b><br/>${fmt(Number(p.n))} mention(s) en 7 jours, dont ${fmt(Number(p.confirmed))} confirmée(s)<br/>` +
            `<a href="#/osint?place=${encodeURIComponent(String(p.place))}">voir dans le fil OSINT</a>`).addTo(map);
        });
        continue;
      }
      if (l === "fires") {
        const fc: GeoJSON.FeatureCollection = { type: "FeatureCollection", features: (fires?.points ?? []).map((p) => ({
          type: "Feature", properties: { frp: p.frp, date: p.date, time: p.time },
          geometry: { type: "Point", coordinates: [p.lon, p.lat] } })) };
        map.addSource("fires", { type: "geojson", data: fc });
        map.addLayer({ id: l, type: "circle", source: "fires", layout: { visibility: vis }, paint: {
          "circle-color": s.color, "circle-opacity": s.opacity,
          "circle-radius": ["interpolate", ["linear"], ["get", "frp"], 0, 2, 50, 4, 300, 9] } });
        map.on("click", l, (e: MapLayerMouseEvent) => {
          const p = e.features?.[0]?.properties;
          if (!p) return;
          new maplibregl.Popup({ closeButton: true }).setLngLat(e.lngLat).setHTML(
            `<b>Feu détecté</b> · ${fmtDate(String(p.date))} ${String(p.time).slice(0, 2)}:${String(p.time).slice(2)} UTC<br/>` +
            `Puissance radiative : ${fmt(Number(p.frp))} MW<br/><span class="muted">NASA FIRMS (VIIRS) — un feu n'est pas forcément une frappe</span>`).addTo(map);
        });
        continue;
      }
      if (l === "occupied_outline") {
        map.addLayer({ id: l, type: "line", source: "front", filter: ["==", ["get", "layer"], "occupied"],
          layout: { visibility: vis }, paint: { "line-color": s.color, "line-width": 1.4 } });
      } else {
        map.addLayer({ id: l, type: "fill", source: src, filter: ["==", ["get", "layer"], l],
          layout: { visibility: vis }, paint: { "fill-color": s.color, "fill-opacity": s.opacity } });
      }
    }
    map.addLayer({ id: "sectors-fill", type: "fill", source: "sectors", paint: { "fill-color": "#ffffff", "fill-opacity": 0 } });
    map.addLayer({ id: "sectors-line", type: "line", source: "sectors",
      paint: { "line-color": "#e6e8eb", "line-opacity": 0.35, "line-dasharray": [2, 2], "line-width": 1 } });
    map.on("click", "sectors-fill", (e: MapLayerMouseEvent) => {
      openSector = String(e.features?.[0]?.properties?.name ?? "");
      panel.hidden = false;
      updateTexts();
    });
    map.on("mouseenter", "sectors-fill", () => (map.getCanvas().style.cursor = "pointer"));
    map.on("mouseleave", "sectors-fill", () => (map.getCanvas().style.cursor = ""));
    await loadWeek();
  });

  panel.addEventListener("click", (e) => {
    if ((e.target as HTMLElement).closest(".close")) {
      panel.hidden = true;
      openSector = null;
    }
  });
  el.querySelectorAll<HTMLInputElement>(".legend input").forEach((cb) =>
    cb.addEventListener("change", () => {
      if (map.getLayer(cb.dataset.layer!)) map.setLayoutProperty(cb.dataset.layer!, "visibility", cb.checked ? "visible" : "none");
    }),
  );
  slider.addEventListener("input", () => {
    idx = Number(slider.value);
    updateTexts();
  });
  slider.addEventListener("change", loadWeek);
  updateTexts();
};
