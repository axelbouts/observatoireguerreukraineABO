import { describe, expect, it } from "vitest";
import { BEFORE_LABELS, buildStyle, ESRI_URL, imageryCredit, imageryLabel, placesFilter, S2_URL } from "./basemap";

describe("buildStyle", () => {
  it("satellite Sentinel-2 puis Esri, frontières, étiquettes en dernier", () => {
    const s = buildStyle("3d");
    const ids = s.layers.map((l) => l.id);
    expect(ids.slice(0, 3)).toEqual(["bg", "sat-s2", "sat-esri"]);
    expect(ids.indexOf(BEFORE_LABELS)).toBeGreaterThan(ids.indexOf("bnd-ukraine"));
    expect(ids.at(-1)).toMatch(/^lbl-/);
    expect(s.sources.s2).toMatchObject({ type: "raster", tiles: [S2_URL] });
    expect(s.sources.esri).toMatchObject({ type: "raster", tiles: [ESRI_URL] });
  });
  it("EOX : ligne puis colonne ({z}/{y}/{x})", () => expect(S2_URL).toContain("/{z}/{y}/{x}.jpg"));
  it("fondu croisé entre 11,5 et 12,5", () => {
    const s = buildStyle("3d");
    const s2 = s.layers.find((l) => l.id === "sat-s2")!;
    const esri = s.layers.find((l) => l.id === "sat-esri")!;
    expect((s2 as { paint: Record<string, unknown> }).paint["raster-opacity"]).toEqual(["interpolate", ["linear"], ["zoom"], 11.5, 1, 12.5, 0]);
    expect((esri as { paint: Record<string, unknown> }).paint["raster-opacity"]).toEqual(["interpolate", ["linear"], ["zoom"], 11.5, 0, 12.5, 1]);
    expect(esri.minzoom).toBe(11.5); // pas de tuile Esri demandée en vue d'ensemble
  });
  it("3D : source de relief (activée par la scène au chargement), ciel, globe vers mercator", () => {
    const s = buildStyle("3d");
    expect(s.terrain).toBeUndefined();
    expect(s.sources.terrain).toMatchObject({ type: "raster-dem", encoding: "terrarium" });
    expect(s.sky).toBeDefined();
    expect(JSON.stringify(s.projection)).toContain("vertical-perspective");
  });
  it("2D : ni relief, ni ciel, mercator", () => {
    const s = buildStyle("2d");
    expect(s.terrain).toBeUndefined();
    expect(s.sources.terrain).toBeUndefined();
    expect(s.sky).toBeUndefined();
    expect(s.projection).toEqual({ type: "mercator" });
  });
  it("villes ukrainiennes en avant, villes voisines atténuées et clairsemées", () => {
    const layers = buildStyle("3d").layers;
    expect(JSON.stringify(layers.find((l) => l.id === BEFORE_LABELS))).toContain('["within"');
    expect(JSON.stringify(layers.find((l) => l.id === "lbl-places-abroad"))).toContain('["!",["within"');
  });
  it("placesFilter masque les noms déjà étiquetés", () => {
    expect(JSON.stringify(placesFilter(["Toretsk"]))).toContain('["literal",["Toretsk"]]');
    expect(JSON.stringify(placesFilter())).not.toContain("literal");
  });
  it("noms en français, sans double alphabet", () => {
    const txt = JSON.stringify(buildStyle("3d").layers.find((l) => l.id === BEFORE_LABELS));
    expect(txt).toContain("name:fr");
    expect(txt).toContain("name:latin");
    expect(txt).not.toMatch(/name:(uk|ru|nonlatin)/);
  });
  it("chaque source porte son attribution", () => {
    const s = buildStyle("3d");
    for (const id of ["s2", "esri", "ofm", "terrain"]) expect((s.sources[id] as { attribution?: string }).attribution).toBeTruthy();
    expect((s.sources.s2 as { attribution: string }).attribution).toContain("CC BY-NC-SA");
    expect((s.sources.esri as { attribution: string }).attribution).toContain("Esri");
  });
});

describe("imageryLabel", () => {
  it("nomme la source visible selon le zoom", () => {
    expect(imageryLabel(6)).toBe("Sentinel-2 cloudless 2024");
    expect(imageryLabel(12)).toContain("Esri");
    expect(imageryLabel(12)).toContain("Sentinel-2");
    expect(imageryLabel(14)).toBe("Esri World Imagery (prises 2019-2023)");
  });
  it("crédit court de la source visible", () => {
    expect(imageryCredit(6)).toContain("CC BY-NC-SA");
    expect(imageryCredit(12)).toMatch(/Esri.*EOX/);
    expect(imageryCredit(14)).not.toContain("EOX");
  });
});
