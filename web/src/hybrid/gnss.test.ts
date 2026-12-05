import { describe, expect, it } from "vitest";
import { cellsGeoJSON, fmtChange, movingAverage, zoneSummaries, type GnssDailyFile, type GnssLatestFile } from "./gnss";

describe("brouillage GNSS", () => {
  it("moyenne glissante sur 7 jours calendaires, jours manquants ignorés", () => {
    const dates = ["2026-11-01", "2026-11-02", "2026-11-03", "2026-11-09", "2026-11-10"];
    expect(movingAverage(dates, [7, 14, 0, 10, 20])).toEqual([7, 10.5, 7, 5, 15]);
    expect(movingAverage([], [])).toEqual([]);
  });

  it("dernier jour comparé aux 30 jours précédents", () => {
    const dates = ["2026-10-01", "2026-11-04", "2026-11-05", "2026-12-04"];
    const f = { dates, zones: [
      { id: "baltic", name: "Baltique", high: [500, 10, 30, 40], medium: [0, 0, 0, 5], share_high: [0, 0, 0, 0.2] },
      { id: "poland", name: "Pologne", high: [0, 0, 0, 3], medium: [0, 0, 0, 1], share_high: [0, 0, 0, 0.1] },
    ] } as unknown as GnssDailyFile;
    const [b, p] = zoneSummaries(f);
    expect(b).toMatchObject({ high: 40, medium: 5, share_high: 0.2, prev30: 20, change: 1 }); // 04/11 à 03/12 inclus
    expect(zoneSummaries({ ...f, dates: ["2026-10-01", "2026-11-03", "2026-11-05", "2026-12-04"] })[0].prev30).toBe(30);
    expect(p.prev30).toBe(0);
    expect(p.change).toBeNull();
    expect(zoneSummaries({ dates: [], zones: [] } as unknown as GnssDailyFile)).toEqual([]);
  });

  it("formate la variation", () => {
    expect(fmtChange(0.333)).toBe("+33 %");
    expect(fmtChange(-0.08)).toBe("−8 %");
    expect(fmtChange(0.001)).toBe("=");
    expect(fmtChange(null)).toBe("—");
  });

  it("cellules en polygones fermés", () => {
    const ring: [number, number][] = [[0, 0], [1, 0], [1, 1], [0.5, 1.5], [0, 1], [-0.5, 0.5]];
    const g = cellsGeoJSON({ cells: [{ level: "high", bad_share: 0.4, aircraft: 12, ring }] } as GnssLatestFile);
    const coords = g.features[0].geometry.coordinates[0];
    expect(coords).toHaveLength(7);
    expect(coords[6]).toEqual(coords[0]);
    expect(g.features[0].properties).toEqual({ level: "high", bad_share: 0.4, aircraft: 12 });
  });
});
