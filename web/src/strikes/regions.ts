// Alertes de menace aérienne par région (armée de l'air ukrainienne) : agrégation et carte SVG.

export interface AlertsFile {
  source: { name: string; url: string };
  declared_by: string;
  updated: string;
  since: string | null;
  weapons: string[];
  days: Record<string, Record<string, Record<string, number>>>;
}

export interface OblastFeature {
  type: "Feature";
  properties: { iso: string; fr: string; uk: string };
  geometry: { type: "Polygon" | "MultiPolygon"; coordinates: number[][][] | number[][][][] };
}

/** Somme par région sur les `windowDays` derniers jours (jusqu'au dernier jour présent), pour une arme ou toutes. */
export function totalsByOblast(f: AlertsFile, windowDays: number, weapon: string | null): { totals: Record<string, number>; from: string; to: string } {
  const dates = Object.keys(f.days).sort();
  const to = dates[dates.length - 1] ?? f.updated;
  const from = new Date(Date.parse(`${to}T00:00:00Z`) - (windowDays - 1) * 86_400_000).toISOString().slice(0, 10);
  const totals: Record<string, number> = {};
  for (const d of dates) {
    if (d < from) continue;
    for (const [iso, byWeapon] of Object.entries(f.days[d])) {
      for (const [w, n] of Object.entries(byWeapon)) {
        if (weapon && w !== weapon) continue;
        totals[iso] = (totals[iso] ?? 0) + n;
      }
    }
  }
  return { totals, from: from < (dates[0] ?? from) ? dates[0] : from, to };
}

/** Projection équirectangulaire corrigée de la latitude moyenne de l'Ukraine (~48.5°). */
export function projector(width: number) {
  const [minLon, maxLon, minLat, maxLat] = [22, 40.3, 44.3, 52.4];
  const k = Math.cos((48.5 * Math.PI) / 180);
  const scale = width / ((maxLon - minLon) * k);
  return {
    height: Math.round((maxLat - minLat) * scale),
    xy: (lon: number, lat: number): [number, number] => [(lon - minLon) * k * scale, (maxLat - lat) * scale],
  };
}

export function pathOf(g: OblastFeature["geometry"], xy: (lon: number, lat: number) => [number, number]): string {
  const polys = (g.type === "Polygon" ? [g.coordinates] : g.coordinates) as number[][][][];
  return polys.map((rings) => rings.map((ring) =>
    "M" + ring.map(([lon, lat]) => xy(lon, lat).map((v) => v.toFixed(1)).join(",")).join("L") + "Z").join("")).join("");
}

/** Couleur séquentielle (sombre -> rouge) ; échelle racine pour ne pas écraser les régions peu touchées. */
export function colorFor(n: number, max: number): string {
  if (!n || !max) return "#1d232b";
  const t = Math.sqrt(n / max);
  const mix = (a: number, b: number) => Math.round(a + (b - a) * t);
  return `rgb(${mix(70, 229)},${mix(42, 70)},${mix(42, 55)})`;
}
