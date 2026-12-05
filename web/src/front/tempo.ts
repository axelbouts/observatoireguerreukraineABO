// Rythme du front par secteur, à partir de front/weekly.json (gains hebdomadaires par secteur).

export interface WeeklyFile {
  weeks: { week: string; snapshot: string; occupied_km2: number; delta_km2?: { ru_gain: number; ua_gain: number } | null;
    sectors: Record<string, { occupied_km2: number; ru_gain: number | null; ua_gain: number | null }> }[];
}

export interface SectorTempo { sector: string; net_4w: number; ru_4w: number; ua_4w: number; prev_net_4w: number | null; series: number[] }

const r1 = (x: number) => Math.round(x * 10) / 10;

/** Moyenne glissante sur `n` semaines du solde net (gains russes − gains ukrainiens), par secteur, triée par activité. */
export function sectorTempo(f: WeeklyFile, n = 4): SectorTempo[] {
  const weeks = f.weeks.filter((w) => Object.values(w.sectors).some((s) => s.ru_gain != null));
  if (!weeks.length) return [];
  const names = Object.keys(weeks[weeks.length - 1].sectors);
  const net = (w: WeeklyFile["weeks"][number], s: string) => (w.sectors[s]?.ru_gain ?? 0) - (w.sectors[s]?.ua_gain ?? 0);
  const avg = (ws: WeeklyFile["weeks"], s: string, k: (w: WeeklyFile["weeks"][number]) => number) =>
    ws.length ? ws.reduce((a, w) => a + k(w), 0) / ws.length : 0;
  return names.map((s) => {
    const last = weeks.slice(-n);
    const prev = weeks.slice(-2 * n, -n);
    const series = weeks.map((_, i) => r1(avg(weeks.slice(Math.max(0, i - n + 1), i + 1), s, (w) => net(w, s))));
    return {
      sector: s,
      net_4w: r1(avg(last, s, (w) => net(w, s))),
      ru_4w: r1(avg(last, s, (w) => w.sectors[s]?.ru_gain ?? 0)),
      ua_4w: r1(avg(last, s, (w) => w.sectors[s]?.ua_gain ?? 0)),
      prev_net_4w: prev.length === n ? r1(avg(prev, s, (w) => net(w, s))) : null,
      series,
    };
  }).sort((a, b) => b.ru_4w + b.ua_4w - (a.ru_4w + a.ua_4w));
}
