import { fmtDate } from "./labels";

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

export const COLLECTOR_LABELS: Record<string, string> = {
  front_deepstate: "Front (DeepState)",
  front_isw: "Front (ISW)",
  front_weekly: "Bilan hebdomadaire",
  strikes_airforce: "Frappes (armée de l'air UA)",
  ru_capture_claims: "Prises revendiquées (MoD russe)",
};

/** Âge maximal attendu (heures) des sources qui ne publient pas chaque jour ; 48 h pour les autres. */
export const MAX_AGE_HOURS: Record<string, number> = {
  front_isw: 7 * 24, front_weekly: 8 * 24, geopolitics_highlights: 7 * 24, energy_ru_oil: 10 * 24,
  aid_kiel: 45 * 24, losses_mediazona: 21 * 24, losses_statements: 60 * 24, drones_production: 400 * 24,
  fortifications: 10 * 24, localities: 8 * 24, battles: 8 * 24, front_frames: 8 * 24, hybrid: 7 * 24,
  ru_capture_claims: 7 * 24, // le MoD n'annonce pas une prise chaque jour
};

export interface Issue { text: string; level: "err" | "warn" }

/** Sources en erreur ou périmées, en clair (« Frappes … : données obsolètes (données au 03/12/2026) »). */
export function freshnessIssues(meta: { collectors: Record<string, { status: string; last_success: string | null; data_date?: string | null }> },
                                now: Date): Issue[] {
  return Object.entries(meta.collectors).flatMap(([name, c]): Issue[] => {
    const label = COLLECTOR_LABELS[name] ?? name;
    const asOf = c.data_date ? ` (données au ${fmtDate(c.data_date)})` : "";
    if (c.status === "error") return [{ text: `${label} : erreur à la dernière collecte${asOf}`, level: "err" }];
    if (dataFreshness(c, now, MAX_AGE_HOURS[name] ?? 48) !== "fresh") return [{ text: `${label} : données obsolètes${asOf}`, level: "warn" }];
    return [];
  });
}
