/**
 * Scène unique du jumeau : carte MapLibre (satellite, relief, ciel), couches natives fournies par les lentilles.
 * Les lentilles ne manipulent que des sources GeoJSON, des spécifications de couches et des repères HTML.
 */
import * as maplibregl from "maplibre-gl";
import type { LayerSpecification } from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url";
import { BEFORE_LABELS, buildStyle, HILLSHADE_BEFORE, HILLSHADE_LAYER, TERRAIN_OVERVIEW } from "./basemap";
import type { Camera } from "./state";

maplibregl.setWorkerUrl(workerUrl);

/** "none" : pas de carte (WebGL2 absent ou création impossible) — tiroir et frise restent utilisables. */
export type SceneMode = "3d" | "2d" | "none";
/** Vue d'ensemble : légèrement inclinée pour que relief et horizon se lisent dès l'ouverture. */
export const DEFAULT_CAM: Camera = { lon: 35.4, lat: 47.0, zoom: 5.8, pitch: 50, bearing: -6 };
export const DATA_ATTRIBUTION = "Front : DeepStateMap · Feux : NASA FIRMS · Forces : déclarants indiqués";

/** MapLibre 6 exige WebGL2, même en projection plane : sans lui, pas de carte du tout. */
export function sceneMode(gl2: boolean, forced?: string | null): SceneMode {
  if (!gl2) return "none";
  return forced === "2d" ? "2d" : "3d";
}

export function hasWebGL2(): boolean {
  try {
    const gl = document.createElement("canvas").getContext("webgl2");
    gl?.getExtension("WEBGL_lose_context")?.loseContext(); // ne pas garder un contexte de plus
    return !!gl;
  } catch {
    return false;
  }
}

type Handler = (...a: unknown[]) => void;
/** Sous-ensemble de maplibregl.Map utilisé par la scène (remplaçable en test). */
export interface MapLike {
  on(ev: string, a: unknown, b?: unknown): unknown;
  off(ev: string, a: unknown, b?: unknown): unknown;
  once(ev: string, fn: Handler): unknown;
  addSource(id: string, src: unknown): unknown;
  getSource(id: string): unknown;
  addLayer(spec: unknown, before?: string): unknown;
  getLayer(id: string): unknown;
  removeLayer(id: string): unknown;
  setPaintProperty(id: string, prop: string, value: unknown): unknown;
  setFilter(id: string, filter: unknown): unknown;
  addImage(id: string, img: unknown, opts?: unknown): unknown;
  hasImage(id: string): boolean;
  setTerrain(t: { source: string; exaggeration: number } | null): unknown;
  flyTo(o: Record<string, unknown>): unknown;
  project(ll: [number, number]): { x: number; y: number };
  getCenter(): { lng: number; lat: number };
  getZoom(): number; getPitch(): number; getBearing(): number;
  getCanvas(): { style: { cursor: string } };
  remove(): void;
}
export interface MarkerHandle { setLngLat(ll: [number, number]): void; remove(): void }
export type Anchor = "bottom" | "top" | "left" | "right" | "center";
export interface Built { map: MapLike; marker(el: HTMLElement, ll: [number, number], anchor?: Anchor): MarkerHandle }
export type SceneFactory = (container: HTMLElement, mode: "3d" | "2d", cam: Camera) => Built;
export interface RasterSourceSpec {
  tiles: string[]; tileSize: number; minzoom?: number; maxzoom?: number; bounds?: [number, number, number, number]; attribution?: string;
}
export type GeoJSONData = GeoJSON.FeatureCollection | GeoJSON.Feature;
export interface LayerEvent { features?: { properties: Record<string, unknown> }[]; lngLat?: { lng: number; lat: number } }

