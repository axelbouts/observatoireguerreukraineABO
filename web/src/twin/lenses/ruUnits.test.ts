import { describe, expect, it } from "vitest";
import { unitTip } from "./battle";
import { countBy, drawerBlock, echelonRank, inView, legendSlot, movedKm, movedMost, ruFeatures, ruPoints,
  type RuDay, type RuIndex, type RuMeta, type RuTracks } from "./ruUnits";
import { unitRank, type Unit } from "../units";

const meta = (label: string, echelon: string, kind: string, over: Partial<RuMeta> = {}): RuMeta => ({
  label, echelon, kind, number: 1, parent: null, name_en: label, name_uk: label, token: null, named_on: "2026-12-05", ...over,
});
const index: RuIndex = {
  updated: "2026-12-06", source: { name: "DeepStateMap", url: "https://deepstatemap.live" }, declared_by: "independent",
  note: "Position indicative", days: ["2026-12-05"], snapshot_ids: { "2026-12-05": 7 },
  units: {
    "regiment-103-motorized": meta("103e régiment de fusiliers motorisés", "régiment", "motorisé", { parent: "150 MRD" }),
    "army-8-combined-arms": meta("8e armée interarmes", "armée", "interarmes"),
    "brigade-385-artillery": meta("385e brigade d'artillerie", "brigade", "artillerie"),
    "detachment-storm-z": meta("Storm-Z", "détachement", "Storm-Z"),
  },
};
const day: RuDay = { date: "2026-12-05", snapshot_url: "https://deepstatemap.live/api/history/7/geojson", declared_by: "independent",
  positions: [["regiment-103-motorized", 37.75, 48.38], ["army-8-combined-arms", 40.09, 47.42], ["brigade-385-artillery", 37.16, 48.21],
    ["detachment-storm-z", 37.8, 48.05], ["detachment-storm-z", 37.0, 47.7], ["inconnue", 30, 50]] };
const tracks: RuTracks = { threshold_km: 2, tracks: {
  "regiment-103-motorized": { first_seen: "2025-01-05", last_seen: "2026-12-05", days_seen: 90, track_km: 40,
    points: [["2025-01-05", 37.5, 48.4], ["2026-10-01", 37.6, 48.4], ["2026-11-20", 37.7, 48.4], ["2026-12-05", 37.75, 48.38]] },
  "brigade-385-artillery": { first_seen: "2025-01-05", last_seen: "2026-12-05", days_seen: 90, track_km: 3,
    points: [["2025-01-05", 37.16, 48.21]] },
  "detachment-storm-z": { first_seen: "2025-01-05", last_seen: "2026-12-05", days_seen: 90, track_km: 0, multi: true,
    points: [["2025-01-05", 37.0, 48.0], ["2026-12-01", 38.0, 48.0]] },
} };

describe("ruPoints / ruFeatures", () => {
  it("relie les positions au catalogue et ignore les identifiants inconnus", () => {
    const pts = ruPoints(day, index);
    expect(pts.map((p) => p.id)).not.toContain("inconnue");
    expect(pts).toHaveLength(5);
    const fc = ruFeatures(pts);
    expect(fc.features[1].properties).toMatchObject({ rank: echelonRank("armée"), label: "8e armée interarmes" });
    expect(String(fc.features[0].properties?.icon)).toMatch(/^RU-motorisé-régiment-probable$/);
  });
  it("grands échelons placés d'abord", () => {
    expect(echelonRank("armée")).toBeLessThan(echelonRank("brigade"));
    expect(echelonRank("brigade")).toBeLessThan(echelonRank("détachement"));
  });
});

describe("inView / countBy", () => {
  it("ne garde que les points projetés dans l'écran", () => {
    const project = ([lon]: [number, number]) => ({ x: (lon - 37) * 1000, y: 10 });
    expect(inView(ruPoints(day, index), project, 900, 600).map((p) => p.id))
      .toEqual(["regiment-103-motorized", "brigade-385-artillery", "detachment-storm-z", "detachment-storm-z"]);
  });
  it("compte par échelon (ordre hiérarchique) et par type", () => {
    const c = countBy(ruPoints(day, index));
    expect(c.echelons).toEqual([["armée", 1], ["brigade", 1], ["régiment", 1], ["détachement", 2]]);
    expect(c.kinds[0]).toEqual(["Storm-Z", 2]);
  });
});

describe("déplacements sur 30 jours", () => {
  it("additionne les sauts récents, y compris depuis la dernière position antérieure", () => {
    // 2026-11-20 (7,4 km depuis le 01/10) puis 2026-12-05 (~4 km) ; le saut du 01/10 est hors fenêtre
    const km = movedKm(tracks.tracks["regiment-103-motorized"], "2026-12-05");
    expect(km).toBeGreaterThan(11);
    expect(km).toBeLessThan(12.5);
    expect(movedKm(tracks.tracks["regiment-103-motorized"], "2026-11-25")).toBeCloseTo(7.4, 0);
    expect(movedKm(tracks.tracks["regiment-103-motorized"], "2026-09-01")).toBe(0);
  });
  it("classe les unités, sans les marqueurs génériques", () => {
    const ids = ["regiment-103-motorized", "brigade-385-artillery", "detachment-storm-z"];
    expect(movedMost(tracks, ids, "2026-12-05").map((m) => m.id)).toEqual(["regiment-103-motorized"]);
    expect(movedMost(null, ids, "2026-12-05")).toEqual([]);
  });
});

describe("légende et tiroir", () => {
  it("indique le déclarant et le caractère indicatif", () => {
    const l = legendSlot(day, 5, false);
    expect(l).toContain("position indicative publiée par DeepStateMap");
    expect(l).toContain("source indépendante");
    expect(l).toContain("5 marqueurs");
    expect(legendSlot(null, 0, true)).toContain("forces en présence");
  });
  it("tiroir : décompte par échelon, déplacements, pas d'unités ukrainiennes", () => {
    const html = drawerBlock(day, index, ruPoints(day, index), tracks, "2026-12-05");
    expect(html).toContain("régiments");
    expect(html).toContain("103e régiment de fusiliers motorisés</b> — 11");
    expect(html).toContain("ne publie pas les positions des unités ukrainiennes");
    expect(drawerBlock(null, index, [], tracks, "2026-12-05")).toContain("Pas de marqueurs");
  });
});

describe("unités DeepStateMap en mode bataille", () => {
  const u: Unit = { side: "RU", unit: "385e brigade d'artillerie", kind: "artillerie", echelon: "brigade", anchor: [37.7, 48.5],
    anchor_label: "marqueur DeepStateMap (position indicative)", start: "2026-10-04", end: null, confidence: "probable",
    declared_by: "independent", origin: "deepstate", ru_id: "brigade-385-artillery", parent: "1st TA",
    source: { name: "DeepStateMap, carte du 05/12/2026", url: "https://deepstatemap.live/api/history/7/geojson" } };
  it("infobulle : nom, rattachement, depuis, source", () => {
    const tip = unitTip(u);
    expect(tip).toContain("385e brigade d&#39;artillerie");
    expect(tip).toContain("Rattachement : 1st TA");
    expect(tip).toContain("depuis le 4 octobre 2026");
    expect(tip).toContain("DeepStateMap, carte du 05/12/2026");
    expect(tip).toContain("source indépendante");
  });
  it("saisies avant les marqueurs, grands échelons d'abord", () => {
    expect(unitRank({ side: "RU", origin: "saisie", echelon: "bataillon" })).toBeLessThan(unitRank(u));
    expect(unitRank({ ...u, echelon: "division" })).toBeLessThan(unitRank(u));
  });
});
