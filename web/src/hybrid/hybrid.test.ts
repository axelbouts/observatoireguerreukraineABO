import { describe, expect, it } from "vitest";
import { countryPoints, filterItems, matrix, type HybridFile, type HybridItem } from "./hybrid";

const it_ = (id: string, date: string, categories: string[], countries: string[]) =>
  ({ id, date: `${date}T10:00:00+00:00`, title: id, categories, countries }) as HybridItem;
const f = {
  updated: "2026-12-05", source_errors: {}, categories: ["sabotage", "cyber"],
  countries: { PL: { name: "Pologne", lon: 19, lat: 52 }, DE: { name: "Allemagne", lon: 10, lat: 51 } },
  items: [it_("a", "2026-12-04", ["sabotage"], ["PL"]), it_("b", "2026-11-01", ["cyber", "sabotage"], ["PL", "DE"]), it_("c", "2026-12-01", ["cyber"], ["DE"])],
} as HybridFile;

describe("hybride", () => {
  it("filtre par période, catégorie et pays", () => {
    expect(filterItems(f, { days: 7, category: null, country: null }).map((i) => i.id)).toEqual(["a", "c"]);
    expect(filterItems(f, { days: 90, category: "sabotage", country: "DE" }).map((i) => i.id)).toEqual(["b"]);
  });
  it("points et matrice par pays", () => {
    const pts = countryPoints(f, f.items);
    expect(pts.features.find((p) => p.properties!.iso === "PL")!.properties!.count).toBe(2);
    const m = matrix(f.items);
    expect(m[0].total).toBe(2);
    expect(m.find((r) => r.country === "DE")!.by).toEqual({ cyber: 2, sabotage: 1 });
  });
});
