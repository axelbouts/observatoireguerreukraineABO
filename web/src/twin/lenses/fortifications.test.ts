import { describe, expect, it } from "vitest";
import {
  DS_TYPES, drawerHtml, FORT_LAYER, fortFeatures, fortLayerSpecs, legendHtml, recentChange, toggleLayer,
  type FortificationsFile, type FortificationsHistory,
} from "./fortifications";

const km = (first: number, second: number, rear: number) => ({ first, second, rear, total: first + second + rear });
const FILE: FortificationsFile = {
  updated: "2026-12-06", front_date: "2026-12-04",
  source: { name: "DeepStateMap", url: "https://deepstatemap.live", declared_by: "independent" },
  lines: {
    first: { type: "MultiLineString", coordinates: [[[37.7, 48.5], [37.71, 48.51]]] },
    second: { type: "MultiLineString", coordinates: [] },
    rear: { type: "MultiLineString", coordinates: [[[38.1, 48.5], [38.11, 48.51]]] },
  },
  stats: { km: km(163.4, 1008.6, 2014.6), sectors: { Pokrovsk: km(0, 0, 0), Zaporijjia: km(61.6, 312.7, 71.3) } },
};

describe("fortifications", () => {
  it("bascule la couche dans la liste de l'adresse sans doublon", () => {
    expect(toggleLayer([], FORT_LAYER, true)).toEqual(["fort"]);
    expect(toggleLayer(["x", "fort"], FORT_LAYER, true)).toEqual(["x", "fort"]);
    expect(toggleLayer(["fort", "x"], FORT_LAYER, false)).toEqual(["x"]);
  });

  it("une entité par bande non vide, première ligne dessinée en dernier", () => {
    const fc = fortFeatures(FILE);
    expect(fc.features.map((f) => f.properties!.band)).toEqual(["rear", "first"]);
    expect(fortFeatures(null).features).toEqual([]);
  });

  it("couches natives : liseré sombre sous le trait coloré par bande", () => {
    const specs = fortLayerSpecs();
    expect(specs.map((s) => s.id)).toEqual(["fort-casing", "fort-line"]);
    expect(JSON.stringify(specs[1])).toContain("\"band\"");
    // MapLibre refuse une couche dont le ["zoom"] n'est pas l'entrée d'un interpolate/step de premier niveau
    for (const s of specs) {
      for (const v of Object.values((s as { paint: Record<string, unknown> }).paint)) {
        if (!JSON.stringify(v).includes("\"zoom\"")) continue;
        const e = v as unknown[];
        expect(["interpolate", "step"]).toContain(e[0]);
        expect(e[0] === "interpolate" ? e[2] : e[1]).toEqual(["zoom"]);
        expect(JSON.stringify(e.slice(3))).not.toContain("\"zoom\"");
      }
    }
  });

  it("légende : interrupteur seul éteint ; bandes, déclarant et types DeepState allumée", () => {
    expect(legendHtml(false, false, false)).toContain("aria-pressed=\"false\"");
    expect(legendHtml(false, false, false)).not.toContain("Première ligne");
    const on = legendHtml(true, false, true);
    expect(on).toContain("Première ligne");
    expect(on).toContain("DeepStateMap");
    expect(on).not.toContain("Dents de dragon");
    const detail = legendHtml(true, true, true);
    for (const t of DS_TYPES) expect(detail).toContain(t.label);
  });

  it("évolution entre les deux derniers relevés", () => {
    const h: FortificationsHistory = { points: [
      { date: "2026-12-06", source_sha256: "a".repeat(64), km: km(10, 20, 30) },
      { date: "2026-12-13", source_sha256: "b".repeat(64), km: km(12.5, 20, 29) },
    ] };
    expect(recentChange(h)).toEqual({ from: "2026-12-06", to: "2026-12-13", delta: { first: 2.5, second: 0, rear: -1, total: 1.5 } });
    expect(recentChange({ points: h.points.slice(0, 1) })).toBeNull();
    expect(recentChange(null)).toBeNull();
  });

  it("tiroir : km par bande, secteurs non vides, déclarant, premier relevé", () => {
    const html = drawerHtml(FILE, { points: [{ date: "2026-12-06", source_sha256: "a".repeat(64), km: FILE.stats.km }] });
    expect(html).toContain("163 km");
    expect(html).toContain("&lt; 5 km");
    expect(html).toMatch(/3\s187 km/);
    expect(html).toContain("Zaporijjia");
    expect(html).not.toContain("Pokrovsk");
    expect(html).toContain("indépendant");
    expect(html).toContain("Premier relevé");
  });
});
