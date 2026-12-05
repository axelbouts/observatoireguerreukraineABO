import { describe, expect, it } from "vitest";
import type { BattlesFile } from "../battles/battles";
import type { StrikeDay } from "../strikes/aggregate";
import { pctChange, recentLocalityChanges, strikesWeekOverWeek } from "./summary";

const day = (date: string, drones: number, missiles = 0) => ({ date, launched: { drones, missiles } }) as StrikeDay;

describe("synthèse", () => {
  it("compare deux semaines glissantes", () => {
    const r = strikesWeekOverWeek([day("2026-11-22", 50), day("2026-11-29", 100, 2), day("2026-12-05", 120, 25)], "2026-12-05");
    expect(r).toEqual({ cur: { drones: 220, missiles: 27 }, prev: { drones: 50, missiles: 0 } });
    expect(pctChange(220, 50)).toBe(340);
    expect(pctChange(5, 0)).toBeNull();
  });
  it("liste les changements récents de contrôle", () => {
    const f = { updated: "", snapshot: "", battles: [{ name: "K", localities: [{ name: "A", history: [
      { since: "2025-01-01", status: "ukrainienne" }, { since: "2026-11-29", status: "contestée" }] },
      { name: "B", history: [{ since: "2025-01-01", status: "occupée" }] }] }] } as unknown as BattlesFile;
    expect(recentLocalityChanges(f, "2026-11-05")).toEqual([{ battle: "K", name: "A", date: "2026-11-29", from: "ukrainienne", to: "contestée" }]);
  });
});
