import { describe, expect, it } from "vitest";
import { recentTotals, solid, type Change, type LocalitiesFile } from "./localities";

describe("localités", () => {
  it("écarte les allers-retours et totalise", () => {
    expect(solid([{ reverted: false }, { reverted: true }] as Change[])).toHaveLength(1);
    const f = { weeks: [{ ru_gained: 3, ua_regained: 1 }, { ru_gained: 2, ua_regained: 0 }, { ru_gained: 9, ua_regained: 9 }] } as LocalitiesFile;
    expect(recentTotals(f, 2)).toEqual({ ru: 5, ua: 1 });
  });
});
