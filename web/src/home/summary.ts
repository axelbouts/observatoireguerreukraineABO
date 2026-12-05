// Synthèse « ce qui a changé » : fonctions pures sur les fichiers déjà publiés.
import type { BattlesFile } from "../battles/battles";
import type { StrikeDay } from "../strikes/aggregate";

const DAY = 86_400_000;
export const shift = (iso: string, days: number) => new Date(Date.parse(`${iso}T00:00:00Z`) + days * DAY).toISOString().slice(0, 10);

/** Drones et missiles lancés sur les 7 jours finissant à `end` et sur les 7 jours précédents. */
export function strikesWeekOverWeek(days: StrikeDay[], end: string): { cur: { drones: number; missiles: number }; prev: { drones: number; missiles: number } } {
  const sum = (from: string, to: string) => days.filter((d) => d.date > from && d.date <= to).reduce(
    (a, d) => ({ drones: a.drones + d.launched.drones, missiles: a.missiles + d.launched.missiles }), { drones: 0, missiles: 0 });
  return { cur: sum(shift(end, -7), end), prev: sum(shift(end, -14), shift(end, -7)) };
}

/** Variation en % (null si base nulle). */
export const pctChange = (cur: number, prev: number): number | null => (prev ? Math.round(((cur - prev) / prev) * 100) : null);

/** Localités des batailles dont le contrôle a changé depuis `since` (inclus). */
export function recentLocalityChanges(f: BattlesFile, since: string) {
  const out: { battle: string; name: string; date: string; from: string; to: string }[] = [];
  for (const b of f.battles) {
    for (const l of b.localities) {
      l.history.forEach((h, i) => {
        if (i > 0 && h.since >= since) out.push({ battle: b.name, name: l.name, date: h.since, from: l.history[i - 1].status, to: h.status });
      });
    }
  }
  return out.sort((a, b) => b.date.localeCompare(a.date));
}
