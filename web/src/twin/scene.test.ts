import { describe, expect, it, vi } from "vitest";
import { createScene, sceneMode, type MapLike, type SceneMode } from "./scene";

describe("sceneMode", () => {
  it("sans WebGL2 → pas de carte (MapLibre 6 exige WebGL2)", () => expect(sceneMode(false)).toBe("none"));
  it("forcé en 2d", () => expect(sceneMode(true, "2d")).toBe("2d"));
  it("par défaut 3d", () => expect(sceneMode(true)).toBe("3d"));
  it("valeur forcée inconnue ignorée", () => expect(sceneMode(true, "xyz")).toBe("3d"));
});

function fakeScene(mode: SceneMode, opts: { deferLoad?: boolean } = {}) {
  const handlers: Record<string, ((...a: unknown[]) => void)[]> = {};
  const layers: string[] = [];
  const sources = new Map<string, { setData: ReturnType<typeof vi.fn> }>();
  const map = {
    on: vi.fn((ev: string, a: unknown, b?: unknown) => { (handlers[ev] ??= []).push((b ?? a) as () => void); }),
    off: vi.fn(),
    once: vi.fn((ev: string, fn: () => void) => { (handlers[ev] ??= []).push(fn); }),
    addSource: vi.fn((id: string) => { sources.set(id, { setData: vi.fn() }); }),
    getSource: vi.fn((id: string) => sources.get(id)),
    addLayer: vi.fn((s: { id: string }, before?: string) => {
      const i = before ? layers.indexOf(before) : -1;
      if (i >= 0) layers.splice(i, 0, s.id); else layers.push(s.id);
    }),
    getLayer: vi.fn((id: string) => (layers.includes(id) ? { id } : undefined)),
    removeLayer: vi.fn((id: string) => { layers.splice(layers.indexOf(id), 1); }),
    setPaintProperty: vi.fn(), setFilter: vi.fn(), addImage: vi.fn(), hasImage: vi.fn(() => false),
    setTerrain: vi.fn(), flyTo: vi.fn(), project: vi.fn(() => ({ x: 1, y: 2 })),
    getCenter: () => ({ lng: 37, lat: 48 }), getZoom: () => 6, getPitch: () => 0, getBearing: () => 0,
    getCanvas: () => ({ style: { cursor: "" } }), remove: vi.fn(),
  } satisfies MapLike;
  layers.push("bg", "veil", "lbl-places");
  const marker = vi.fn(() => ({ setLngLat: vi.fn(), remove: vi.fn() }));
  const scene = createScene(document.createElement("div"), { mode, cam: null }, () => ({ map, marker }));
  const fire = (ev: string, ...a: unknown[]) => handlers[ev]?.forEach((f) => f(...a));
  if (!opts.deferLoad) fire("load");
  return { scene, map, layers, sources, fire, marker };
}

describe("couches natives", () => {
  it("les couches de données passent sous les étiquettes du fond de carte", () => {
    const { scene, layers } = fakeScene("3d");
    scene.addLayers([{ id: "a", type: "fill", source: "s" }, { id: "b", type: "line", source: "s" }]);
    expect(layers).toEqual(["bg", "hillshade", "veil", "a", "b", "lbl-places"]);
  });
  it("couche de référence absente : on insère quand même sous les étiquettes, jamais par-dessus", () => {
    const { scene, layers } = fakeScene("3d");
    scene.addLayers([{ id: "a", type: "fill", source: "s" }], "absente");
    expect(layers.indexOf("a")).toBeLessThan(layers.indexOf("lbl-places"));
  });
  it("ajout idempotent, retrait des couches absentes ignoré", () => {
    const { scene, layers, map } = fakeScene("3d");
    scene.addLayers([{ id: "a", type: "fill", source: "s" }]);
    scene.addLayers([{ id: "a", type: "fill", source: "s" }]);
    expect(map.addLayer.mock.calls.filter(([s]) => s.id === "a")).toHaveLength(1);
    scene.removeLayers(["a", "zz"]);
    expect(layers).toEqual(["bg", "hillshade", "veil", "lbl-places"]);
  });
  it("setSource crée la source puis remplace ses données", () => {
    const { scene, map, sources } = fakeScene("3d");
    const fc = { type: "FeatureCollection", features: [] } as GeoJSON.FeatureCollection;
    scene.setSource("front", fc);
    scene.setSource("front", fc);
    expect(map.addSource).toHaveBeenCalledOnce();
    expect(sources.get("front")!.setData).toHaveBeenCalledWith(fc);
  });
  it("avant le chargement du style : opérations mises en attente puis rejouées dans l'ordre", () => {
    const { scene, map, layers, fire } = fakeScene("3d", { deferLoad: true });
    scene.setSource("front", { type: "FeatureCollection", features: [] });
    scene.addLayers([{ id: "a", type: "fill", source: "front" }]);
    scene.addImage("u", { width: 1, height: 1, data: new Uint8ClampedArray(4) } as ImageData);
    expect(map.addSource).not.toHaveBeenCalled();
    expect(scene.loaded()).toBe(false);
    fire("load");
    expect(scene.loaded()).toBe(true);
    expect(map.addSource).toHaveBeenCalledOnce();
    expect(layers).toContain("a");
    expect(map.addImage).toHaveBeenCalledWith("u", expect.anything(), { pixelRatio: 2 });
  });
});

