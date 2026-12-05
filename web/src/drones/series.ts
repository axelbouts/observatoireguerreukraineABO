import type { StrikeDay } from "../strikes/aggregate";

export interface RuModClaim { post_id: number; post_url: string; date: string; period: "night" | "day"; drones: number }
export interface RuModFile { source: { name: string; url: string }; declared_by: string; updated: string; claims: RuModClaim[] }

export interface Production {
  date: string; declared_by: string; about: "RU" | "UA"; kind: "production" | "capacity" | "plan" | "deliveries";
  quantity: number; unit: string; note?: string; source: { name: string; url: string };
}

export const KIND_LABEL: Record<Production["kind"], string> = {
  production: "production", capacity: "capacité", plan: "objectif / plan", deliveries: "livraisons",
};

/** Somme par mois d'une valeur datée. */
export function byMonth<T>(rows: T[], date: (r: T) => string, value: (r: T) => number): { month: string; value: number }[] {
  const m = new Map<string, number>();
  for (const r of rows) m.set(date(r).slice(0, 7), (m.get(date(r).slice(0, 7)) ?? 0) + value(r));
  return [...m.entries()].sort(([a], [b]) => a.localeCompare(b)).map(([month, value]) => ({ month, value }));
}

/** Somme par jour (nuit + jour) et jour record. */
export function dailyTotals<T>(rows: T[], date: (r: T) => string, value: (r: T) => number): { date: string; value: number }[] {
  const m = new Map<string, number>();
  for (const r of rows) m.set(date(r), (m.get(date(r)) ?? 0) + value(r));
  return [...m.entries()].sort(([a], [b]) => a.localeCompare(b)).map(([date, value]) => ({ date, value }));
}

export function record(days: { date: string; value: number }[]): { date: string; value: number } | null {
  return days.reduce<{ date: string; value: number } | null>((best, d) => (!best || d.value > best.value ? d : best), null);
}

/** Total des `n` derniers jours calendaires jusqu'à la dernière date présente. */
export function lastDays(days: { date: string; value: number }[], n: number): number {
  if (!days.length) return 0;
  const end = Date.parse(`${days[days.length - 1].date}T00:00:00Z`);
  const from = new Date(end - (n - 1) * 86_400_000).toISOString().slice(0, 10);
  return days.filter((d) => d.date >= from).reduce((s, d) => s + d.value, 0);
}

export const launchedDrones = (d: StrikeDay) => d.launched.drones;
