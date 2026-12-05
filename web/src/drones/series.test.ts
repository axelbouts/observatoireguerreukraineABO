import { describe, expect, it } from "vitest";
import { byMonth, dailyTotals, lastDays, record } from "./series";

const rows = [
  { date: "2026-11-29", v: 10 }, { date: "2026-11-30", v: 5 }, { date: "2026-11-30", v: 7 },
  { date: "2026-12-01", v: 3 }, { date: "2026-12-05", v: 1 },
];
const d = (r: { date: string }) => r.date;
const v = (r: { v: number }) => r.v;

describe("drones series", () => {
  it("byMonth somme par mois", () => {
    expect(byMonth(rows, d, v)).toEqual([{ month: "2026-11", value: 22 }, { month: "2026-12", value: 4 }]);
  });
  it("dailyTotals regroupe nuit + jour, record = jour max", () => {
    const days = dailyTotals(rows, d, v);
    expect(days[1]).toEqual({ date: "2026-11-30", value: 12 });
    expect(record(days)).toEqual({ date: "2026-11-30", value: 12 });
    expect(record([])).toBeNull();
  });
  it("lastDays compte les jours calendaires jusqu'à la dernière date", () => {
    const days = dailyTotals(rows, d, v);
    expect(lastDays(days, 5)).toBe(4); // 01/12 → 05/12
    expect(lastDays(days, 7)).toBe(26); // 29/11 → 05/12
    expect(lastDays([], 7)).toBe(0);
  });
});
