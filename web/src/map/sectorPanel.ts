import { declaredByLabel, escapeHtml, fmt } from "../labels";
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

export interface SectorForces {
  osint_7d: number; osint_30d: number; by_tag: Record<string, number>;
  latest: { date: string; title: string; url: string; declared_by: string; source: string }[];
  units_cited: { name: string; side: "RU" | "UA" | null; mentions: number; last_seen: string; url: string }[];
  units_manual: { unit: string; side: "RU" | "UA"; as_of: string; note?: string; source: { name: string; url: string } }[];
}

const ext = (url: string, text: string) => `<a href="${escapeHtml(url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(text)}</a>`;
const side = (s: "RU" | "UA" | null) => (s === "RU" ? `<b class="ru">RU</b>` : s === "UA" ? `<b class="ua">UA</b>` : `<span class="muted">?</span>`);

export function forcesHtml(name: string, f: SectorForces | undefined): string {
  if (!f) return "";
  const tags = Object.entries(f.by_tag).sort((a, b) => b[1] - a[1]).map(([t, n]) => `${escapeHtml(t)} ${n}`).join(" · ");
  return `
    <h4>Forces et activité <span class="badge">estimation, couverture partielle</span></h4>
    <p class="src">Fil OSINT : <b>${fmt(f.osint_7d)}</b> mentions en 7 j, ${fmt(f.osint_30d)} en 30 j${tags ? ` — ${tags}` : ""}.
      <a href="#/osint?sector=${encodeURIComponent(name)}">voir le fil</a></p>
    ${f.units_manual.length ? `<p class="src">Unités signalées (saisie sourcée) :</p><ul class="units">${f.units_manual.map((u) =>
      `<li>${side(u.side)} ${escapeHtml(u.unit)} <span class="muted">au ${escapeHtml(u.as_of)}</span> ${ext(u.source.url, "source")}</li>`).join("")}</ul>` : ""}
    ${f.units_cited.length ? `<p class="src">Unités citées dans le fil (relevé automatique, 30 j) :</p><ul class="units">${f.units_cited.slice(0, 8).map((u) =>
      `<li>${side(u.side)} ${ext(u.url, u.name)} <span class="muted">×${u.mentions}</span></li>`).join("")}</ul>` : `<p class="src">Aucune unité identifiée dans le fil sur 30 jours.</p>`}
    ${f.latest.length ? `<p class="src">Derniers éléments :</p><ul class="units">${f.latest.slice(0, 4).map((l) =>
      `<li>${ext(l.url, l.title.slice(0, 90))} <span class="muted">${escapeHtml(l.source)} · ${declaredByLabel(l.declared_by)}</span></li>`).join("")}</ul>` : ""}`;
}

export function sectorPanelHtml(name: string, weeks: WeekEntry[], idx: number, forces?: SectorForces): string {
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
    ${forcesHtml(name, forces)}`;
}
