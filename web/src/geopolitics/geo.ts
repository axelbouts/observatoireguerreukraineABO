export type Actor = "UA" | "RU" | "US" | "FR" | "DE" | "GB" | "EU" | "CN" | "NATO";
export type Theme = "aide militaire" | "sanctions" | "négociations" | "énergie" | "escalade";
export interface GeoItem {
  id: string; actor: Actor; origin: "official" | "press_gdelt" | "press_osint"; declared_by: string; date: string;
  title: string; summary: string; url: string; source: { name: string; url: string }; themes: Theme[];
}
export interface GeoFile { updated: string; source_errors: Record<string, string>; actors: Record<Actor, string>; items: GeoItem[] }
export interface Highlight { date: string; actor: Actor | "multi"; title: string; note?: string; source: { name: string; url: string } }

export const THEMES: Theme[] = ["aide militaire", "sanctions", "négociations", "énergie", "escalade"];
export const ORIGIN_LABEL: Record<GeoItem["origin"], string> = {
  official: "communiqué officiel", press_gdelt: "repris par la presse", press_osint: "repris par la presse",
};

/** Compte par acteur × thème sur les `days` derniers jours (relatif à l'item le plus récent). */
export function matrix(items: GeoItem[], days: number): Record<string, Record<string, number>> {
  const latest = items[0]?.date;
  const out: Record<string, Record<string, number>> = {};
  if (!latest) return out;
  const from = new Date(Date.parse(latest) - days * 86_400_000).toISOString();
  for (const i of items) {
    if (i.date < from) continue;
    const row = (out[i.actor] ??= { total: 0 });
    row.total += 1;
    for (const t of i.themes) row[t] = (row[t] ?? 0) + 1;
  }
  return out;
}
