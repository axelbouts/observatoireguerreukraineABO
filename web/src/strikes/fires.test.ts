import { describe, expect, it } from "vitest";
import { firmsMapUrl, hotspotsOutsideUa, sectorWeekly, type FiresFile } from "./fires";

const day = (sectors: Record<string, number>) => ({ total: 0, sectors, oblasts: {}, outside_ua: 0, outside_ua_high_frp: 0 });
const f = {
  high_frp_mw: 50,
  days: { "2026-11-20": day({ A: 4 }), "2026-11-25": day({ A: 1, B: 2 }), "2026-12-04": day({ A: 3 }), "2026-12-05": day({ B: 1 }) },
  points: [
    { lat: 54.6, lon: 39.7, frp: 180, date: "2026-12-05", time: "0014", sector: null, oblast: null },
    { lat: 54.61, lon: 39.71, frp: 90, date: "2026-12-04", time: "0014", sector: null, oblast: null },
    { lat: 50.4, lon: 30.5, frp: 300, date: "2026-12-05", time: "0014", sector: null, oblast: "UA-32" },
    { lat: 52.0, lon: 41.0, frp: 20, date: "2026-12-05", time: "0014", sector: null, oblast: null },
  ],
} as unknown as FiresFile;

describe("feux", () => {
  it("compare les semaines par secteur", () => {
    expect(sectorWeekly(f)).toEqual([{ sector: "A", cur: 3, prev: 1 }, { sector: "B", cur: 1, prev: 2 }]);
  });
  it("regroupe les foyers puissants hors Ukraine", () => {
    expect(hotspotsOutsideUa(f)).toEqual([{ lat: 54.6, lon: 39.7, frp: 180, n: 2, date: "2026-12-05" }]);
    expect(firmsMapUrl(54.6, 39.7)).toContain("@39.700,54.600");
  });
});