export interface Scene {
  mode: SceneMode;
  /** Crée la source GeoJSON ou remplace ses données. */
  setSource(id: string, data: GeoJSONData): void;
  /** Crée une source de tuiles raster (sans effet si elle existe déjà). */
  addRasterSource(id: string, spec: RasterSourceSpec): void;
  /** Ajoute les couches absentes, sous les étiquettes du fond de carte sauf `before` explicite. */
  addLayers(specs: LayerSpecification[], before?: string): void;
  removeLayers(ids: string[]): void;
  setPaint(id: string, prop: string, value: unknown): void;
  addImage(id: string, img: HTMLImageElement | ImageData, pixelRatio?: number): void;
  addMarker(el: HTMLElement, ll: [number, number], anchor?: Anchor): MarkerHandle;
  setFilter(id: string, filter: unknown): void;
  /** Coordonnées écran d'un point (null sans carte). */
  project(ll: [number, number]): { x: number; y: number } | null;
  /** Événement de couche (clic, survol) ; renvoie la fonction de désabonnement. */
  onLayer(ev: "click" | "mousemove" | "mouseleave", layer: string, fn: (e: LayerEvent) => void): () => void;
  /** Mouvement de caméra (chaque image) ; renvoie la fonction de désabonnement. */
  onMove(fn: () => void): () => void;
  setCursor(c: string): void;
  flyTo(cam: Partial<Camera>, opts?: { duration?: number; terrain?: number }): void;
  camera(): Camera;
  onCamera(fn: (c: Camera) => void): void;
  /** Appelée une fois si l'image satellite ne se charge pas (plusieurs échecs, aucun succès). */
  onImageryFailure(fn: () => void): void;
  /** Vrai dès qu'une tuile satellite est arrivée (le rendu logiciel peut retarder `load` bien au-delà). */
  imageryReceived(): boolean;
  /** Résolue au chargement du style. */
  ready: Promise<void>;
  loaded(): boolean;
  destroy(): void;
}

/** Scène sans carte : mêmes méthodes, sans effet. */
function emptyScene(cam: Camera | null): Scene {
  const c = cam ?? DEFAULT_CAM;
  const noop = () => {};
  return {
    mode: "none", ready: Promise.resolve(), loaded: () => false, camera: () => c,
    setSource: noop, addRasterSource: noop, addLayers: noop, removeLayers: noop, setPaint: noop, addImage: noop,
    addMarker: () => ({ setLngLat: noop, remove: noop }), setFilter: noop, project: () => null, onLayer: () => noop, onMove: () => noop,
    setCursor: noop, flyTo: noop, onCamera: noop, onImageryFailure: noop, imageryReceived: () => false, destroy: noop,
  };
}

const defaultFactory: SceneFactory = (container, mode, cam) => {
  const map = new maplibregl.Map({
    container, style: buildStyle(mode), center: [cam.lon, cam.lat], zoom: cam.zoom,
    pitch: mode === "3d" ? cam.pitch : 0, bearing: cam.bearing, maxPitch: mode === "3d" ? 75 : 0,
    attributionControl: false, fadeDuration: 150,
  });
  map.addControl(new maplibregl.AttributionControl({ compact: true, customAttribution: DATA_ATTRIBUTION }), "bottom-right");
  // repliée par défaut : le badge d'imagerie porte déjà le crédit des images visibles
  map.once("load", () => container.querySelector(".maplibregl-ctrl-attrib")?.classList.remove("maplibregl-compact-show"));
  // bandeau (haut) et frise (bas) recouvrent la carte : le centre visuel en tient compte
  map.setPadding({ top: 60, bottom: container.clientWidth >= 900 ? 96 : 150, left: 0, right: 0 });
  map.addControl(new maplibregl.NavigationControl({ visualizePitch: true }), "bottom-right");
  return {
    map: map as unknown as MapLike,
    marker(el, ll, anchor = "bottom") {
      const m = new maplibregl.Marker({ element: el, anchor }).setLngLat(ll).addTo(map);
      return { setLngLat: (p) => void m.setLngLat(p), remove: () => void m.remove() };
    },
  };
};

const IMAGERY_SOURCES = new Set(["s2", "esri"]);

