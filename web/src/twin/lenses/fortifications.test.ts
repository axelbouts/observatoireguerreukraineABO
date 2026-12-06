import { describe, expect, it } from "vitest";
import {
  cellsInView, detailFeatures, DS_TYPES, drawerHtml, FORT_LAYER, fortFeatures, fortLayerSpecs, legendHtml, lineColor,
  recentChange, sourceLine, toggleLayer, WIDTH_STOPS, type FortDetail, type FortificationsFile, type FortificationsHistory,
} from "./fortifications";

const km = (first: number, second: number, rear: number) => ({ first, second, rear, total: first + second + rear });
const FILE: FortificationsFile = {
  updated: "2026-12-06", front_date: "2026-12-04",
  source: { name: "DeepStateMap", url: "https://deepstatemap.live", declared_by: "independent" },
  method: "tiles", source_date: "2026-12-05",
  tiles: { zoom: 10, count: 412, missing: 0, fetched: "2026-12-06", last_modified: "2026-12-05" },
  types: ["trenches", "ditches", "teeth", "caponiers", "other"],
  lines: {
    first: { trenches: [[[37.7, 48.5], [37.71, 48.51]]], ditches: [[[37.72, 48.5], [37.73, 48.51]]] },
    second: {},
    rear: { teeth: [[[38.1, 48.5], [38.11, 48.51]]] },
  },
  stats: {
    km: km(163.4, 1008.6, 2014.6),
    by_type: { trenches: km(150, 900, 1500), ditches: km(13.4, 100, 500), teeth: km(0, 8.6, 14.6), caponiers: km(0, 0, 0), other: km(0, 0, 0) },
    sectors: { Pokrovsk: { ...km(0, 0, 0), by_type: {} }, Zaporijjia: { ...km(61.6, 312.7, 71.3), by_type: { trenches: 400 } } },
  },
};

