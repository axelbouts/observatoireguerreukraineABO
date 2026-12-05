import type { Weekly, WeekEntry } from "./types";

export function weekIndex(weekly: Weekly): WeekEntry[] {
  return [...weekly.weeks].sort((a, b) => a.week.localeCompare(b.week));
}

/** Index de la semaine demandée, sinon de la précédente disponible, sinon 0. */
export function nearestWeek(weeks: Pick<WeekEntry, "week">[], isoWeek: string): number {
  let best = 0;
  weeks.forEach((w, i) => {
    if (w.week <= isoWeek) best = i;
  });
  return best;
}

/** "2026-W49" -> "semaine 49 · 2026" */
export function weekLabel(isoWeek: string): string {
  const [y, w] = isoWeek.split("-W");
  return `semaine ${Number(w)} · ${y}`;
}
