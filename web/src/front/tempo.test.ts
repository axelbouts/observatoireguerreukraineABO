import { describe, expect, it } from "vitest";
import { sectorTempo, type WeeklyFile } from "./tempo";

const wk = (week: string, a: [number, number], b: [number, number]) => ({ week, snapshot: week, occupied_km2: 0,
  sectors: { A: { occupied_km2: 0, ru_gain: a[0], ua_gain: a[1] }, B: { occupied_km2: 0, ru_gain: b[0], ua_gain: b[1] } } });

describe("sectorTempo", () => {
  it("moyenne glissante sur 4 semaines, tri par activité", () => {
    const f: WeeklyFile = { weeks: [
      { week: "W0", snapshot: "", occupied_km2: 0, sectors: { A: { occupied_km2: 0, ru_gain: null, ua_gain: null }, B: { occupied_km2: 0, ru_gain: null, ua_gain: null } } },
      ...["W1", "W2", "W3", "W4", "W5", "W6", "W7", "W8"].map((w, i) => wk(w, [i < 4 ? 0 : 8, 0], [1, 1]))] };
    const [a, b] = sectorTempo(f);
    expect(a).toMatchObject({ sector: "A", net_4w: 8, ru_4w: 8, ua_4w: 0, prev_net_4w: 0 });
    expect(b).toMatchObject({ sector: "B", net_4w: 0, ru_4w: 1, ua_4w: 1 });
    expect(a.series).toHaveLength(8);
    expect(a.series[a.series.length - 1]).toBe(8);
  });
});
