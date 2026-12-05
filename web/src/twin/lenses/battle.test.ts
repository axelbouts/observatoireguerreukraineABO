import { describe, expect, it } from "vitest";
import type { Battle, Locality } from "../../battles/battles";
import { battleFrame, chronology, claimsVsMap, localityStatusAt } from "./battle";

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
