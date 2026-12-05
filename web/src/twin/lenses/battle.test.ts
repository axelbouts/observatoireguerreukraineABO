import { describe, expect, it } from "vitest";
import type { Battle, Locality } from "../../battles/battles";
import { BATTLE_POINT_LAYERS, battleCamera, battleFrame, battleKpi, chronology, claimsVsMap, kpiCartouche, localityFeatures, localityStatusAt, mainLocality } from "./battle";

const kosti: Locality = { name: "Kostiantynivka", lon: 37.71, lat: 48.53, status: "contestée",
  history: [{ since: "2023-10-08", status: "ukrainienne" }, { since: "2026-11-29", status: "contestée" }] };
const ilin = { name: "Ilinivka", lon: 37.62, lat: 48.53, status: "occupée", aliases: ["Іллінівк", "Ильиновк"],
  history: [{ since: "2023-10-08", status: "ukrainienne" }, { since: "2026-10-04", status: "contestée" }, { since: "2026-11-15", status: "occupée" }] } as Locality;
const battle = {
  id: "kostiantynivka", name: "K", since: "2024-10-01", center: [37.68, 48.53], radius_km: 16, summary: "", area_km2: 1,
  share_occupied: 0.4, tempo_4w: 5, series: [], localities: [kosti, ilin],
  osint: [
    { date: "2026-10-01T10:00:00+00:00", title: "ВС РФ освободили Ильиновку", url: "https://t.me/a/1", declared_by: "RU", source: "MoD" },
    { date: "2026-12-01T10:00:00+00:00", title: "Бої біля Костянтинівки", url: "https://t.me/b/2", declared_by: "UA", source: "DS" },
  ],
} as unknown as Battle;

describe("battleFrame", () => {
  const bf = { id: "pokrovsk", bbox: [0, 0, 1, 1] as [number, number, number, number],
               frames: [{ date: "2026-11-22", occupied: [], contested: [] }, { date: "2026-11-29", occupied: [], contested: [] }] };
  it("refuse l'image d'une autre bataille", () => expect(battleFrame(bf, "kostiantynivka", "2026-11-30")).toBeNull());
  it("image de la semaine", () => expect(battleFrame(bf, "pokrovsk", "2026-11-28")!.date).toBe("2026-11-22"));
  it("avant la première image → null", () => expect(battleFrame(bf, "pokrovsk", "2020-01-01")).toBeNull());
  it("fichier absent → null", () => expect(battleFrame(null, "pokrovsk", "2026-11-28")).toBeNull());
});

describe("localityStatusAt", () => {
  it("suit l'historique", () => {
    expect(localityStatusAt(kosti, "2026-11-28")).toBe("ukrainienne");
    expect(localityStatusAt(kosti, "2026-11-29")).toBe("contestée");
    expect(localityStatusAt(kosti, "2020-01-01")).toBeNull();
  });
});

describe("chronology", () => {
  const fires = { points: [
    { lat: 48.55, lon: 37.7, frp: 12, date: "2026-11-30", time: "0100", sector: null, oblast: null },
    { lat: 50.5, lon: 30.5, frp: 50, date: "2026-11-30", time: "0100", sector: null, oblast: null },
  ] } as never;
  it("mêle localités, OSINT et feux de la zone, du plus récent au plus ancien, jusqu'à t", () => {
    const c = chronology(battle, fires, "2026-11-30");
    expect(c.map((e) => [e.date, e.kind])).toEqual([
      ["2026-11-30", "feu"], ["2026-11-29", "localité"], ["2026-11-15", "localité"], ["2026-10-04", "localité"], ["2026-10-01", "osint"]]);
    expect(c[1].text).toContain("Kostiantynivka");
    expect(c.find((e) => e.kind === "osint")!.declared_by).toBe("RU");
  });
});

describe("claimsVsMap", () => {
  it("confronte l'annonce au statut de la carte à la même date", () => {
    expect(claimsVsMap(battle)).toEqual([{ date: "2026-10-01", claim: "ВС РФ освободили Ильиновку", declared_by: "RU",
      locality: "Ilinivka", status_on_map: "ukrainienne", url: "https://t.me/a/1" }]);
  });
});

const sq = (x: number, y: number, d: number) => [[[x, y], [x + d, y], [x + d, y + d], [x, y + d], [x, y]]];

describe("battleKpi", () => {
  const bf = { id: "kostiantynivka", bbox: [0, 0, 1, 1] as [number, number, number, number], frames: [
    { date: "2024-09-01", occupied: [], contested: [], gained: [sq(37, 48, 0.1)], lost: [] },     // avant le début du suivi
    { date: "2026-10-04", occupied: [], contested: [], gained: [sq(37, 48, 0.1)], lost: [] },
    { date: "2026-11-22", occupied: [], contested: [], gained: [sq(37, 48, 0.05)], lost: [sq(38, 48, 0.05)] },
    { date: "2026-12-06", occupied: [], contested: [], gained: [sq(37, 48, 0.1)], lost: [] },     // après t
  ] };
  it("cumule gains et pertes depuis le début du suivi et sur 4 semaines, jusqu'à t", () => {
    const k = battleKpi(bf, "2024-10-01", "2026-11-30");
    expect(k.gained).toBeGreaterThan(100);
    expect(k.gained).toBeLessThan(105);
    expect(k.gained4w).toBeGreaterThan(20);
    expect(k.gained4w).toBeLessThan(21);
    expect(k.lost).toBe(k.lost4w);
    expect(battleKpi(null, "2024-10-01", "2026-11-30")).toEqual({ gained: 0, lost: 0, gained4w: 0, lost4w: 0 });
  });
  it("cartouche : statut de la ville et déclarant", () => {
    const html = kpiCartouche(battle, "2026-11-30", battleKpi(bf, "2024-10-01", "2026-11-30"));
    expect(html).toContain("Kostiantynivka : contestée");
    expect(html).toContain("DeepStateMap");
    expect(html).toContain("4 dernières semaines");
  });
});

describe("localités et caméra", () => {
  it("ville principale : celle qui donne son nom à la bataille", () => {
    expect(mainLocality({ ...battle, name: "Ilinivka (test)" } as Battle)!.name).toBe("Ilinivka");
    expect(mainLocality({ ...battle, name: "Autre" } as Battle)!.name).toBe("Kostiantynivka");
  });
  it("statut à la date, en français, avec sa couleur", () => {
    const fc = localityFeatures(battle, "2026-11-20");
    expect(fc.features.map((f) => [f.properties!.name, f.properties!.status])).toEqual([
      ["Kostiantynivka", "contrôle ukrainien"], ["Ilinivka", "occupée"]]);
  });
  it("unités toujours affichées, les étiquettes s'en écartent (collisions)", () => {
    const units = BATTLE_POINT_LAYERS.find((l) => l.id === "battle-units")!;
    expect((units.layout as Record<string, unknown>)["icon-allow-overlap"]).toBe(true);
    expect((units.layout as Record<string, unknown>)["icon-ignore-placement"]).toBe(false);
  });
  it("caméra inclinée sur la zone, plus haute pour une grande zone", () => {
    const c = battleCamera({ center: [37.68, 48.53], radius_km: 16 });
    expect(c.pitch).toBeGreaterThan(45);
    expect(battleCamera({ center: [37.68, 48.53], radius_km: 32 }).zoom).toBeCloseTo(c.zoom - 1);
  });
});
