import type { SourceRef } from "../data";

export type Tag = "frappe" | "drones" | "combat" | "diplomatie" | "énergie" | "pertes";
export interface OsintItem {
  id: string; source_key: string; source: SourceRef; declared_by: string; date: string;
  title: string; text: string; url: string; tags: Tag[]; places: string[]; sectors: string[];
  confidence: "confirmé" | "non confirmé";
}
export interface OsintFile {
  updated: string; source_errors: Record<string, string>;
  places: Record<string, { lat: number; lon: number }>; items: OsintItem[];
}

export const TAG_LABEL: Record<Tag, string> = {
  frappe: "Frappes", drones: "Drones", combat: "Combats", diplomatie: "Diplomatie", énergie: "Énergie", pertes: "Victimes / pertes",
};

export interface Filters { source?: string; camp?: string; tag?: Tag; sector?: string; place?: string; confirmed?: boolean; q?: string }

export function applyFilters(items: OsintItem[], f: Filters): OsintItem[] {
  const q = f.q?.trim().toLowerCase();
  return items.filter((i) =>
    (!f.source || i.source_key === f.source) &&
    (!f.camp || i.declared_by === f.camp) &&
    (!f.tag || i.tags.includes(f.tag)) &&
    (!f.sector || i.sectors.includes(f.sector)) &&
    (!f.place || i.places.includes(f.place)) &&
    (!f.confirmed || i.confidence === "confirmé") &&
    (!q || `${i.title} ${i.text}`.toLowerCase().includes(q)));
}

/** Points de la carte : un par lieu cité dans les `days` derniers jours (relatif à l'item le plus récent). */
export function placePoints(file: OsintFile, days = 7): GeoJSON.FeatureCollection<GeoJSON.Point> {
  const latest = file.items[0]?.date;
  if (!latest) return { type: "FeatureCollection", features: [] };
  const from = new Date(Date.parse(latest) - days * 86_400_000).toISOString();
  const acc = new Map<string, { n: number; confirmed: number }>();
  for (const it of file.items) {
    if (it.date < from) continue;
    for (const p of it.places) {
      const a = acc.get(p) ?? { n: 0, confirmed: 0 };
      a.n += 1;
      if (it.confidence === "confirmé") a.confirmed += 1;
      acc.set(p, a);
    }
  }
  return {
    type: "FeatureCollection",
    features: [...acc.entries()].filter(([p]) => file.places[p]).map(([p, a]) => ({
      type: "Feature", geometry: { type: "Point", coordinates: [file.places[p].lon, file.places[p].lat] },
      properties: { place: p, n: a.n, confirmed: a.confirmed },
    })),
  };
}

/** Lit « #/osint?place=Pokrovsk&tag=frappe » en filtres. */
export function filtersFromHash(hash: string): Filters {
  const q = hash.split("?")[1];
  if (!q) return {};
  const p = new URLSearchParams(q);
  const f: Filters = {};
  for (const k of ["source", "camp", "tag", "sector", "place", "q"] as const) {
    const v = p.get(k);
    if (v) (f as Record<string, string>)[k] = v;
  }
  if (p.get("confirmed") === "1") f.confirmed = true;
  return f;
}
