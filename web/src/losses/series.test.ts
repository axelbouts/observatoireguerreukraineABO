import { describe, expect, it } from "vitest";
import { delta, monthly, oryxLabel, oryxRows, type OryxFile } from "./series";

const recs = [
  { date: "2026-10-30", personnel_units: 100 },
  { date: "2026-10-31", personnel_units: 110 },
  { date: "2026-11-01", personnel_units: 120 },
  { date: "2026-11-30", personnel_units: 200 },
  { date: "2026-12-05", personnel_units: 230 },
];

describe("monthly", () => {
  it("différences de cumul fin de mois", () => {
    expect(monthly(recs, "personnel_units")).toEqual([
      { month: "2026-10", value: 110 }, { month: "2026-11", value: 90 }, { month: "2026-12", value: 30 },
    ]);
  });
  it("champ absent = 0, jamais négatif", () => {
    expect(monthly([{ date: "2026-01-01", x: 5 }, { date: "2026-02-01" }], "x")).toEqual([
      { month: "2026-01", value: 5 }, { month: "2026-02", value: 0 },
    ]);
  });
});

describe("delta", () => {
  it("hausse sur N jours depuis le dernier relevé antérieur", () => {
    expect(delta(recs, "personnel_units", 5)).toBe(30);
    expect(delta(recs, "personnel_units", 35)).toBe(230 - 110); // relevé du 31/10 inclus
  });
  it("null si historique trop court", () => {
    expect(delta(recs, "personnel_units", 400)).toBeNull();
    expect(delta([], "x", 1)).toBeNull();
  });
});

describe("oryx", () => {
  const c = (name: string, total: number) => ({ name, total, destroyed: total, damaged: 0, abandoned: 0, captured: 0 });
  const f = {
    current: {
      RU: { totals: c("", 0), categories: [c("Tanks", 10), c("Radars", 3), c("Naval Ships and Submarines", 2)] },
      UA: { totals: c("", 0), categories: [c("Tanks", 4), c("Radars And Communications Equipment", 1), c("Naval Ships", 1)] },
    },
  } as unknown as OryxFile;
  it("aligne les catégories équivalentes des deux camps", () => {
    const rows = oryxRows(f);
    expect(rows).toHaveLength(3);
    expect(rows.map((r) => [r.RU?.total, r.UA?.total])).toEqual([[10, 4], [3, 1], [2, 1]]);
  });
  it("traduit les catégories connues, garde le nom sinon", () => {
    expect(oryxLabel("Tanks")).toBe("Chars");
    expect(oryxLabel("Something New")).toBe("Something New");
  });
});
