import { describe, expect, it } from "vitest";
import {
  attributionCounts, attributionInfo, countryPoints, filterIncidents, matrix, sourcesLabel,
  type Attribution, type HybridFile, type HybridIncident,
} from "./hybrid";

const inc = (id: string, date: string, categories: string[], countries: string[], n = 1,
  attribution: Attribution = "non attribuée") =>
  ({ id, date: `${date}T10:00:00+00:00`, title: id, url: "https://example.org", categories, countries, attribution,
    attribution_by: null, n_sources: n, sources: [] }) as HybridIncident;
const f = {
  version: 2, updated: "2026-12-05", source_errors: {}, categories: ["sabotage", "cyber"],
  countries: { PL: { name: "Pologne", lon: 19, lat: 52 }, DE: { name: "Allemagne", lon: 10, lat: 51 } },
  attribution_levels: [{ level: "soupçonnée", help: "La Russie est citée dans un contexte de soupçon." }],
  incidents: [
    inc("a", "2026-12-04", ["sabotage"], ["PL"], 5, "attribuée officiellement"),
    inc("b", "2026-11-01", ["cyber", "sabotage"], ["PL", "DE"], 2, "soupçonnée"),
    inc("c", "2026-12-01", ["cyber"], ["DE"]),
  ],
} as HybridFile;

describe("hybride", () => {
  it("filtre par période, catégorie et pays", () => {
    expect(filterIncidents(f, { days: 7, category: null, country: null }).map((i) => i.id)).toEqual(["a", "c"]);
    expect(filterIncidents(f, { days: 90, category: "sabotage", country: "DE" }).map((i) => i.id)).toEqual(["b"]);
  });
  it("compte des incidents, pas des articles (5 sources = 1 incident)", () => {
    const pts = countryPoints(f, f.incidents);
    expect(pts.features.find((p) => p.properties!.iso === "PL")!.properties!.count).toBe(2);
    const m = matrix(f.incidents);
    expect(m[0].total).toBe(2);
    expect(m.find((r) => r.country === "PL")!.by).toEqual({ sabotage: 2, cyber: 1 });
    expect(m.find((r) => r.country === "DE")!.by).toEqual({ cyber: 2, sabotage: 1 });
  });
  it("libellés : nombre de sources et niveaux d'attribution", () => {
    expect(sourcesLabel(1)).toBe("1 source");
    expect(sourcesLabel(3)).toBe("3 sources");
    expect(attributionInfo(f, "soupçonnée")).toEqual({ label: "soupçonnée", cls: "att-sus",
      help: "La Russie est citée dans un contexte de soupçon." });
    expect(attributionInfo(f, "attribuée officiellement").cls).toBe("att-off");
    expect(attributionInfo(f, "non attribuée").help).toMatch(/Aucune attribution/);  // explication par défaut
    expect(attributionCounts(f.incidents)).toEqual({ "attribuée officiellement": 1, "soupçonnée": 1, "non attribuée": 1 });
  });
});