describe("fortifications", () => {
  it("bascule la couche dans la liste de l'adresse sans doublon", () => {
    expect(toggleLayer([], FORT_LAYER, true)).toEqual(["fort"]);
    expect(toggleLayer(["x", "fort"], FORT_LAYER, true)).toEqual(["x", "fort"]);
    expect(toggleLayer(["fort", "x"], FORT_LAYER, false)).toEqual(["x"]);
  });

  it("seules les lignes filtrées sont dessinées, à tous les zooms : aucune tuile raster de DeepStateMap", () => {
    const specs = fortLayerSpecs();
    expect(specs.every((s) => s.type === "line")).toBe(true);
    for (const s of specs) {
      expect((s as { minzoom?: number }).minzoom).toBeUndefined();
      expect((s as { maxzoom?: number }).maxzoom).toBeUndefined();
    }
    expect(JSON.stringify([specs, fortLayerSpecs(true)])).not.toContain("deepstatemap");
    // épaisseurs prévues jusqu'au zoom 14 (bataille), croissantes
    expect(WIDTH_STOPS.at(-1)![0]).toBeGreaterThanOrEqual(14);
    for (let i = 1; i < WIDTH_STOPS.length; i++) expect(WIDTH_STOPS[i][1]).toBeGreaterThan(WIDTH_STOPS[i - 1][1]);
    // couleurs : par type (mêmes que la légende) ; par bande avec l'option de profondeur
    expect(JSON.stringify(lineColor(false))).toContain("\"type\"");
    for (const t of DS_TYPES) expect(JSON.stringify(lineColor(false))).toContain(t.color);
    expect(JSON.stringify(lineColor(true))).toContain("\"band\"");
    expect(JSON.stringify(fortLayerSpecs(true)[1])).toContain("\"band\"");
  });

  it("une entité par bande et par type, première ligne dessinée en dernier", () => {
    const fc = fortFeatures(FILE);
    expect(fc.features.map((f) => [f.properties!.band, f.properties!.type])).toEqual([["rear", "teeth"], ["first", "trenches"], ["first", "ditches"]]);
    expect(fortFeatures(null).features).toEqual([]);
  });

  it("tracé découpé : vue d'ensemble sous le zoom de détail, cellules de détail au-delà", () => {
    const specs = fortLayerSpecs(false, 9);
    expect(specs.map((x) => x.id)).toEqual(["fort-casing", "fort-line", "fort-d-casing", "fort-d-line"]);
    expect(specs.slice(0, 2).every((x) => (x as { maxzoom?: number; source?: string }).maxzoom === 9 && (x as { source?: string }).source === "fort")).toBe(true);
    expect(specs.slice(2).every((x) => (x as { minzoom?: number }).minzoom === 9 && (x as { source?: string }).source === "fort-d")).toBe(true);
    expect(JSON.stringify(fortLayerSpecs(true, 9)[3])).toContain("\"band\"");
    const fc = detailFeatures([FILE.lines, { first: { teeth: [[[37.8, 48.5], [37.81, 48.51]]] }, second: {}, rear: {} }]);
    expect(fc.features.map((f) => [f.properties!.band, f.properties!.type])).toEqual(
      [["rear", "teeth"], ["first", "trenches"], ["first", "ditches"], ["first", "teeth"]]);
  });

  it("cellules de détail chargées seulement au zoom de détail et près de la vue", () => {
    const d: FortDetail = { min_zoom: 9, cell_zoom: 7, cells: [
      { id: "77-44", bbox: [37.2, 47.6, 38.9, 49.0] }, { id: "75-45", bbox: [32.0, 45.9, 34.5, 47.4] },
      { id: "80-42", bbox: [42.5, 50.9, 44.0, 52.2] },
    ] };
    const kost = { lon: 37.7, lat: 48.53 };
    expect(cellsInView(d, { ...kost, zoom: 8.9 })).toEqual([]);
    expect(cellsInView(null, { ...kost, zoom: 13 })).toEqual([]);
    expect(cellsInView(d, { ...kost, zoom: 13 })).toEqual(["77-44"]);
    expect(cellsInView(d, { ...kost, zoom: 9 })).toEqual(["77-44"]);           // ≈ ± 4° à ce zoom : pas Kherson
    expect(cellsInView(d, { lon: 35.5, lat: 47.5, zoom: 9 })).toEqual(["77-44", "75-45"]);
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

  it("légende : interrupteur seul éteint ; types (ou bandes avec l'option), date du tracé, filtrage", () => {
    expect(legendHtml(false, false, null)).toContain("aria-pressed=\"false\"");
    expect(legendHtml(false, false, null)).not.toContain("Tranchées");
    const on = legendHtml(true, false, FILE);
    for (const t of DS_TYPES) expect(on).toContain(t.label);
    expect(on).toContain("mis à jour le 5 déc");
    expect(on).toContain("data-layer=\"fortd\"");
    expect(on).not.toContain("Première ligne");
    expect(on).toContain("filtré par l'Observatoire");
    expect(legendHtml(true, true, FILE)).toContain("Première ligne");
    expect(legendHtml(true, true, FILE)).not.toContain("Dents de dragon");
    expect(legendHtml(true, false, null)).toContain("Dents de dragon"); // avant chargement du fichier
    expect(sourceLine({ method: "vector-2024", source_date: "2024-03-25" })).toContain("tuiles indisponibles");
  });

  it("évolution depuis le tracé précédent (autre empreinte, même méthode)", () => {
    const h: FortificationsHistory = { points: [
      { date: "2026-12-01", source_sha256: "0".repeat(64), km: km(1, 1, 1), method: "vector-2024" },
      { date: "2026-12-06", source_sha256: "a".repeat(64), km: km(10, 20, 30), method: "tiles" },
      { date: "2026-12-07", source_sha256: "a".repeat(64), km: km(11, 20, 30), method: "tiles" },
      { date: "2026-12-13", source_sha256: "b".repeat(64), km: km(12.5, 20, 29), method: "tiles" },
    ] };
    expect(recentChange(h)).toEqual({ from: "2026-12-07", to: "2026-12-13", delta: { first: 1.5, second: 0, rear: -1, total: 0.5 } });
    expect(recentChange({ points: h.points.slice(1, 3) })).toBeNull();
    // changement de zoom des tuiles (10 → 12) : pas comparable, aucune évolution affichée
    const z = { points: [...h.points, { date: "2026-12-14", source_sha256: "c".repeat(64), km: km(30, 40, 50), method: "tiles", zoom: 12 }] };
    expect(recentChange(z)).toBeNull();
    expect(recentChange(null)).toBeNull();
  });

  it("tiroir : km par type × bande, secteurs non vides, date, déclarant, premier relevé", () => {
    const html = drawerHtml(FILE, { points: [{ date: "2026-12-06", source_sha256: "a".repeat(64), km: FILE.stats.km, method: "tiles" }] });
    expect(html).toContain("Tranchées");
    expect(html).toContain("Dents de dragon");
    expect(html).not.toContain("Caponnières"); // 0 km : ligne omise
    expect(html).toMatch(/1\s500/);
    expect(html).toMatch(/3\s187 km/);
    expect(html).toContain("Zaporijjia");
    expect(html).not.toContain("Pokrovsk");
    expect(html).toContain("indépendant");
    expect(html).toContain("mis à jour le 5 déc");
    expect(html).toContain("Premier relevé");
    expect(html).toContain("zoom 10 (≈ 50 m par pixel)");
    expect(drawerHtml({ ...FILE, tiles: { ...FILE.tiles!, zoom: 12 } }, null)).toContain("zoom 12 (≈ 13 m par pixel)");
    expect(legendHtml(true, false, { ...FILE, tiles: { ...FILE.tiles!, zoom: 12 } })).toContain("précision ≈ 13 m");
  });
});
