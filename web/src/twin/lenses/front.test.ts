import { describe, expect, it } from "vitest";
import { currentRoute } from "../../router";
import { isTwinHash } from "../state";
import { changeFeatures, frontKpis, kpisHtml, legendHtml, LOC_LAYERS, weekChanges } from "./front";

const change = (name: string, reverted = false) => ({
  id: 1, name, name_en: name, place: "village", population: null, lat: 48.5, lon: 37.5, sector: null,
  from: "ukrainienne", to: "occupée", reverted,
}) as never;

describe("localités ayant changé de mains", () => {
  it("un point par localité, sans les allers-retours, coloré selon le nouveau statut", () => {
    const fc = changeFeatures([change("A"), change("B", true)]);
    expect(fc.features.map((f) => f.properties!.name)).toEqual(["A"]);
    expect(fc.features[0].properties!.to).toBe("occupée");
    expect(fc.features[0].geometry).toEqual({ type: "Point", coordinates: [37.5, 48.5] });
  });
  it("nom en alphabet latin (le répertoire OSM donne le nom ukrainien en cyrillique)", () => {
    const c = { ...(change("Костянтинівка") as object), name_en: "Kostiantynivka" } as never;
    expect(changeFeatures([c]).features[0].properties!.name).toBe("Kostiantynivka");
    const noLatin = { ...(change("Іллінівка") as object), name_en: "" } as never;
    expect(changeFeatures([noLatin]).features[0].properties!.name).toBe("Іллінівка");
  });
  it("étiquettes soumises aux collisions (pas de chevauchement)", () => {
    const label = LOC_LAYERS.find((l) => l.type === "symbol")!;
    expect((label.layout as Record<string, unknown>)["text-allow-overlap"]).toBeUndefined();
    expect((label.layout as Record<string, unknown>)["text-optional"]).toBe(true);
  });
  it("changements de la semaine de l'image", () => {
    const loc = { weeks: [{ snapshot: "2026-11-29", changes: [change("A")] }, { snapshot: "2026-11-22", changes: [change("Z")] }] };
    expect(weekChanges(loc as never, "2026-11-29").map((c) => c.name)).toEqual(["A"]);
    expect(weekChanges(null, "2026-11-29")).toEqual([]);
    expect(weekChanges(loc as never, null)).toEqual([]);
  });
});

describe("chiffres clés", () => {
  const weekly = { weeks: [
    { week: "W1", snapshot: "2026-11-08", occupied_km2: 100, delta_km2: { ru_gain: 4, ua_gain: 0 }, sectors: {} },
    { week: "W2", snapshot: "2026-11-15", occupied_km2: 104, delta_km2: { ru_gain: 6, ua_gain: 2 }, sectors: {} },
    { week: "W3", snapshot: "2026-11-22", occupied_km2: 108, delta_km2: { ru_gain: 2, ua_gain: 0 }, sectors: {} },
    { week: "W4", snapshot: "2026-11-29", occupied_km2: 110, delta_km2: { ru_gain: 3, ua_gain: 1 }, sectors: {} },
    { week: "W5", snapshot: "2026-12-06", occupied_km2: 999, delta_km2: { ru_gain: 99, ua_gain: 0 }, sectors: {} },
  ] };
  it("à la date de l'image : surface, semaine, solde moyen sur 4 semaines", () => {
    expect(frontKpis(weekly, "2026-11-29")).toEqual({ occupied: 110, week: { ru: 3, ua: 1 }, net4w: 3 });
    expect(frontKpis(weekly, null)).toEqual({ occupied: null, week: null, net4w: null });
  });
  it("chaque chiffre porte son déclarant", () => {
    const html = kpisHtml(frontKpis(weekly, "2026-11-29"));
    expect(html.match(/DeepStateMap/g)).toHaveLength(3);
  });
  it("légende : date et source de la carte", () => {
    expect(legendHtml("2026-11-29")).toContain("DeepStateMap");
    expect(legendHtml(null)).toContain("Pas de données du front");
  });
});

describe("routage", () => {
  it("l'ancien accueil mène à la scène, la synthèse reste en vue classique", () => {
    expect(isTwinHash("#/accueil")).toBe(true);
    expect(currentRoute("#/synthese").path).toBe("synthese");
    expect(isTwinHash("")).toBe(true);
  });
});
