import { describe, expect, it } from "vitest";
import { sceneMode } from "./scene";

describe("sceneMode", () => {
  it("sans WebGL2 → pas de carte (MapLibre 6 exige WebGL2)", () => expect(sceneMode(false)).toBe("none"));
  it("forcé en 2d", () => expect(sceneMode(true, "2d")).toBe("2d"));
  it("par défaut 3d", () => expect(sceneMode(true)).toBe("3d"));
  it("valeur forcée inconnue ignorée", () => expect(sceneMode(true, "xyz")).toBe("3d"));
});

import { vi } from "vitest";
import { createScene, type MapLike, type SceneMode } from "./scene";

function fakeScene(mode: SceneMode, opts: { deferLoad?: boolean } = {}) {
  const handlers: Record<string, ((...a: unknown[]) => void)[]> = {};
  const map = {
    on: vi.fn((ev: string, fn: () => void) => { (handlers[ev] ??= []).push(fn); }),
    once: vi.fn((ev: string, fn: () => void) => { (handlers[ev] ??= []).push(fn); }),
    addSource: vi.fn(), getSource: vi.fn(), setTerrain: vi.fn(), setProjection: vi.fn(), flyTo: vi.fn(),
    getCenter: () => ({ lng: 37, lat: 48 }), getZoom: () => 6, getPitch: () => 0, getBearing: () => 0,
    addControl: vi.fn(), isStyleLoaded: () => true, remove: vi.fn(),
  } satisfies MapLike;
  const overlay = { setProps: vi.fn(), finalize: vi.fn() };
  const scene = createScene(document.createElement("div"), { mode, cam: null }, () => ({ map, overlay }));
  const load = () => handlers.load?.forEach((f) => f());
  if (!opts.deferLoad) load();
  return { scene, map, overlay, load };
}

describe("repli 2D", () => {
  it("en 2D : ni relief ni globe, inclinaison forcée à 0", async () => {
    const { scene, map } = fakeScene("2d");
    await scene.ready;
    scene.flyTo({ lon: 37.7, lat: 48.5, zoom: 10, pitch: 60 }, { terrain: 1.6 });
    expect(map.setTerrain).not.toHaveBeenCalled();
    expect(map.setProjection).not.toHaveBeenCalled();
    expect(map.flyTo).toHaveBeenCalledWith(expect.objectContaining({ pitch: 0, zoom: 10 }));
  });
  it("en 3D : globe, relief activé puis retiré", async () => {
    const { scene, map } = fakeScene("3d");
    await scene.ready;
    expect(map.setProjection).toHaveBeenCalledWith({ type: "globe" });
    scene.flyTo({ pitch: 60 }, { terrain: 1.6 });
    expect(map.setTerrain).toHaveBeenLastCalledWith({ source: "terrain", exaggeration: 1.6 });
    scene.flyTo({ pitch: 0 }, { terrain: 1 });
    expect(map.setTerrain).toHaveBeenLastCalledWith(null);
    expect(map.flyTo).toHaveBeenLastCalledWith(expect.objectContaining({ pitch: 0 }));
  });
  it("les couches de chaque propriétaire sont fusionnées", () => {
    const { scene, overlay } = fakeScene("3d");
    scene.setLayers("lens", [{ id: "a" } as never]);
    scene.setLayers("battle", [{ id: "b" } as never]);
    scene.setLayers("lens", []);
    expect(overlay.setProps).toHaveBeenLastCalledWith({ layers: [{ id: "b" }] });
  });
});

describe("robustesse de la scène", () => {
  it("une carte impossible à créer donne une scène vide utilisable", async () => {
    const scene = createScene(document.createElement("div"), { mode: "3d", cam: null }, () => { throw new Error("WebGL2 is required"); });
    expect(scene.mode).toBe("none");
    expect(() => { scene.setLayers("lens", []); scene.flyTo({ pitch: 60 }, { terrain: 1.6 }); scene.destroy(); }).not.toThrow();
    await scene.ready;
    expect(scene.loaded()).toBe(false);
  });
  it("mode none : la carte n'est même pas créée", () => {
    const factory = vi.fn();
    createScene(document.createElement("div"), { mode: "none", cam: null }, factory);
    expect(factory).not.toHaveBeenCalled();
  });
  it("relief demandé avant le chargement : appliqué au chargement", () => {
    const { scene, map, load } = fakeScene("3d", { deferLoad: true });
    scene.flyTo({ pitch: 60 }, { terrain: 1.6 });
    expect(map.setTerrain).not.toHaveBeenCalled();
    expect(scene.loaded()).toBe(false);
    load();
    expect(scene.loaded()).toBe(true);
    expect(map.setTerrain).toHaveBeenLastCalledWith({ source: "terrain", exaggeration: 1.6 });
  });
  it("destroy libère la carte et l'overlay", () => {
    const { scene, map, overlay } = fakeScene("3d");
    scene.destroy();
    expect(overlay.finalize).toHaveBeenCalledOnce();
    expect(map.remove).toHaveBeenCalledOnce();
  });
});
