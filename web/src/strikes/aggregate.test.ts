import { expect, it } from "vitest";
import { aggregate, isoWeek, topModels, type StrikeDay } from "./aggregate";

const d = (date: string, period: "night" | "day", lm: number, ld: number, dm: number | null, dd: number | null,
  by_model: Record<string, number> = {}): StrikeDay =>
  ({ date, period, launched: { missiles: lm, drones: ld }, destroyed: { missiles: dm, drones: dd }, by_model } as StrikeDay);

const days = [
  d("2026-11-30", "night", 0, 100, null, 80),       // lundi W49
  d("2026-12-02", "night", 10, 50, 8, 40, { "Х-101": 10 }),
  d("2026-12-02", "day", 0, 35, null, null),        // interceptions non publiées
  d("2026-12-29", "night", 4, 0, 4, null, { "Кинджал": 4 }), // W53 de 2026 ? non : W01 2027
];

it("isoWeek", () => {
  expect(isoWeek("2026-11-30")).toBe("2026-W49");
  expect(isoWeek("2026-12-29")).toBe("2026-W53");
  expect(isoWeek("2027-01-04")).toBe("2027-W01");
});

it("agrège par semaine ISO en sommant nuit et jour", () => {
  const w = aggregate(days, "week");
  expect(w.map((x) => x.period)).toEqual(["2026-W49", "2026-W53"]);
  expect(w[0]).toMatchObject({ launched_missiles: 10, launched_drones: 185, destroyed_missiles: 8, destroyed_drones: 120 });
});

it("taux d'interception calculé sur les seuls bilans qui publient les interceptions", () => {
  const w = aggregate(days, "week")[0];
  expect(w.intercept_rate_drones).toBeCloseTo(120 / 150);
  expect(w.intercept_rate_missiles).toBeCloseTo(8 / 10);
  const only = aggregate([d("2026-12-02", "day", 0, 35, null, null)], "day")[0];
  expect(only.intercept_rate_drones).toBeNull();
  expect(only.intercept_rate_missiles).toBeNull();
});

it("agrège par mois et par jour", () => {
  expect(aggregate(days, "month").map((x) => x.period)).toEqual(["2026-11", "2026-12"]);
  expect(aggregate(days, "day").find((x) => x.period === "2026-12-02")!.launched_drones).toBe(85);
});

it("topModels trié", () => {
  expect(topModels(days, 5)).toEqual([{ model: "Х-101", launched: 10 }, { model: "Кинджал", launched: 4 }]);
});

it("les leurres perdus par guerre électronique comptent comme neutralisés", () => {
  const x = { ...d("2025-03-06", "night", 0, 112, null, 68), lost_ew: 43 } as StrikeDay;
  const b = aggregate([x], "day")[0];
  expect(b.destroyed_drones).toBe(111);
  expect(b.intercept_rate_drones).toBeCloseTo(111 / 112);
});
