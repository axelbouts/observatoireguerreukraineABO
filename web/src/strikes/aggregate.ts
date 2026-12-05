export interface Counts { missiles: number; drones: number }
export interface StrikeDay {
  date: string;
  period: "night" | "day";
  launched: Counts;
  destroyed: { missiles: number | null; drones: number | null };
  by_model: Record<string, number>;
  hits_locations: number | null;
  /** leurres « локаційно втрачені » (brouillage), publiés à part en 2024-2025 */
  lost_ew?: number | null;
  partial: boolean;
  post_id: number;
  post_url: string;
}
export interface StrikesFile {
  source: { name: string; url: string };
  declared_by: string;
  updated: string;
  backfill_complete?: boolean;
  days: StrikeDay[];
}

export type Period = "day" | "week" | "month";
export interface Bucket {
  period: string;
  launched_missiles: number;
  launched_drones: number;
  destroyed_missiles: number;
  destroyed_drones: number;
  intercept_rate_missiles: number | null;
  intercept_rate_drones: number | null;
}

export function isoWeek(iso: string): string {
  const d = new Date(`${iso}T00:00:00Z`);
  const day = (d.getUTCDay() + 6) % 7; // lundi = 0
  d.setUTCDate(d.getUTCDate() - day + 3); // jeudi de la semaine
  const year = d.getUTCFullYear();
  const week = 1 + Math.floor((d.getTime() - Date.UTC(year, 0, 1)) / 604_800_000);
  return `${year}-W${String(week).padStart(2, "0")}`;
}

function key(date: string, p: Period): string {
  return p === "day" ? date : p === "month" ? date.slice(0, 7) : isoWeek(date);
}

/** Somme nuit + jour par période. Le taux d'interception ne porte que sur les bilans qui publient les interceptions. */
export function aggregate(days: StrikeDay[], p: Period): Bucket[] {
  const acc = new Map<string, Bucket & { _lm: number; _ld: number }>();
  for (const d of days) {
    const k = key(d.date, p);
    const b = acc.get(k) ?? { period: k, launched_missiles: 0, launched_drones: 0, destroyed_missiles: 0,
      destroyed_drones: 0, intercept_rate_missiles: null, intercept_rate_drones: null, _lm: 0, _ld: 0 };
    b.launched_missiles += d.launched.missiles;
    b.launched_drones += d.launched.drones;
    if (d.destroyed.missiles != null) { b.destroyed_missiles += d.destroyed.missiles; b._lm += d.launched.missiles; }
    if (d.destroyed.drones != null) {
      b.destroyed_drones += d.destroyed.drones + (d.lost_ew ?? 0);
      b._ld += d.launched.drones;
    }
    acc.set(k, b);
  }
  return [...acc.values()]
    .sort((a, b) => a.period.localeCompare(b.period))
    .map(({ _lm, _ld, ...b }) => ({
      ...b,
      intercept_rate_missiles: _lm ? b.destroyed_missiles / _lm : null,
      intercept_rate_drones: _ld ? b.destroyed_drones / _ld : null,
    }));
}

export function topModels(days: StrikeDay[], n: number): { model: string; launched: number }[] {
  const acc = new Map<string, number>();
  for (const d of days) for (const [m, c] of Object.entries(d.by_model)) acc.set(m, (acc.get(m) ?? 0) + c);
  return [...acc.entries()].map(([model, launched]) => ({ model, launched })).sort((a, b) => b.launched - a.launched).slice(0, n);
}