export function createScene(container: HTMLElement, opts: { mode: SceneMode; cam: Camera | null },
                            factory: SceneFactory = defaultFactory): Scene {
  const { mode } = opts;
  if (mode === "none") return emptyScene(opts.cam);
  let built: Built;
  try {
    built = factory(container, mode, opts.cam ?? DEFAULT_CAM);
  } catch (e) {
    console.warn("Carte 3D indisponible :", e);
    return emptyScene(opts.cam);
  }
  const { map } = built;
  const camSubs: ((c: Camera) => void)[] = [];
  const pending: (() => void)[] = [];
  let isLoaded = false;
  let destroyed = false;
  let exaggeration = mode === "3d" ? TERRAIN_OVERVIEW : 0;
  const whenLoaded = (fn: () => void) => { if (isLoaded) fn(); else pending.push(fn); };

  const ready = new Promise<void>((resolve) => {
    map.once("load", () => {
      performance.mark("twin:first-frame"); // style chargé et première image de la carte rendue
      isLoaded = true;
      if (mode === "3d") {
        map.setTerrain({ source: "terrain", exaggeration }); // relief dès l'ouverture
        // ombrage après la première image : dans le style, il retarderait `load` de toutes les tuiles d'altitude
        map.addLayer(HILLSHADE_LAYER, map.getLayer(HILLSHADE_BEFORE) ? HILLSHADE_BEFORE : undefined);
      }
      pending.splice(0).forEach((fn) => fn());
      resolve();
    });
  });

  // image satellite indisponible : plusieurs échecs et aucune tuile reçue
  let imageryOk = 0;
  let imageryErr = 0;
  let failSubs: (() => void)[] = [];
  map.on("sourcedata", (e: unknown) => {
    const ev = e as { sourceId?: string; tile?: unknown };
    if (ev.tile && ev.sourceId && IMAGERY_SOURCES.has(ev.sourceId)) imageryOk++;
  });
  map.on("error", (e: unknown) => {
    const ev = e as { sourceId?: string };
    if (!ev.sourceId || !IMAGERY_SOURCES.has(ev.sourceId)) return;
    imageryErr++;
    if (imageryErr >= 3 && imageryOk === 0 && failSubs.length) {
      const subs = failSubs;
      failSubs = [];
      subs.forEach((fn) => fn());
    }
  });

  const camera = (): Camera => {
    const c = map.getCenter();
    return { lon: c.lng, lat: c.lat, zoom: map.getZoom(), pitch: map.getPitch(), bearing: map.getBearing() };
  };
  map.on("moveend", () => camSubs.forEach((fn) => fn(camera())));

  return {
    mode, ready, camera,
    loaded: () => isLoaded,
    destroy() {
      destroyed = true;
      camSubs.length = 0;
      pending.length = 0;
      map.remove();
    },
    setSource(id, data) {
      whenLoaded(() => {
        const src = map.getSource(id) as { setData?(d: unknown): void } | undefined;
        if (src?.setData) src.setData(data);
        else map.addSource(id, { type: "geojson", data, tolerance: 0.2 });
      });
    },
    addRasterSource(id, spec) {
      whenLoaded(() => { if (!map.getSource(id)) map.addSource(id, { type: "raster", ...spec }); });
    },
    addLayers(specs, before = BEFORE_LABELS) {
      whenLoaded(() => {
        // référence absente (couche pas encore ajoutée) : sous les étiquettes, jamais par-dessus
        const at = map.getLayer(before) ? before : map.getLayer(BEFORE_LABELS) ? BEFORE_LABELS : undefined;
        for (const s of specs) if (!map.getLayer(s.id)) map.addLayer(s, at);
      });
    },
    removeLayers(ids) {
      whenLoaded(() => { for (const id of ids) if (map.getLayer(id)) map.removeLayer(id); });
    },
    setPaint(id, prop, value) {
      whenLoaded(() => { if (map.getLayer(id)) map.setPaintProperty(id, prop, value); });
    },
    addImage(id, img, pixelRatio = 2) {
      whenLoaded(() => { if (!map.hasImage(id)) map.addImage(id, img, { pixelRatio }); });
    },
    addMarker: (el, ll, anchor) => built.marker(el, ll, anchor),
    setFilter(id, filter) {
      whenLoaded(() => { if (map.getLayer(id)) map.setFilter(id, filter); });
    },
    project: (ll) => (destroyed ? null : map.project(ll)),
    onLayer(ev, layer, fn) {
      const h = fn as Handler;
      map.on(ev, layer, h);
      return () => { if (!destroyed) map.off(ev, layer, h); };
    },
    onMove(fn) {
      map.on("move", fn);
      return () => { if (!destroyed) map.off("move", fn); };
    },
    setCursor(c) { if (!destroyed) map.getCanvas().style.cursor = c; },
    flyTo(cam, o = {}) {
      if (mode === "3d" && o.terrain !== undefined && o.terrain !== exaggeration) {
        exaggeration = o.terrain;
        whenLoaded(() => map.setTerrain({ source: "terrain", exaggeration: o.terrain! }));
      }
      const target: Record<string, unknown> = { duration: o.duration ?? 1500, essential: true };
      if (cam.lon !== undefined && cam.lat !== undefined) target.center = [cam.lon, cam.lat];
      if (cam.zoom !== undefined) target.zoom = cam.zoom;
      if (cam.bearing !== undefined) target.bearing = cam.bearing;
      if (cam.pitch !== undefined) target.pitch = mode === "3d" ? cam.pitch : 0;
      map.flyTo(target);
    },
    onCamera(fn) { camSubs.push(fn); },
    onImageryFailure(fn) { failSubs.push(fn); },
    imageryReceived: () => imageryOk > 0,
  };
}
