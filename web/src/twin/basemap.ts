/**
 * Fond de carte du jumeau, construit dans le code (aucune URL de style distante) :
 * image satellite (Sentinel-2 cloudless 2024 puis Esri à partir du zoom 12), relief Terrarium, ciel et brume,
 * frontières et noms de villes en français tirés des tuiles vectorielles OpenFreeMap.
 */
import type { ExpressionSpecification, LayerSpecification, StyleSpecification } from "maplibre-gl";

/** WMTS EOX en 3857 : l'ordre est {z}/{y}/{x} (TileMatrix/TileRow/TileCol). */
export const S2_URL = "https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless-2024_3857/default/g/{z}/{y}/{x}.jpg";
export const ESRI_URL = "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}";
export const TERRAIN_URL = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png";
export const OFM_URL = "https://tiles.openfreemap.org/planet";
export const GLYPHS_URL = "https://tiles.openfreemap.org/fonts/{fontstack}/{range}.pbf";
export const FONT = ["Noto Sans Regular"];
export const FONT_BOLD = ["Noto Sans Bold"];

/** Fondu Sentinel-2 → Esri, en zoom de la caméra. */
export const ESRI_FADE: [number, number] = [11.5, 12.5];
/** Exagération du relief : vue d'ensemble, bataille. */
export const TERRAIN_OVERVIEW = 1.3;
export const TERRAIN_BATTLE = 1.6;

export const ATTRIB = {
  s2: '<a href="https://s2maps.eu" target="_blank" rel="noopener">Sentinel-2 cloudless 2024</a> par EOX IT Services GmbH (données Copernicus Sentinel modifiées 2024, CC BY-NC-SA 4.0)',
  esri: "Imagerie © Esri, Maxar, Earthstar Geographics et la communauté des utilisateurs SIG",
  terrain: "Relief : AWS Terrain Tiles (Mapzen, SRTM)",
  ofm: '<a href="https://openfreemap.org" target="_blank" rel="noopener">OpenFreeMap</a> © <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">contributeurs OpenStreetMap</a>',
};

/** Première couche d'étiquettes : les couches de données s'insèrent juste dessous. */
export const BEFORE_LABELS = "lbl-places";

/** Nom affiché : français, à défaut latin ; quelques usages ukrainiens rétablis. */
const NAME: ExpressionSpecification = ["match", ["coalesce", ["get", "name:fr"], ""], "Kiev", "Kyiv",
  ["coalesce", ["get", "name:fr"], ["get", "name:latin"], ["get", "name"]]];

const touchesUkraine: ExpressionSpecification = ["any", ["==", ["get", "adm0_l"], "UKR"], ["==", ["get", "adm0_r"], "UKR"]];

export type BasemapMode = "3d" | "2d";

