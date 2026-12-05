/** Scène unique du jumeau : carte MapLibre (globe + relief Terrarium) surmontée d'un overlay deck.gl. */
import type { Layer } from "@deck.gl/core";
import { MapboxOverlay } from "@deck.gl/mapbox";
import * as maplibregl from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url";
import type { Camera } from "./state";

maplibregl.setWorkerUrl(workerUrl);

/** "none" : pas de carte (WebGL2 absent ou création impossible) — panneau et frise restent utilisables. */
export type SceneMode = "3d" | "2d" | "none";
export const STYLE_URL = "https://tiles.openfreemap.org/styles/dark";
export const TERRAIN_URL = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png";
export const DEFAULT_CAM: Camera = { lon: 34.0, lat: 48.3, zoom: 5.3, pitch: 0, bearing: 0 };
const ATTRIBUTION = [
  "© OpenStreetMap (ODbL)", "OpenFreeMap", "Relief : AWS Terrain Tiles", "Front : DeepStateMap, ISW",
  "Feux : NASA FIRMS", "Aide : Kiel Institute",
].join(" · ");

/**
 * deck.gl 9.4 (@deck.gl/mapbox) lit `map.transform.{height, elevation}`, que MapLibre 6 ne publie plus.
 * On les fournit à partir de l'API publique ; à retirer quand deck.gl prendra MapLibre 6 en charge.
 */
export function shimTransform(map: maplibregl.Map): void {
  if ((map as unknown as { transform?: unknown }).transform !== undefined) return;
  Object.defineProperty(map, "transform", {
    configurable: true,
    get: () => ({ height: map.getCanvas().clientHeight, elevation: map.getTerrain() ? map.getCenterElevation() : 0 }),
  });
}

/** MapLibre 6 et deck.gl 9 exigent WebGL2, même en projection plane : sans lui, pas de carte du tout. */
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

/** Sous-ensemble de maplibregl.Map utilisé par la scène (remplaçable en test). */
export interface MapLike {
  on(ev: string, fn: (...a: unknown[]) => void): unknown;
  once(ev: string, fn: (...a: unknown[]) => void): unknown;
  addSource(id: string, src: unknown): unknown;
  getSource(id: string): unknown;
  setTerrain(t: { source: string; exaggeration: number } | null): unknown;
  setProjection(p: { type: string }): unknown;
  flyTo(o: Record<string, unknown>): unknown;
  getCenter(): { lng: number; lat: number };
  getZoom(): number; getPitch(): number; getBearing(): number;
  addControl(c: unknown, pos?: string): unknown;
  isStyleLoaded(): boolean | void;
  remove(): void;
}
export interface OverlayLike { setProps(p: { layers: Layer[] }): void; finalize(): void }

export interface Scene {
  map: MapLike;
  mode: SceneMode;
  setLayers(owner: string, layers: Layer[]): void;
  flyTo(cam: Partial<Camera>, opts?: { duration?: number; terrain?: number }): void;
  camera(): Camera;
  onCamera(fn: (c: Camera) => void): void;
  /** Résolue au chargement du style ; ne l'est jamais si le fond de carte est inaccessible : ne pas l'attendre. */
  ready: Promise<void>;
  loaded(): boolean;
  destroy(): void;
}

/** Scène sans carte : mêmes méthodes, sans effet. */
function emptyScene(cam: Camera | null): Scene {
  const c = cam ?? DEFAULT_CAM;
  return {
    map: null as unknown as MapLike, mode: "none", ready: Promise.resolve(), loaded: () => false,
    camera: () => c, setLayers() {}, flyTo() {}, onCamera() {}, destroy() {},
  };
}

export interface SceneFactory { (container: HTMLElement, mode: SceneMode, cam: Camera): { map: MapLike; overlay: OverlayLike } }

