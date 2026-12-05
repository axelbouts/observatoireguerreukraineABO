import { describe, expect, it } from "vitest";
import { sceneMode } from "./scene";

describe("sceneMode", () => {
  it("sans WebGL2 → 2d", () => expect(sceneMode(false)).toBe("2d"));
  it("forcé en 2d", () => expect(sceneMode(true, "2d")).toBe("2d"));
  it("par défaut 3d", () => expect(sceneMode(true)).toBe("3d"));
  it("valeur forcée inconnue ignorée", () => expect(sceneMode(true, "xyz")).toBe("3d"));
});

import { vi } from "vitest";
import { createScene, type MapLike, type SceneMode } from "./scene";

function fakeScene(mode: SceneMode) {
  const handlers: Record<string, ((...a: unknown[]) => void)[]> = {};
  const map = {
    on: vi.fn((ev: string, fn: () => void) => { (handlers[ev] ??= []).push(fn); }),
    once: vi.fn((ev: string, fn: () => void) => { (handlers[ev] ??= []).push(fn); }),
    addSource: vi.fn(), getSource: vi.fn(), setTerrain: vi.fn(), setProjection: vi.fn(), flyTo: vi.fn(),
    getCenter: () => ({ lng: 37, lat: 48 }), getZoom: () => 6, getPitch: () => 0, getBearing: () => 0,
    addControl: vi.fn(), isStyleLoaded: () => true,
  } satisfies MapLike;
  const overlay = { setProps: vi.fn() };
  const scene = createScene(document.createElement("div"), { mode, cam: null }, () => ({ map, overlay }));
  handlers.load?.forEach((f) => f());
  return { scene, map, overlay };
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
