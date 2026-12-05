export type Freshness = "fresh" | "stale" | "never";

export function freshness(lastSuccess: string | null | undefined, now: Date, maxAgeHours = 48): Freshness {
  if (!lastSuccess) return "never";
  const ageH = (now.getTime() - new Date(lastSuccess).getTime()) / 3_600_000;
  return ageH > maxAgeHours ? "stale" : "fresh";
}
