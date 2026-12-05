import { expect, it } from "vitest";
import { matrix, type GeoItem } from "./geo";

const it_ = (actor: GeoItem["actor"], date: string, themes: GeoItem["themes"]) => ({ actor, date, themes }) as GeoItem;

it("matrice acteur × thème sur la fenêtre", () => {
  const m = matrix([
    it_("RU", "2026-12-05T10:00:00+00:00", ["négociations", "escalade"]),
    it_("RU", "2026-12-04T10:00:00+00:00", ["négociations"]),
    it_("US", "2026-12-03T10:00:00+00:00", []),
    it_("FR", "2026-11-01T10:00:00+00:00", ["sanctions"]),
  ], 7);
  expect(m).toEqual({ RU: { total: 2, "négociations": 2, escalade: 1 }, US: { total: 1 } });
  expect(matrix([], 7)).toEqual({});
});
