import { describe, expect, it } from "vitest";
import { BEFORE_LABELS, buildStyle, ESRI_URL, HILLSHADE_BEFORE, HILLSHADE_LAYER, imageryCredit, imageryLabel, NEAR_UKRAINE,
  NEIGHBOUR_CAPITALS, placeName, placesFilter, S2_URL } from "./basemap";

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
  it("ombrage du relief : couche ajoutée après la première image (pas dans le style), sous les frontières", () => {
    expect(buildStyle("3d").layers.some((l) => l.type === "hillshade")).toBe(false);
    expect(buildStyle("3d").sources[HILLSHADE_LAYER.source]).toMatchObject({ type: "raster-dem", encoding: "terrarium" });
    expect(HILLSHADE_LAYER.source).not.toBe("terrain"); // source distincte de celle du relief (recommandation MapLibre)
    expect(buildStyle("3d").layers.map((l) => l.id)).toContain(HILLSHADE_BEFORE);
  });
  it("ombrage discret, façon multiplication : ombres sombres, reflets faibles, lumière rasante, plus fort de près", () => {
    const p = HILLSHADE_LAYER.paint as Record<string, unknown>;
    expect(p["hillshade-shadow-color"]).toMatch(/^#0/);
    expect(String(p["hillshade-highlight-color"])).toMatch(/rgba\(.*,\s*0?\.\d+\)/);
    expect(p["hillshade-illumination-altitude"]).toBeLessThanOrEqual(35);
    const ex = p["hillshade-exaggeration"] as unknown[];
    expect(ex[0]).toBe("interpolate");
    const stops = ex.slice(3) as number[];
    expect(stops[stops.length - 1]).toBeGreaterThan(stops[1]); // bataille (zoom ≥ 9) plus marqué que la vue d'ensemble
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
  it("à l'étranger : seulement les capitales voisines, en vue lointaine (ni Moscou, ni Stockholm)", () => {
    const abroad = buildStyle("3d").layers.find((l) => l.id === "lbl-places-abroad")!;
    expect(abroad.maxzoom).toBeLessThanOrEqual(7.5);
    const txt = JSON.stringify(abroad);
    expect(txt).toContain('"within"');
    const caps = NEIGHBOUR_CAPITALS.coordinates.map((poly) => poly[0][0]);
    const near = (lon: number, lat: number) => caps.some(([x, y]) => Math.abs(x + 0.3 - lon) < 0.31 && Math.abs(y + 0.3 - lat) < 0.31);
    expect(near(21.01, 52.23)).toBe(true); // Varsovie
    expect(near(28.86, 47.01)).toBe(true); // Chișinău
    expect(near(37.62, 55.75)).toBe(false); // Moscou
    expect(near(18.07, 59.33)).toBe(false); // Stockholm
  });
  it("noms de pays limités aux voisins de l'Ukraine (pas de pays nordiques ni baltes à l'horizon)", () => {
    const countries = buildStyle("3d").layers.find((l) => l.id === "lbl-countries")!;
    expect(JSON.stringify(countries)).toContain('"within"');
    const [w, s] = NEAR_UKRAINE.coordinates[0][0];
    const [e, n] = NEAR_UKRAINE.coordinates[0][2];
    expect(n).toBeLessThanOrEqual(55.5); // Lettonie (56,9° N), Estonie, Norvège exclues
    expect(s).toBeGreaterThanOrEqual(43);
    expect(w).toBeGreaterThanOrEqual(13);
    expect(e).toBeLessThanOrEqual(45);
  });
  it("transcriptions françaises douteuses écartées (villages, homonymies, translittérations du russe)", () => {
    const txt = JSON.stringify(placeName);
    expect(txt).toContain("Niou-Iork"); // Niu-York (oblast de Donetsk), pas New York : forme ukrainienne
    expect(txt).toContain("Alexandrovskoïe");
    expect(txt).toContain('"village"'); // villages : translittération officielle ukrainienne (name:latin)
    expect(txt).toContain('"("'); // « Andriïvka (oblast de Donetsk) » : homonymie de Wikipédia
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
