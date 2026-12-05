export interface FirePoint { lat: number; lon: number; frp: number; date: string; time: string; sector: string | null; oblast: string | null }
export interface FiresFile {
  source: { name: string; url: string }; declared_by: string; updated: string; source_errors: Record<string, string>;
  high_frp_mw: number;
  days: Record<string, { total: number; sectors: Record<string, number>; oblasts: Record<string, number>; outside_ua: number; outside_ua_high_frp: number }>;
  points: FirePoint[];
}

/** Feux par secteur : 7 derniers jours vs 7 jours précédents (jusqu'à la dernière date présente). */
export function sectorWeekly(f: FiresFile): { sector: string; cur: number; prev: number }[] {
  const dates = Object.keys(f.days).sort();
  if (!dates.length) return [];
  const end = Date.parse(`${dates[dates.length - 1]}T00:00:00Z`);
  const iso = (k: number) => new Date(end - k * 86_400_000).toISOString().slice(0, 10);
  const acc: Record<string, { cur: number; prev: number }> = {};
  for (const d of dates) {
    const slot = d > iso(7) ? "cur" : d > iso(14) ? "prev" : null;
    if (!slot) continue;
    for (const [s, n] of Object.entries(f.days[d].sectors)) (acc[s] ??= { cur: 0, prev: 0 })[slot] += n;
  }
  return Object.entries(acc).map(([sector, v]) => ({ sector, ...v })).sort((a, b) => b.cur - a.cur);
}

/** Feux de forte puissance hors Ukraine, regroupés en foyers (~5 km), du plus puissant au moins puissant. */
export function hotspotsOutsideUa(f: FiresFile, cell = 0.05): { lat: number; lon: number; frp: number; n: number; date: string }[] {
  const g: Record<string, { lat: number; lon: number; frp: number; n: number; date: string }> = {};
  for (const p of f.points) {
    if (p.oblast || p.frp < f.high_frp_mw) continue;
    const k = `${Math.round(p.lat / cell)}|${Math.round(p.lon / cell)}`;
    const c = (g[k] ??= { lat: p.lat, lon: p.lon, frp: 0, n: 0, date: p.date });
    c.n += 1;
    if (p.frp > c.frp) Object.assign(c, { frp: p.frp, lat: p.lat, lon: p.lon });
    if (p.date > c.date) c.date = p.date;
  }
  return Object.values(g).sort((a, b) => b.frp - a.frp);
}

export const firmsMapUrl = (lat: number, lon: number) =>
  `https://firms.modaps.eosdis.nasa.gov/map/#d:24hrs;@${lon.toFixed(3)},${lat.toFixed(3)},11z`;
