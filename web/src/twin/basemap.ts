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
export const TERRAIN_BATTLE = 2.2; // le Donbass est peu accidenté : 1,6 restait à peine perceptible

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

/**
 * Nom des localités ukrainiennes. `name:fr` d'OSM vient souvent de Wikipédia : excellent pour les villes et les bourgs
 * connus (Bakhmout, Tchassiv Iar), douteux pour les villages (homonymies « Andriïvka (oblast de Donetsk) », formes
 * allemandes ou fautives) et pour quelques bourgs translittérés du russe ou d'un ancien nom. Dans ces cas : `name:latin`,
 * la translittération officielle ukrainienne. « Niou-Iork » est Niu-York, bourg de l'oblast de Donetsk près de Toretsk.
 */
const FR = ["coalesce", ["get", "name:fr"], ""] as ExpressionSpecification;
const LATIN = ["coalesce", ["get", "name:latin"], ["get", "name"]] as ExpressionSpecification;
export const placeName: ExpressionSpecification = ["case",
  ["==", FR, "Kiev"], "Kyiv",
  ["any", ["==", FR, ""], ["==", ["get", "class"], "village"], ["in", "(", FR], ["in", ",", FR],
    ["in", FR, ["literal", ["Niou-Iork", "Alexandrovskoïe", "Petrivka", "Paraskowijiwka"]]]], LATIN,
  FR];

/** Capitales voisines étiquetées en vue lointaine (± 0,3°) : Varsovie, Bratislava, Budapest, Bucarest, Chișinău, Minsk. */
const box = (lon: number, lat: number, d = 0.3) =>
  [[[lon - d, lat - d], [lon + d, lat - d], [lon + d, lat + d], [lon - d, lat + d], [lon - d, lat - d]]];
export const NEIGHBOUR_CAPITALS: GeoJSON.MultiPolygon = { type: "MultiPolygon", coordinates: [
  box(21.01, 52.23), box(17.11, 48.15), box(19.04, 47.5), box(26.1, 44.43), box(28.86, 47.01), box(27.56, 53.9)] };
/** Emprise des pays voisins : leurs noms seuls, pas ceux du reste de l'Europe à l'horizon du globe. */
export const NEAR_UKRAINE: GeoJSON.Polygon = { type: "Polygon", coordinates: [[[14, 43], [44, 43], [44, 55.2], [14, 55.2], [14, 43]]] };

/** Contour grossier de l'Ukraine (frontières de 1991, ≈ 10 km) : villes ukrainiennes en avant, voisines atténuées. */
export const UKRAINE_OUTLINE: GeoJSON.Polygon = { type: "Polygon", coordinates: [[[22.1,48.3],[22.0,48.6],[22.6,49.2],[22.6,49.6],[24.0,50.6],[23.5,51.3],[23.5,51.7],[25.1,52.0],[30.4,51.5],[30.9,52.2],[32.1,52.1],[32.3,52.4],[33.8,52.5],[34.5,51.8],[34.3,51.6],[34.4,51.4],[35.4,51.1],[35.7,50.5],[36.6,50.3],[37.4,50.5],[38.0,50.1],[38.3,50.2],[40.2,49.7],[40.3,49.3],[40.0,49.0],[40.1,48.8],[39.9,48.6],[40.1,48.2],[39.8,47.7],[38.9,47.8],[38.4,47.5],[38.2,46.9],[37.6,47.0],[36.8,46.5],[35.9,46.6],[35.0,46.0],[35.5,45.4],[35.8,45.6],[36.7,45.5],[36.5,45.0],[35.6,45.0],[33.9,44.3],[33.3,44.5],[33.5,45.0],[32.4,45.3],[32.5,45.5],[33.1,45.9],[31.5,46.2],[31.4,46.5],[30.9,46.5],[29.9,45.5],[29.8,45.1],[29.4,45.3],[28.8,45.1],[28.3,45.2],[28.1,45.5],[28.8,46.1],[28.9,46.5],[29.6,46.5],[29.8,46.7],[29.5,46.9],[29.0,47.5],[29.1,47.8],[28.7,48.0],[28.5,48.0],[27.5,48.4],[24.9,47.6],[24.5,47.8],[23.2,48.0],[22.9,47.8],[22.1,48.3]]] };
const inUkraine = ["within", UKRAINE_OUTLINE] as unknown as ExpressionSpecification;

const touchesUkraine: ExpressionSpecification = ["any", ["==", ["get", "adm0_l"], "UKR"], ["==", ["get", "adm0_r"], "UKR"]];

export type BasemapMode = "3d" | "2d";

/**
 * Ombrage du relief, posé sur l'image satellite. Le Donbass est un plateau de collines douces : même exagéré, le
 * relief 3D se lit mal ; un ombrage à lumière rasante (nord-ouest, 25° au-dessus de l'horizon) révèle vallons et
 * crêtes. Effet « multiplication » : ombres presque noires, reflets très faibles ; plus marqué en bataille (zoom ≥ 9).
 * Ajouté par la scène après la première image (comme le relief), dans sa propre source raster-dem.
 */
