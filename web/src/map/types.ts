import type { SourceRef } from "../data";

export interface SectorStat { occupied_km2: number; ru_gain: number | null; ua_gain: number | null }
export interface WeekEntry {
  week: string;
  snapshot: string;
  occupied_km2: number;
  delta_km2: { ru_gain: number; ua_gain: number } | null;
  sectors: Record<string, SectorStat>;
}
export interface Weekly { weeks: WeekEntry[] }

export interface FrontProps { layer: string; source: SourceRef; declared_by: string; date: string; source_updated?: string }
export type FrontFC = GeoJSON.FeatureCollection<GeoJSON.Polygon | GeoJSON.MultiPolygon, FrontProps>;
