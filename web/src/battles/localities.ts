export type Status = "ukrainienne" | "contestée" | "occupée";
export interface Change {
  id: number; name: string; name_en: string; place: string; population: number | null; lat: number; lon: number;
  sector: string | null; from: Status; to: Status; reverted: boolean;
}
export interface LocalitiesFile {
  updated: string; snapshot: string | null; gazetteer: { fetched: string; count: number; license: string };
  current: Record<Status, number>; weeks: { week: string; snapshot: string; ru_gained: number; ua_regained: number; changes: Change[] }[];
}

/** Changements « réels » : sans les allers-retours d'une semaine sur l'autre (redessin des polygones). */
export const solid = (cs: Change[]) => cs.filter((c) => !c.reverted);

/** Total sur les n dernières semaines (weeks est du plus récent au plus ancien). */
export function recentTotals(f: LocalitiesFile, n: number): { ru: number; ua: number } {
  return f.weeks.slice(0, n).reduce((a, w) => ({ ru: a.ru + w.ru_gained, ua: a.ua + w.ua_regained }), { ru: 0, ua: 0 });
}

export const PLACE_FR: Record<string, string> = { city: "ville", town: "bourg", village: "village" };