export const HILLSHADE_BEFORE = "veil";
export const HILLSHADE_LAYER = {
  id: "hillshade", type: "hillshade", source: "hillshade",
  paint: {
    "hillshade-method": "standard",
    "hillshade-illumination-direction": 315, "hillshade-illumination-altitude": 25, "hillshade-illumination-anchor": "map",
    "hillshade-shadow-color": "#05080c", "hillshade-highlight-color": "rgba(255,244,225,0.12)",
    "hillshade-accent-color": "rgba(5,8,12,0.25)",
    "hillshade-exaggeration": ["interpolate", ["linear"], ["zoom"], 5, 0.3, 8, 0.45, 10, 0.75, 13, 0.7],
  },
} as const satisfies LayerSpecification;

/**
 * Villes ukrainiennes du fond de carte ; `exclude` : noms déjà étiquetés par une lentille (localités clés d'une
 * bataille), pour ne pas les écrire deux fois.
 */
export function placesFilter(exclude: string[] = []): ExpressionSpecification {
  const f: ExpressionSpecification = ["all", inUkraine, ["any",
    ["all", ["==", ["get", "class"], "city"], ["<=", ["get", "rank"], ["step", ["zoom"], 5, 6.5, 7, 8, 12]]],
    ["all", ["==", ["get", "class"], "town"], [">=", ["zoom"], 9]],
    ["all", ["==", ["get", "class"], "village"], [">=", ["zoom"], 11.5]]]];
  if (exclude.length) {
    f.push(["!", ["in", ["coalesce", ["get", "name:fr"], ["get", "name:latin"], ""], ["literal", exclude]]] as ExpressionSpecification);
    f.push(["!", ["in", ["coalesce", ["get", "name:latin"], ""], ["literal", exclude]]] as ExpressionSpecification);
  }
  return f;
}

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
      filter: placesFilter(),
      layout: {
        "text-field": placeName, "text-font": FONT,
        "text-size": ["interpolate", ["linear"], ["zoom"], 5, ["match", ["get", "class"], "city", 12.5, 11], 10, ["match", ["get", "class"], "city", 15, "town", 13, 11.5]],
        "text-max-width": 8, "text-padding": 6, "symbol-sort-key": ["get", "rank"],
        "text-variable-anchor": ["top", "bottom", "left", "right"], "text-radial-offset": 0.5,
      },
      paint: { "text-color": "#f3f5f7", "text-halo-color": "rgba(6,9,13,.85)", "text-halo-width": 1.4, "text-halo-blur": 0.5 },
    },
    {
      id: "lbl-places-abroad", type: "symbol", source: "ofm", "source-layer": "place", maxzoom: 7.5,
      filter: ["all", ["!", inUkraine], ["==", ["get", "class"], "city"],
               ["within", NEIGHBOUR_CAPITALS] as unknown as ExpressionSpecification],
      layout: { "text-field": NAME, "text-font": FONT, "text-size": 11, "text-padding": 8, "symbol-sort-key": ["get", "rank"] },
      paint: { "text-color": "rgba(225,230,236,.62)", "text-halo-color": "rgba(6,9,13,.75)", "text-halo-width": 1.2 },
    },
    {
      id: "lbl-countries", type: "symbol", source: "ofm", "source-layer": "place", maxzoom: 7,
      filter: ["all", ["==", ["get", "class"], "country"], ["has", "iso_a2"], ["within", NEAR_UKRAINE] as unknown as ExpressionSpecification],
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
    // mêmes tuiles (cache HTTP partagé) ; maxzoom 12 : l'ombrage n'a pas besoin du détail maximal
    style.sources.hillshade = { type: "raster-dem", tiles: [TERRAIN_URL], encoding: "terrarium", tileSize: 256, maxzoom: 12 };
    // relief activé par la scène juste après la première image (`load`) : avec lui dans le style, la première
    // image attendrait toutes les tuiles d'altitude et coûterait plusieurs secondes de plus en rendu logiciel
    // globe aux faibles zooms, mercator au-delà (transition native)
    style.projection = { type: ["interpolate", ["linear"], ["zoom"], 6, "vertical-perspective", 7.5, "mercator"] };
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

/** Crédit court des images visibles (l'attribution complète reste dans le bouton « i » de la carte). */
export function imageryCredit(zoom: number): string {
  const s2 = "© EOX, Copernicus Sentinel 2024 (CC BY-NC-SA 4.0)";
  const esri = "© Esri, Maxar, Earthstar Geographics";
  if (zoom < ESRI_FADE[0]) return s2;
  if (zoom < ESRI_FADE[1]) return `${esri} · ${s2}`;
  return esri;
}
