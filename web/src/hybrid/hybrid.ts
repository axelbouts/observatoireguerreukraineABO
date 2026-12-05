export interface HybridItem {
  id: string; date: string; title: string; summary: string; url: string; source: { name: string; url: string };
  declared_by: string; origin: "auto" | "manual"; categories: string[]; countries: string[]; attribution: string;
}
export interface HybridFile {
  updated: string; source_errors: Record<string, string>; categories: string[];
  countries: Record<string, { name: string; lon: number; lat: number }>; items: HybridItem[];
}
export interface HybridFilters { days: number; category: string | null; country: string | null }

export function filterItems(f: HybridFile, flt: HybridFilters): HybridItem[] {
  const ref = Date.parse(`${f.updated}T23:59:59Z`);
  const from = new Date(ref - flt.days * 86_400_000).toISOString();
  return f.items.filter((i) => i.date >= from
    && (!flt.category || i.categories.includes(flt.category))
    && (!flt.country || i.countries.includes(flt.country)));
}

/** Points par pays (nombre d'items) pour la carte. */
export function countryPoints(f: HybridFile, items: HybridItem[]): GeoJSON.FeatureCollection<GeoJSON.Point> {
  const n: Record<string, number> = {};
  for (const i of items) for (const c of i.countries) n[c] = (n[c] ?? 0) + 1;
  return {
    type: "FeatureCollection",
    features: Object.entries(n).filter(([c]) => f.countries[c]).map(([c, count]) => ({
      type: "Feature", properties: { iso: c, name: f.countries[c].name, count },
      geometry: { type: "Point", coordinates: [f.countries[c].lon, f.countries[c].lat] },
    })),
  };
}

/** Matrice pays × catégorie, pays triés par total décroissant. */
export function matrix(items: HybridItem[]): { country: string; total: number; by: Record<string, number> }[] {
  const m: Record<string, Record<string, number>> = {};
  for (const i of items) for (const c of i.countries) for (const k of i.categories) {
    m[c] ??= {}; m[c][k] = (m[c][k] ?? 0) + 1;
  }
  const total = (c: string) => items.filter((i) => i.countries.includes(c)).length;
  return Object.keys(m).map((c) => ({ country: c, total: total(c), by: m[c] })).sort((a, b) => b.total - a.total);
}
