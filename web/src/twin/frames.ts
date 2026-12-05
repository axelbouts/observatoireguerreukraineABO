/** Images pré-calculées du front (pipeline : front_frames) : index, choix de l'image à une date, cache. */
import { loadJSON } from "../data";

export type MP = number[][][][];
/** MultiLineString : ligne de contact (contour du territoire occupé sans frontière, côtes ni cercle de découpe). */
export type ML = number[][][];
export interface FramesIndex { updated: string; dates: string[]; battles: Record<string, { file: string; bytes: number }> }
export interface OverviewFrame { date: string; layers: Record<"occupied" | "contested" | "gained" | "lost", MP>; frontline?: ML }
export interface BattleFrame { date: string; occupied: MP; contested: MP; gained?: MP; lost?: MP; frontline?: ML }
export interface BattleFrames { id: string; bbox: [number, number, number, number]; frames: BattleFrame[] }

/** Dernière date ≤ t (dates croissantes) ; null si t précède la première image. */
export function frameAt(dates: string[], t: string): string | null {
  let lo = 0;
  let hi = dates.length - 1;
  let best: string | null = null;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (dates[mid] <= t) { best = dates[mid]; lo = mid + 1; } else hi = mid - 1;
  }
  return best;
}

export interface FrameCache {
  index(): Promise<FramesIndex | null>;
  overview(date: string): Promise<OverviewFrame | null>;
  battle(id: string): Promise<BattleFrames | null>;
}

export function createFrameCache(load: typeof loadJSON = loadJSON): FrameCache {
  const cache = new Map<string, Promise<unknown>>();
  const get = <T>(path: string): Promise<T | null> => {
    let p = cache.get(path) as Promise<T | null> | undefined;
    if (!p) {
      p = load<T>(path).catch((e) => {
        cache.delete(path); // une erreur passagère ne doit pas rester en cache
        console.warn(`Image du front indisponible : ${path}`, e);
        return null;
      });
      cache.set(path, p);
    }
    return p;
  };
  return {
    index: () => get<FramesIndex>("front/frames/index.json"),
    overview: (date) => get<OverviewFrame>(`front/frames/w/${date}.json`),
    async battle(id) {
      const idx = await get<FramesIndex>("front/frames/index.json");
      const entry = idx?.battles?.[id];
      return entry ? get<BattleFrames>(entry.file) : null;
    },
  };
}