describe("caméra et relief", () => {
  it("en 2D : pas de relief, inclinaison forcée à 0", async () => {
    const { scene, map } = fakeScene("2d");
    await scene.ready;
    scene.flyTo({ lon: 37.7, lat: 48.5, zoom: 10, pitch: 60 }, { terrain: 1.6 });
    expect(map.setTerrain).not.toHaveBeenCalled();
    expect(map.flyTo).toHaveBeenCalledWith(expect.objectContaining({ pitch: 0, zoom: 10 }));
  });
  it("en 3D : relief dès le chargement, accentué en bataille puis ramené à la vue d'ensemble", async () => {
    const { scene, map } = fakeScene("3d");
    await scene.ready;
    expect(map.setTerrain).toHaveBeenCalledWith({ source: "terrain", exaggeration: 1.3 });
    scene.flyTo({ pitch: 60 }, { terrain: 1.6 });
    expect(map.setTerrain).toHaveBeenLastCalledWith({ source: "terrain", exaggeration: 1.6 });
    scene.flyTo({ pitch: 30 }, { terrain: 1.3 });
    expect(map.setTerrain).toHaveBeenLastCalledWith({ source: "terrain", exaggeration: 1.3 });
    expect(map.flyTo).toHaveBeenLastCalledWith(expect.objectContaining({ pitch: 30 }));
  });
  it("ombrage du relief ajouté après la première image en 3D (pas en 2D)", async () => {
    const three = fakeScene("3d");
    await three.scene.ready;
    expect(three.map.addLayer).toHaveBeenCalledWith(expect.objectContaining({ id: "hillshade", type: "hillshade" }), "veil");
    const two = fakeScene("2d");
    await two.scene.ready;
    expect(two.map.addLayer).not.toHaveBeenCalled();
  });
  it("relief demandé avant le chargement : appliqué au chargement", () => {
    const { scene, map, fire } = fakeScene("3d", { deferLoad: true });
    scene.flyTo({ pitch: 60 }, { terrain: 1.6 });
    expect(map.setTerrain).not.toHaveBeenCalled();
    fire("load");
    expect(map.setTerrain).toHaveBeenLastCalledWith({ source: "terrain", exaggeration: 1.6 });
  });
});

describe("image satellite indisponible", () => {
  it("signalée après plusieurs échecs sans aucune tuile reçue", () => {
    const { scene, fire } = fakeScene("3d");
    const fn = vi.fn();
    scene.onImageryFailure(fn);
    fire("error", { sourceId: "ofm" });
    fire("error", { sourceId: "s2" });
    fire("error", { sourceId: "s2" });
    expect(fn).not.toHaveBeenCalled();
    fire("error", { sourceId: "s2" });
    fire("error", { sourceId: "s2" });
    expect(fn).toHaveBeenCalledOnce();
  });
  it("pas d'alerte si des tuiles sont arrivées", () => {
    const { scene, fire } = fakeScene("3d");
    const fn = vi.fn();
    scene.onImageryFailure(fn);
    expect(scene.imageryReceived()).toBe(false);
    fire("sourcedata", { sourceId: "s2", tile: {} });
    expect(scene.imageryReceived()).toBe(true);
    for (let i = 0; i < 5; i++) fire("error", { sourceId: "s2" });
    expect(fn).not.toHaveBeenCalled();
  });
});

describe("robustesse de la scène", () => {
  it("une carte impossible à créer donne une scène vide utilisable", async () => {
    const scene = createScene(document.createElement("div"), { mode: "3d", cam: null }, () => { throw new Error("WebGL2 is required"); });
    expect(scene.mode).toBe("none");
    expect(() => {
      scene.setSource("a", { type: "FeatureCollection", features: [] });
      scene.addLayers([]); scene.addMarker(document.createElement("div"), [0, 0]).remove();
      scene.flyTo({ pitch: 60 }, { terrain: 1.6 }); scene.destroy();
    }).not.toThrow();
    expect(scene.project([0, 0])).toBeNull();
    await scene.ready;
    expect(scene.loaded()).toBe(false);
  });
  it("mode none : la carte n'est même pas créée", () => {
    const factory = vi.fn();
    createScene(document.createElement("div"), { mode: "none", cam: null }, factory);
    expect(factory).not.toHaveBeenCalled();
  });
  it("destroy libère la carte", () => {
    const { scene, map } = fakeScene("3d");
    scene.destroy();
    expect(map.remove).toHaveBeenCalledOnce();
  });
  it("repères HTML délégués à la fabrique", () => {
    const { scene, marker } = fakeScene("3d");
    scene.addMarker(document.createElement("div"), [37, 48]);
    expect(marker).toHaveBeenCalledWith(expect.any(HTMLElement), [37, 48], undefined);
  });
});
