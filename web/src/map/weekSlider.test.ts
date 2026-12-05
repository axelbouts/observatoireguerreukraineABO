import { expect, it } from "vitest";
import { nearestWeek, weekIndex } from "./weekSlider";

const weekly = {
  weeks: [
    { week: "2026-W49", snapshot: "2026-12-05" },
    { week: "2026-W47", snapshot: "2026-11-18" },
    { week: "2026-W48", snapshot: "2026-11-27" },
  ],
} as never;

it("weekIndex trie par semaine", () => {
  expect(weekIndex(weekly).map((w) => w.week)).toEqual(["2026-W47", "2026-W48", "2026-W49"]);
});

it("nearestWeek : exacte, sinon la précédente disponible, sinon la première", () => {
  const w = [{ week: "2026-W45" }, { week: "2026-W47" }, { week: "2026-W49" }] as never;
  expect(nearestWeek(w, "2026-W47")).toBe(1);
  expect(nearestWeek(w, "2026-W48")).toBe(1);
  expect(nearestWeek(w, "2027-W01")).toBe(2);
  expect(nearestWeek(w, "2025-W01")).toBe(0);
});
