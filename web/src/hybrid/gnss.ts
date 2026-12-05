import type { FeatureCollection, Polygon } from "geojson";
import type { SourceRef } from "../data";

/** data/hybrid/gnss_daily.json : séries par zone, alignées sur `dates` (jours suspects absents). */
export interface GnssZone { id: string; name: string; high: number[]; medium: number[]; share_high: number[] }
export interface GnssDailyFile {
  updated: string; source: SourceRef; upstream: SourceRef; declared_by: string; note: string;
  method: { resolution: number; min_aircraft: number; medium: number; high: number };
  backfill_complete: boolean; pending_days: number; dates: string[]; zones: GnssZone[];
}
export interface GnssCell { level: "high" | "medium"; bad_share: number; aircraft: number; ring: [number, number][] }
export interface GnssLatestFile {
  date: string; source: SourceRef; upstream: SourceRef; declared_by: string; note: string;
  bbox: [number, number, number, number]; cells: GnssCell[];
}

const DAY = 86_400_000;
const t = (iso: string) => Date.parse(`${iso}T00:00:00Z`);

/** Moyenne glissante sur `days` jours calendaires (fenêtre ]d - days, d]) : les jours manquants ne comptent pas. */
export function movingAverage(dates: string[], values: number[], days = 7): number[] {
  const out: number[] = [];
  let lo = 0, sum = 0;
  for (let i = 0; i < dates.length; i++) {
    sum += values[i];
    while (t(dates[lo]) <= t(dates[i]) - days * DAY) sum -= values[lo++];
    out.push(Math.round((sum / (i - lo + 1)) * 10) / 10);
  }
  return out;
}

export interface ZoneSummary {
  id: string; name: string; high: number; medium: number; share_high: number;
  /** moyenne des cellules fortes sur les 30 jours précédant le dernier jour (null si aucun jour) */
  prev30: number | null;
  /** variation relative du dernier jour par rapport à prev30 (null si prev30 vaut 0 ou manque) */
  change: number | null;
}

/** Chiffres du dernier jour par zone, comparés à la moyenne des 30 jours précédents. */
export function zoneSummaries(f: GnssDailyFile): ZoneSummary[] {
  const n = f.dates.length;
  if (!n) return [];
  const last = t(f.dates[n - 1]);
  const idx = f.dates.map((d, i) => [t(d), i] as const).filter(([d]) => d < last && d >= last - 30 * DAY).map(([, i]) => i);
  return f.zones.map((z) => {
    const prev30 = idx.length ? idx.reduce((s, i) => s + z.high[i], 0) / idx.length : null;
    const high = z.high[n - 1];
    return { id: z.id, name: z.name, high, medium: z.medium[n - 1], share_high: z.share_high[n - 1], prev30,
      change: prev30 ? (high - prev30) / prev30 : null };
  });
}

/** Cellules du dernier jour en GeoJSON (anneau fermé) pour MapLibre. */
export function cellsGeoJSON(f: GnssLatestFile): FeatureCollection<Polygon> {
  return { type: "FeatureCollection", features: f.cells.map((c) => ({
    type: "Feature", properties: { level: c.level, bad_share: c.bad_share, aircraft: c.aircraft },
    geometry: { type: "Polygon", coordinates: [[...c.ring, c.ring[0]]] },
  })) };
}

/** « +12 % » / « −8 % » / « = » ; null → tiret. */
export function fmtChange(c: number | null): string {
  if (c == null) return "—";
  const p = Math.round(c * 100);
  return p === 0 ? "=" : `${p > 0 ? "+" : "−"}${Math.abs(p)} %`;
}
