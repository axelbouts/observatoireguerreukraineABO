export type Status = "occupée" | "contestée" | "ukrainienne";

export interface Locality { name: string; lon: number; lat: number; status: Status | null; history: { since: string; status: Status }[] }
export interface Battle {
  id: string; name: string; since: string; center: [number, number]; radius_km: number; summary: string;
  area_km2: number; share_occupied: number | null; tempo_4w: number | null;
  series: { week: string; snapshot: string; occupied_km2: number; contested_km2: number }[];
  localities: Locality[];
  osint: { date: string; title: string; url: string; declared_by: string; source: string; confidence?: string }[];
}
export interface BattlesFile { updated: string; snapshot: string | null; battles: Battle[] }

/** Dernier changement de contrôle d'une localité ; null si aucun changement observé dans la période suivie. */
export function lastChange(l: Locality): { since: string; from: Status; to: Status } | null {
  const h = l.history;
  return h.length < 2 ? null : { since: h[h.length - 1].since, from: h[h.length - 2].status, to: h[h.length - 1].status };
}

/** Tri : les batailles qui bougent le plus (|rythme|) d'abord. */
export function byIntensity(bs: Battle[]): Battle[] {
  return [...bs].sort((a, b) => Math.abs(b.tempo_4w ?? 0) - Math.abs(a.tempo_4w ?? 0));
}

export function tempoLabel(t: number | null): string {
  if (t == null) return "—";
  if (t === 0) return "stable";
  return `${t > 0 ? "+" : "−"}${Math.abs(t).toLocaleString("fr-FR")} km²/sem. ${t > 0 ? "(avance russe)" : "(recul russe)"}`;
}
