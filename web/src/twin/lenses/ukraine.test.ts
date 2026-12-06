import { describe, expect, it } from "vitest";
import { addDays } from "../timeline";
import {
  battleBlock, battleDirections, brigadesFor, directionSeries, modCounts, overviewBlock, topDirections, totalSeries,
  type GsFile, type ModFile, type UaSectorsFile,
} from "./ukraine";

const info = {
  "Костянтинівський": { label: "Kostiantynivka", sector: "Kramatorsk–Kostiantynivka", battle: "kostiantynivka" },
  "Покровський": { label: "Pokrovsk", sector: "Pokrovsk", battle: "pokrovsk" },
  "Північно-Слобожанський": { label: "Slobojanchtchyna Nord", sector: "Nord", battle: null },
  "Курський": { label: "Koursk", sector: "Nord", battle: null },
};
const day = (date: string, total: number, k: number, p: number) =>
  ({ date, total, by_direction: { "Костянтинівський": k, "Покровський": p }, partial: false, url: "https://t.me/GeneralStaffZSU/1" });
const gs: GsFile = {
  source: { name: "État-major", url: "https://t.me/s/GeneralStaffZSU" }, declared_by: "UA", updated: "2026-12-06",
  directions: info,
  days: Array.from({ length: 14 }, (_, i) => day(addDays("2026-11-22", i), 100 + i, i < 7 ? 10 : 20, 5)),
};

describe("combats par direction", () => {
  it("moyenne glissante sur 7 jours, rien après la date de la frise", () => {
    const s = totalSeries(gs.days, "2026-12-01");
    expect(s.at(-1)!.date).toBe("2026-12-01");
    expect(s[0].mean7).toBeNull();
    expect(s.at(-1)!.mean7).toBe(Math.round(((103 + 104 + 105 + 106 + 107 + 108 + 109) / 7) * 10) / 10);
  });
  it("7 derniers jours contre les 7 précédents", () => {
    const rows = topDirections(gs, "2026-12-05");
    expect(rows[0]).toMatchObject({ key: "Костянтинівський", label: "Kostiantynivka", last7: 140, prev7: 70 });
    expect(rows[1]).toMatchObject({ key: "Покровський", last7: 35, prev7: 35 });
  });
  it("clés combinées : libellés joints et comptées pour chaque direction de la bataille", () => {
    const f = { ...gs, days: [{ ...day("2026-12-05", 1, 0, 0), by_direction: { "Північно-Слобожанський + Курський": 4 } }] };
    expect(topDirections(f, "2026-12-05")[0].label).toBe("Slobojanchtchyna Nord + Koursk");
    expect(directionSeries(f.days, ["Курський"], "2026-12-05")).toEqual([{ date: "2026-12-05", n: 4 }]);
  });
  it("directions d'une bataille", () => {
    expect(battleDirections(info, "kostiantynivka")).toEqual(["Костянтинівський"]);
    expect(directionSeries(gs.days, ["Костянтинівський"], "2026-12-05", 3).map((d) => d.n)).toEqual([20, 20, 20]);
  });
});

const ua: UaSectorsFile = {
  updated: "2026-12-06", delay_days: 7, cutoff: "2026-11-29", directions_info: info,
  directions: { "Костянтинівський": [
    { unit: "93 ОМБр", label: "93e brigade mécanisée", first_seen: "2026-11-16", last_seen: "2026-11-23", n_mentions: 2,
      sources: [{ name: "État-major", url: "https://t.me/GeneralStaffZSU/42921", date: "2026-11-16" },
                { name: "État-major", url: "https://t.me/GeneralStaffZSU/42982", date: "2026-11-23" }] },
  ] },
};

describe("brigades ukrainiennes", () => {
  it("délai de 7 jours appliqué aussi à la date de la frise", () => {
    expect(brigadesFor(ua, ["Костянтинівський"], "2026-12-05")).toHaveLength(1);
    const early = brigadesFor(ua, ["Костянтинівський"], "2026-11-25");
    expect(early[0].sources).toHaveLength(1);
    expect(early[0].last_seen).toBe("2026-11-18");
    expect(brigadesFor(ua, ["Костянтинівський"], "2026-11-20")).toEqual([]);
  });
  it("bloc de bataille : titre imposé, aucune position", () => {
    const html = battleBlock("kostiantynivka", gs, ua, null, "2026-12-05");
    expect(html).toContain("Brigades ukrainiennes signalées sur cette direction (sources ukrainiennes publiques, délai ≥ 7 jours)");
    expect(html).toContain("93e brigade mécanisée");
    expect(html).toContain("déclaré par l'état-major ukrainien");
  });
});

const mod: ModFile = {
  updated: "2026-12-06", last_summary: "2026-02-08",
  groups: { "Южная": { label: "Sud", sectors: ["Kramatorsk–Kostiantynivka"], battles: ["kostiantynivka"] },
            "Центр": { label: "Centre", sectors: ["Pokrovsk"], battles: ["pokrovsk"] } },
  days: [
    { date: "2026-02-08", by_group: { "Южная": { formations: 7, numbered: 0 }, "Центр": { formations: 14, numbered: 1 } } },
    { date: "2026-01-20", by_group: { "Южная": { formations: 5, numbered: 2 } } },
  ],
};

describe("revendications du MoD russe", () => {
  it("7 et 30 jours jusqu'à t, par groupement", () => {
    expect(modCounts(mod, "2026-02-10")).toEqual([
      { group: "Южная", label: "Sud", sectors: ["Kramatorsk–Kostiantynivka"], d7: 7, d30: 12, numbered30: 2 },
      { group: "Центр", label: "Centre", sectors: ["Pokrovsk"], d7: 14, d30: 14, numbered30: 1 }]);
  });
  it("signale l'arrêt de la publication détaillée", () => {
    const html = overviewBlock(gs, ua, mod, "2026-12-05");
    expect(html).toContain("revendication non vérifiée");
    expect(html).toContain("Dernier bilan détaillé publié sur Telegram");
  });
});
