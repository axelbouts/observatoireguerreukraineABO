import { describe, expect, it } from "vitest";
import { currentRoute } from "../../router";
import { isTwinHash } from "../state";
import { frontLayers, toPolygons, weekChanges } from "./front";

const sq = [[[37, 48], [38, 48], [38, 49], [37, 49], [37, 48]]];
const frame = { date: "2026-11-29", layers: { occupied: [sq], contested: [sq], gained: [], lost: [sq] } };
const change = (name: string, reverted = false) => ({
  id: 1, name, name_en: name, place: "village", population: null, lat: 48.5, lon: 37.5, sector: null,
  from: "ukrainienne", to: "occupée", reverted,
}) as never;

const ids = ["front-occupied", "front-contested", "front-gained", "front-lost", "front-localities"];

describe("frontLayers", () => {
  it("sans image : couches vides, sans exception", () => {
    const ls = frontLayers(null, [], "3d");
    expect(ls.map((l) => l.id)).toEqual(ids);
    ls.forEach((l) => expect((l.props as { data: unknown[] }).data).toEqual([]));
  });
  it("avec image : cinq couches, localités sans allers-retours", () => {
    const ls = frontLayers(frame, [change("A"), change("B", true)], "3d");
    expect(ls.map((l) => l.id)).toEqual(ids);
    expect((ls[0].props as { data: unknown[] }).data).toHaveLength(1);
    expect((ls[4].props as { data: { name: string }[] }).data.map((d) => d.name)).toEqual(["A"]);
    expect((ls[0].props as unknown as { extruded: boolean }).extruded).toBe(true);
  });
  it("en 2D : aucune extrusion", () => {
    frontLayers(frame, [], "2d").forEach((l) => expect((l.props as { extruded?: boolean }).extruded ?? false).toBe(false));
  });
});

describe("toPolygons / weekChanges", () => {
  it("MultiPolygon → un objet par polygone", () => expect(toPolygons([sq, sq])).toHaveLength(2));
  it("changements de la semaine de l'image", () => {
    const loc = { weeks: [{ snapshot: "2026-11-29", changes: [change("A")] }, { snapshot: "2026-11-22", changes: [change("Z")] }] };
    expect(weekChanges(loc as never, "2026-11-29").map((c) => c.name)).toEqual(["A"]);
    expect(weekChanges(null, "2026-11-29")).toEqual([]);
    expect(weekChanges(loc as never, null)).toEqual([]);
  });
});

describe("routage", () => {
  it("l'ancien accueil mène à la scène, la synthèse reste en vue classique", () => {
    expect(isTwinHash("#/accueil")).toBe(true);
    expect(currentRoute("#/synthese").path).toBe("synthese");
    expect(isTwinHash("")).toBe(true);
  });
});