export function buildStyle(mode: BasemapMode): StyleSpecification {
  const layers: LayerSpecification[] = [
    { id: "bg", type: "background", paint: { "background-color": "#0b0f14" } },
    {
      id: "sat-s2", type: "raster", source: "s2", maxzoom: ESRI_FADE[1],
      paint: {
        "raster-opacity": ["interpolate", ["linear"], ["zoom"], ESRI_FADE[0], 1, ESRI_FADE[1], 0],
        "raster-saturation": -0.25, "raster-brightness-max": 0.85, "raster-contrast": 0.08, "raster-fade-duration": 200,
      },
    },
    {
      id: "sat-esri", type: "raster", source: "esri", minzoom: ESRI_FADE[0],
      paint: {
        "raster-opacity": ["interpolate", ["linear"], ["zoom"], ESRI_FADE[0], 0, ESRI_FADE[1], 1],
        "raster-saturation": -0.25, "raster-brightness-max": 0.85, "raster-fade-duration": 200,
      },
    },
    // voile très léger : uniformise les deux sources et fait ressortir les données
    { id: "veil", type: "background", paint: { "background-color": "#0b1420", "background-opacity": 0.12 } },
    {
      id: "bnd-oblast", type: "line", source: "ofm", "source-layer": "boundary", minzoom: 5,
      filter: ["all", ["==", ["get", "admin_level"], 4], ["==", ["get", "maritime"], 0]],
      paint: { "line-color": "#e8edf2", "line-opacity": ["interpolate", ["linear"], ["zoom"], 5, 0.18, 9, 0.3],
               "line-width": 0.8, "line-dasharray": [3, 2] },
    },
    {
      id: "bnd-country", type: "line", source: "ofm", "source-layer": "boundary",
      filter: ["all", ["==", ["get", "admin_level"], 2], ["==", ["get", "maritime"], 0], ["!", touchesUkraine]],
      paint: { "line-color": "#d9dee5", "line-opacity": 0.35, "line-width": 1 },
    },
    {
      id: "bnd-ukraine-halo", type: "line", source: "ofm", "source-layer": "boundary",
      filter: ["all", ["==", ["get", "admin_level"], 2], ["==", ["get", "maritime"], 0], touchesUkraine],
      paint: { "line-color": "#0b0f14", "line-opacity": 0.5, "line-width": 4, "line-blur": 2 },
    },
    {
      id: "bnd-ukraine", type: "line", source: "ofm", "source-layer": "boundary",
      filter: ["all", ["==", ["get", "admin_level"], 2], ["==", ["get", "maritime"], 0], touchesUkraine],
      paint: { "line-color": "#f4e7a1", "line-opacity": 0.85, "line-width": ["interpolate", ["linear"], ["zoom"], 4, 1.2, 10, 2] },
    },
    {
      id: BEFORE_LABELS, type: "symbol", source: "ofm", "source-layer": "place",
      filter: ["any",
        ["all", ["==", ["get", "class"], "city"], ["<=", ["get", "rank"], ["step", ["zoom"], 5, 6, 7, 8, 12]]],
        ["all", ["==", ["get", "class"], "town"], [">=", ["zoom"], 9]],
        ["all", ["==", ["get", "class"], "village"], [">=", ["zoom"], 11.5]]],
      layout: {
        "text-field": NAME, "text-font": FONT,
        "text-size": ["interpolate", ["linear"], ["zoom"], 5, ["match", ["get", "class"], "city", 12.5, 11], 10, ["match", ["get", "class"], "city", 15, "town", 13, 11.5]],
        "text-max-width": 8, "text-padding": 6, "symbol-sort-key": ["get", "rank"],
        "text-variable-anchor": ["top", "bottom", "left", "right"], "text-radial-offset": 0.5,
      },
      paint: { "text-color": "#f3f5f7", "text-halo-color": "rgba(6,9,13,.85)", "text-halo-width": 1.4, "text-halo-blur": 0.5 },
    },
    {
      id: "lbl-countries", type: "symbol", source: "ofm", "source-layer": "place", maxzoom: 7,
      filter: ["all", ["==", ["get", "class"], "country"], ["has", "iso_a2"]],
      layout: { "text-field": ["upcase", NAME], "text-font": FONT_BOLD, "text-size": 12, "text-letter-spacing": 0.25,
                "text-max-width": 10 },
      paint: { "text-color": "rgba(240,236,220,.72)", "text-halo-color": "rgba(6,9,13,.7)", "text-halo-width": 1.2 },
    },
  ];
  const style: StyleSpecification = {
    version: 8,
    glyphs: GLYPHS_URL,
    sources: {
      s2: { type: "raster", tiles: [S2_URL], tileSize: 256, maxzoom: 14, attribution: ATTRIB.s2 },
      esri: { type: "raster", tiles: [ESRI_URL], tileSize: 256, maxzoom: 18, attribution: ATTRIB.esri },
      ofm: { type: "vector", url: OFM_URL, attribution: ATTRIB.ofm },
    },
    layers,
  };
  if (mode === "3d") {
    style.sources.terrain = { type: "raster-dem", tiles: [TERRAIN_URL], encoding: "terrarium", tileSize: 256, maxzoom: 14,
                              attribution: ATTRIB.terrain };
    style.terrain = { source: "terrain", exaggeration: TERRAIN_OVERVIEW };
    // globe aux faibles zooms, mercator au-delà (transition native)
    style.projection = { type: ["interpolate", ["linear"], ["zoom"], 5.5, "vertical-perspective", 7, "mercator"] };
    style.sky = {
      "sky-color": "#0d2340", "horizon-color": "#9fb7cf", "fog-color": "#a9bccd", "sky-horizon-blend": 0.6,
      "horizon-fog-blend": 0.55, "fog-ground-blend": 0.75,
      "atmosphere-blend": ["interpolate", ["linear"], ["zoom"], 3, 1, 7, 0.4, 10, 0],
    };
  } else {
    style.projection = { type: "mercator" };
  }
  return style;
}

/**
 * Badge d'imagerie : la ou les sources effectivement visibles. Le fondu porte sur toute l'image (il dépend du
 * zoom de la caméra, pas de la distance) : entre 11,5 et 12,5, les deux sources sont mêlées partout.
 */
export function imageryLabel(zoom: number): string {
  const S2 = "Sentinel-2 cloudless 2024";
  const ESRI = "Esri World Imagery (prises 2019-2023)";
  if (zoom < ESRI_FADE[0]) return S2;
  if (zoom < ESRI_FADE[1]) return `${ESRI} fondue avec ${S2}`;
  return ESRI;
}
