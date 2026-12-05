import { describe, expect, it } from "vitest";
import { layoutUnits, unitIcon, unitsAt, type Unit } from "./units";

const u = (unit: string, over: Partial<Unit> = {}): Unit => ({
  side: "UA", unit, kind: "mécanisé", echelon: "brigade", anchor: [37.7, 48.55], anchor_label: "x",
  start: "2026-03-01", end: null, confidence: "probable", declared_by: "UA",
  source: { name: "s", url: "https://t.me/x/1" }, origin: "saisie", ...over,
});

const km = (a: [number, number], b: [number, number]) => {
  const dx = (a[0] - b[0]) * 111.32 * Math.cos((b[1] * Math.PI) / 180);
  const dy = (a[1] - b[1]) * 110.57;
  return Math.hypot(dx, dy);
};

describe("unitsAt", () => {
  it("garde les unités en cours et respecte la période", () => {
    const us = [u("en cours"), u("finie", { end: "2026-06-01" }), u("future", { start: "2026-12-01" })];
    expect(unitsAt(us, "2026-07-01").map((x) => x.unit)).toEqual(["en cours"]);
    expect(unitsAt(us, "2026-06-01").map((x) => x.unit)).toEqual(["en cours", "finie"]);
    expect(unitsAt(us, "2026-02-01")).toEqual([]);
  });
});

describe("layoutUnits", () => {
  it("une seule unité reste sur son ancre", () => expect(layoutUnits([u("a")])[0].position).toEqual([37.7, 48.55]));
  it("disperse les unités d'une même ancre en anneau ≈ 1,2 km, ordre stable", () => {
    const out = layoutUnits([u("c"), u("a"), u("b")]);
    const pos = out.map((o) => o.position);
    expect(new Set(pos.map((p) => p.join())).size).toBe(3);
    pos.forEach((p) => expect(km(p, [37.7, 48.55])).toBeCloseTo(1.2, 1));
    expect(layoutUnits([u("a"), u("b"), u("c")]).map((o) => o.position)).toEqual(
      ["a", "b", "c"].map((n) => out.find((o) => o.unit.unit === n)!.position));
  });
});

describe("unitIcon", () => {
  const svg = (url: string) => decodeURIComponent(url.split(",")[1]);
  it("cadre rectangle pour l'Ukraine, losange pour la Russie", () => {
    expect(svg(unitIcon(u("a")).url)).toContain("<rect");
    expect(svg(unitIcon(u("a", { side: "RU" })).url)).toContain("<polygon");
  });
  it("échelon écrit et pointillés si « signalée »", () => {
    expect(svg(unitIcon(u("a", { echelon: "division" })).url)).toContain(">XX<");
    expect(svg(unitIcon(u("a", { confidence: "signalée" })).url)).toContain("stroke-dasharray");
    expect(svg(unitIcon(u("a")).url)).not.toContain("stroke-dasharray");
  });
  it("identifiant stable par combinaison", () => {
    expect(unitIcon(u("a")).id).toBe(unitIcon(u("b")).id);
    expect(unitIcon(u("a")).id).not.toBe(unitIcon(u("a", { side: "RU" })).id);
    expect(unitIcon(u("a")).width).toBe(48);
  });
});
