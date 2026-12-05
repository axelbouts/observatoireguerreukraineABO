export type Attribution = "attribuée officiellement" | "soupçonnée" | "non attribuée";

/** Un article rattaché à un incident (le déclarant est celui de la source). */
export interface HybridSource {
  id: string; name: string; url: string; date: string; declared_by: string;
  origin: "manual" | "specialist" | "general"; title: string; summary?: string; attribution: Attribution;
}
/** Un incident = un fait, regroupant les articles qui le rapportent. */
export interface HybridIncident {
  id: string; date: string; title: string; summary?: string; url: string; categories: string[]; countries: string[];
  attribution: Attribution; attribution_by: { name: string; declared_by: string } | null;
  n_sources: number; sources: HybridSource[];
}
export interface HybridFile {
  version: 2; updated: string; source_errors: Record<string, string>; categories: string[];
  countries: Record<string, { name: string; lon: number; lat: number }>;
  attribution_levels: { level: Attribution; help: string }[];
  incidents: HybridIncident[];
}
export interface HybridFilters { days: number; category: string | null; country: string | null }

export function filterIncidents(f: HybridFile, flt: HybridFilters): HybridIncident[] {
  const ref = Date.parse(`${f.updated}T23:59:59Z`);
  const from = new Date(ref - flt.days * 86_400_000).toISOString();
  return f.incidents.filter((i) => i.date >= from
    && (!flt.category || i.categories.includes(flt.category))
    && (!flt.country || i.countries.includes(flt.country)));
}

/** Points par pays (nombre d'incidents, pas d'articles) pour la carte. */
export function countryPoints(f: HybridFile, incidents: HybridIncident[]): GeoJSON.FeatureCollection<GeoJSON.Point> {
  const n: Record<string, number> = {};
  for (const i of incidents) for (const c of new Set(i.countries)) n[c] = (n[c] ?? 0) + 1;
  return {
    type: "FeatureCollection",
    features: Object.entries(n).filter(([c]) => f.countries[c]).map(([c, count]) => ({
      type: "Feature", properties: { iso: c, name: f.countries[c].name, count },
      geometry: { type: "Point", coordinates: [f.countries[c].lon, f.countries[c].lat] },
    })),
  };
}

/** Matrice pays × catégorie (en incidents), pays triés par total décroissant. */
export function matrix(incidents: HybridIncident[]): { country: string; total: number; by: Record<string, number> }[] {
  const m: Record<string, Record<string, number>> = {};
  for (const i of incidents) for (const c of new Set(i.countries)) for (const k of new Set(i.categories)) {
    m[c] ??= {}; m[c][k] = (m[c][k] ?? 0) + 1;
  }
  const total = (c: string) => incidents.filter((i) => i.countries.includes(c)).length;
  return Object.keys(m).map((c) => ({ country: c, total: total(c), by: m[c] })).sort((a, b) => b.total - a.total);
}

export function sourcesLabel(n: number): string {
  return `${n} source${n > 1 ? "s" : ""}`;
}

const LEVEL_CLASS: Record<Attribution, string> = {
  "attribuée officiellement": "att-off", "soupçonnée": "att-sus", "non attribuée": "att-none",
};
const LEVEL_HELP_FALLBACK: Record<Attribution, string> = {
  "attribuée officiellement": "Une autorité est rapportée comme accusant la Russie ou la Biélorussie.",
  "soupçonnée": "La Russie est citée dans un contexte de soupçon, sans accusation officielle rapportée.",
  "non attribuée": "Aucune attribution repérée dans les articles.",
};

/** Libellé, classe CSS et explication (infobulle) d'un niveau d'attribution. */
export function attributionInfo(f: HybridFile, level: Attribution): { label: string; cls: string; help: string } {
  const help = f.attribution_levels?.find((l) => l.level === level)?.help ?? LEVEL_HELP_FALLBACK[level] ?? "";
  return { label: level, cls: LEVEL_CLASS[level] ?? "att-none", help };
}

/** Nombre d'incidents par niveau d'attribution, dans l'ordre fort → faible. */
export function attributionCounts(incidents: HybridIncident[]): Record<Attribution, number> {
  const out: Record<Attribution, number> = { "attribuée officiellement": 0, "soupçonnée": 0, "non attribuée": 0 };
  for (const i of incidents) out[i.attribution] = (out[i.attribution] ?? 0) + 1;
  return out;
}
