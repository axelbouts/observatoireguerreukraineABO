import { describe, expect, it, vi } from "vitest";
import { areaKm2, createFader, frontFeatures, frontLayerSpecs, hatchPattern, OVERVIEW_STYLE } from "./layers";
import type { Scene } from "./scene";

const sq = [[[37, 48], [37.1, 48], [37.1, 48.1], [37, 48.1], [37, 48]]];

describe("frontFeatures", () => {
  it("sans image : collection vide", () => expect(frontFeatures(null).features).toEqual([]));
  it("une entité par couche non vide, la ligne de front en MultiLineString", () => {
    const fc = frontFeatures({ occupied: [sq], contested: [], gained: [sq], frontline: [[[37, 48], [37.1, 48.1]]] });
    expect(fc.features.map((f) => f.properties!.k)).toEqual(["occupied", "gained", "front"]);
    expect(fc.features[2].geometry.type).toBe("MultiLineString");
  });
});

describe("frontLayerSpecs", () => {
  const { specs, opacity } = frontLayerSpecs("front-a", "front-a", OVERVIEW_STYLE);
  it("ordre : voile, contesté, changements, puis la ligne de front au-dessus de tout", () => {
    const ids = specs.map((s) => s.id);
    expect(ids[0]).toBe("front-a-occupied");
    expect(ids.slice(-3)).toEqual(["front-a-front-glow", "front-a-front-line", "front-a-front-core"]);
  });
  it("la lueur ne porte que sur la ligne de contact (pas sur le contour du territoire)", () => {
    for (const s of specs.filter((x) => /-front-(glow|line|core)$/.test(x.id))) {
      expect(JSON.stringify((s as { filter: unknown }).filter)).toContain('"front"');
    }
    expect(specs.find((s) => s.id === "front-a-occupied")!.type).toBe("fill");
    expect(specs.some((s) => s.id === "front-a-occupied-edge")).toBe(false);
  });
  it("voile occupé très transparent, zone contestée hachurée", () => {
    expect(opacity.find(([id]) => id === "front-a-occupied")![2]).toBeLessThanOrEqual(0.2);
    expect(JSON.stringify(specs.find((s) => s.id === "front-a-contested"))).toContain('"fill-pattern":"hatch"');
  });
  it("opacités de départ à 0, avec transition (fondu)", () => {
    for (const s of specs) {
      const p = (s as { paint: Record<string, unknown> }).paint;
      const key = s.type === "fill" ? "fill-opacity" : "line-opacity";
      expect(p[key]).toBe(0);
      expect(p[`${key}-transition`]).toBeDefined();
    }
  });
});

describe("createFader", () => {
  const scene = () => ({ setSource: vi.fn(), addLayers: vi.fn(), setPaint: vi.fn(), removeLayers: vi.fn(), addImage: vi.fn() });
  it("alterne A et B : la nouvelle image apparaît, l'ancienne s'efface", () => {
    const s = scene();
    const f = createFader(s as unknown as Scene, "battle", OVERVIEW_STYLE);
    f.show(frontFeatures(null));
    expect(s.setSource).toHaveBeenLastCalledWith("battle-a", expect.anything());
    f.show(frontFeatures(null));
    expect(s.setSource).toHaveBeenLastCalledWith("battle-b", expect.anything());
    expect(s.setPaint).toHaveBeenCalledWith("battle-a-front-line", "line-opacity", 0);
    expect(s.setPaint).toHaveBeenCalledWith("battle-b-front-line", "line-opacity", 1);
    expect(s.addImage).toHaveBeenCalledWith("hatch", expect.anything(), 2);
  });
  it("clear retire les deux jeux", () => {
    const s = scene();
    const f = createFader(s as unknown as Scene, "front", OVERVIEW_STYLE);
    f.clear();
    expect(s.removeLayers.mock.calls[0][0]).toEqual(f.layerIds());
  });
});

describe("hatchPattern / areaKm2", () => {
  it("motif carré semi-transparent", () => {
    const p = hatchPattern(16);
    expect(p.width).toBe(16);
    expect(p.data.length).toBe(16 * 16 * 4);
    expect(Array.from(p.data).some((v, i) => i % 4 === 3 && v === 0)).toBe(true);
  });
  it("surface d'un carré de 0,1° à 48° ≈ 82 km², trous déduits", () => {
    expect(areaKm2([sq])).toBeGreaterThan(80);
    expect(areaKm2([sq])).toBeLessThan(85);
    const hole = [[37.02, 48.02], [37.04, 48.02], [37.04, 48.04], [37.02, 48.04], [37.02, 48.02]];
    expect(areaKm2([[sq[0], hole]])).toBeLessThan(areaKm2([sq]));
    expect(areaKm2(undefined)).toBe(0);
  });
});
