import { describe, expect, it } from "vitest";
import { applyFilters, filtersFromHash, placePoints, type OsintFile, type OsintItem } from "./feed";

const item = (o: Partial<OsintItem>): OsintItem => ({
  id: "x", source_key: "ki", source: { name: "KI", url: "https://k" }, declared_by: "UA", date: "2026-12-05T10:00:00+00:00",
  title: "Attack on Pokrovsk", text: "", url: "https://k/1", tags: ["frappe"], places: ["Pokrovsk"], sectors: ["Pokrovsk"],
  confidence: "non confirmé", ...o,
});
const items = [
  item({ id: "a" }),
  item({ id: "b", source_key: "rybar", declared_by: "RU", tags: ["combat"], confidence: "confirmé", title: "Бои" }),
  item({ id: "c", date: "2026-11-20T00:00:00+00:00", places: ["Kharkiv"], sectors: [] }),
];

describe("osint feed", () => {
  it("filtres combinés", () => {
    expect(applyFilters(items, { camp: "RU" }).map((i) => i.id)).toEqual(["b"]);
    expect(applyFilters(items, { tag: "frappe", sector: "Pokrovsk" }).map((i) => i.id)).toEqual(["a"]);
    expect(applyFilters(items, { confirmed: true }).map((i) => i.id)).toEqual(["b"]);
    expect(applyFilters(items, { q: "бои" }).map((i) => i.id)).toEqual(["b"]);
  });
  it("points de carte sur 7 jours", () => {
    const file = { places: { Pokrovsk: { lat: 48.28, lon: 37.18 }, Kharkiv: { lat: 50, lon: 36 } }, items } as unknown as OsintFile;
    const fc = placePoints(file);
    expect(fc.features).toHaveLength(1);
    expect(fc.features[0].properties).toEqual({ place: "Pokrovsk", n: 2, confirmed: 1 });
  });
  it("filtres depuis le hash", () => {
    expect(filtersFromHash("#/osint?place=Pokrovsk&confirmed=1")).toEqual({ place: "Pokrovsk", confirmed: true });
    expect(filtersFromHash("#/osint")).toEqual({});
  });
});
