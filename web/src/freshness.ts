export type Freshness = "fresh" | "stale" | "never";

export function freshness(lastSuccess: string | null | undefined, now: Date, maxAgeHours = 48): Freshness {
  if (!lastSuccess) return "never";
  const ageH = (now.getTime() - new Date(lastSuccess).getTime()) / 3_600_000;
  return ageH > maxAgeHours ? "stale" : "fresh";
}

/** Fraîcheur d'un module : sur la date de la donnée (fin de journée) si connue, sinon sur la date de collecte. */
export function dataFreshness(c: { last_success: string | null; data_date?: string | null }, now: Date, maxAgeHours = 48): Freshness {
  if (!c.last_success) return "never";
  return freshness(c.data_date ? `${c.data_date}T23:59:59Z` : c.last_success, now, maxAgeHours);
}