const defaultFactory: SceneFactory = (container, mode, cam) => {
  const map = new maplibregl.Map({
    container, style: STYLE_URL, center: [cam.lon, cam.lat], zoom: cam.zoom,
    pitch: mode === "3d" ? cam.pitch : 0, bearing: cam.bearing, maxPitch: mode === "3d" ? 75 : 0,
    attributionControl: { compact: true, customAttribution: ATTRIBUTION },
  });
  shimTransform(map);
  // le panneau (droite) et la frise (bas) recouvrent la carte : le centre visuel en tient compte
  const wide = container.clientWidth >= 900;
  map.setPadding({ top: 50, bottom: wide ? 90 : Math.round(container.clientHeight * 0.45), left: 0,
                   right: wide ? Math.min(400, container.clientWidth * 0.4) : 0 });
  map.addControl(new maplibregl.NavigationControl({ visualizePitch: true }), "bottom-left");
  const overlay = new MapboxOverlay({
    interleaved: true, layers: [],
    getTooltip: ({ object }) => (object && typeof object.tooltip === "string" ? { text: object.tooltip } : null),
  });
  map.addControl(overlay);
  return { map: map as unknown as MapLike, overlay };
};

export function createScene(container: HTMLElement, opts: { mode: SceneMode; cam: Camera | null },
                            factory: SceneFactory = defaultFactory): Scene {
  const { mode } = opts;
  if (mode === "none") return emptyScene(opts.cam);
  let built: { map: MapLike; overlay: OverlayLike };
  try {
    built = factory(container, mode, opts.cam ?? DEFAULT_CAM);
  } catch (e) {
    console.warn("Carte 3D indisponible :", e);
    return emptyScene(opts.cam);
  }
  const { map, overlay } = built;
  const owners = new Map<string, Layer[]>();
  const camSubs: ((c: Camera) => void)[] = [];
  let terrainOn = false;
  let isLoaded = false;
  let wantedTerrain: number | null = null; // relief demandé avant le chargement du style

  const applyTerrain = (ex: number) => {
    const on = ex > 1;
    if (on || terrainOn) map.setTerrain(on ? { source: "terrain", exaggeration: ex } : null);
    terrainOn = on;
  };
  const ready = new Promise<void>((resolve) => {
    map.once("load", () => {
      performance.mark("twin:first-frame"); // style chargé et première image de la carte rendue
      isLoaded = true;
      if (mode === "3d") {
        map.setProjection({ type: "globe" });
        map.addSource("terrain", { type: "raster-dem", tiles: [TERRAIN_URL], encoding: "terrarium", tileSize: 256,
                                   maxzoom: 14 });
        if (wantedTerrain !== null) applyTerrain(wantedTerrain);
      }
      resolve();
    });
  });

  const camera = (): Camera => {
    const c = map.getCenter();
    return { lon: c.lng, lat: c.lat, zoom: map.getZoom(), pitch: map.getPitch(), bearing: map.getBearing() };
  };
  map.on("moveend", () => camSubs.forEach((fn) => fn(camera())));

  return {
    map, mode, ready, camera,
    loaded: () => isLoaded,
    destroy() {
      camSubs.length = 0;
      try { overlay.finalize(); } finally { map.remove(); }
    },
    setLayers(owner, layers) {
      owners.set(owner, layers);
      overlay.setProps({ layers: [...owners.values()].flat() });
    },
    flyTo(cam, o = {}) {
      if (mode === "3d" && o.terrain !== undefined) {
        if (isLoaded) applyTerrain(o.terrain); else wantedTerrain = o.terrain;
      }
      const target: Record<string, unknown> = { duration: o.duration ?? 1500, essential: true };
      if (cam.lon !== undefined && cam.lat !== undefined) target.center = [cam.lon, cam.lat];
      if (cam.zoom !== undefined) target.zoom = cam.zoom;
      if (cam.bearing !== undefined) target.bearing = cam.bearing;
      if (cam.pitch !== undefined) target.pitch = mode === "3d" ? cam.pitch : 0;
      map.flyTo(target);
    },
    onCamera(fn) { camSubs.push(fn); },
  };
}
