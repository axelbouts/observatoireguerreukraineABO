import { escapeHtml, fmt } from "../labels";
import type { WeekEntry } from "./types";
import { weekLabel } from "./weekSlider";

/** Mini-barres SVG : gains russes (haut, rouge) et ukrainiens (bas, bleu) par semaine. */
export function sparkline(points: { ru: number; ua: number }[], w = 240, h = 60): string {
  const max = Math.max(1, ...points.flatMap((p) => [p.ru, p.ua]));
  const bw = w / Math.max(1, points.length);
  const mid = h / 2;
  const bars = points
    .map((p, i) => {
      const x = (i * bw + 1).toFixed(1);
      const ru = ((p.ru / max) * (mid - 2)).toFixed(1);
      const ua = ((p.ua / max) * (mid - 2)).toFixed(1);
      return `<rect x="${x}" y="${(mid - Number(ru)).toFixed(1)}" width="${(bw - 2).toFixed(1)}" height="${ru}" fill="var(--ru)"/>` +
        `<rect x="${x}" y="${mid}" width="${(bw - 2).toFixed(1)}" height="${ua}" fill="var(--ua)"/>`;
    })
    .join("");
  return `<svg viewBox="0 0 ${w} ${h}" width="${w}" height="${h}" role="img" aria-label="Gains hebdomadaires">` +
    `<line x1="0" x2="${w}" y1="${mid}" y2="${mid}" stroke="var(--line)"/>${bars}</svg>`;
}

export function sectorPanelHtml(name: string, weeks: WeekEntry[], idx: number): string {
  const cur = weeks[idx]?.sectors[name];
  if (!cur) return `<h3>${escapeHtml(name)}</h3><p class="src">Pas de données pour ce secteur.</p>`;
  const last = weeks.slice(Math.max(0, idx - 11), idx + 1).map((w) => ({
    ru: w.sectors[name]?.ru_gain ?? 0,
    ua: w.sectors[name]?.ua_gain ?? 0,
  }));
  return `
    <button class="close" aria-label="Fermer">×</button>
    <h3>${escapeHtml(name)}</h3>
    <p class="src">${weekLabel(weeks[idx].week)}</p>
    <dl>
      <dt>Sous contrôle russe</dt><dd>${fmt(cur.occupied_km2)} km²</dd>
      <dt>Gain russe cette semaine</dt><dd class="ru">+${fmt(cur.ru_gain)} km²</dd>
      <dt>Gain ukrainien cette semaine</dt><dd class="ua">+${fmt(cur.ua_gain)} km²</dd>
    </dl>
    <p class="src">12 dernières semaines (rouge : gains russes · bleu : gains ukrainiens)</p>
    ${sparkline(last)}
    <p class="src">Effectifs et frappes par secteur : prochains incréments.</p>`;
}
