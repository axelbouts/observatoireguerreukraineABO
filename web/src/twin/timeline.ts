/** Frise temporelle globale : pas d'un jour, lecture animée, densité d'événements, périodes sans données. */
import type { LocalitiesFile } from "../battles/localities";
import { fmtDate } from "../labels";
import type { Store } from "./state";

export const MIN_T = "2022-02-24";
export type Speed = "week" | "month";
const DAYS_PER_S: Record<Speed, number> = { week: 7, month: 30 };
const DAY = 86_400_000;

const toDay = (iso: string) => Date.parse(`${iso}T00:00:00Z`) / DAY;
const fromDay = (d: number) => new Date(d * DAY).toISOString().slice(0, 10);
export const addDays = (iso: string, n: number) => fromDay(toDay(iso) + n);
export const daysBetween = (a: string, b: string) => Math.round(toDay(b) - toDay(a));

export function advance(t: string, speed: Speed, dtMs: number, maxT: string): { t: string; ended: boolean } {
  const next = addDays(t, Math.floor((dtMs / 1000) * DAYS_PER_S[speed] + 1e-9));
  return next >= maxT ? { t: maxT, ended: true } : { t: next, ended: false };
}

interface StrikeDayLike { date: string; launched?: { drones?: number; missiles?: number } }
type LocLike = Pick<LocalitiesFile, "weeks"> | { weeks: { snapshot: string; changes: { reverted: boolean }[] }[] };

export function density(strikes: StrikeDayLike[] | null, loc: LocLike | null, minT: string, maxT: string, bins: number) {
  const out = { strikes: new Array<number>(bins).fill(0), localities: new Array<number>(bins).fill(0) };
  const span = daysBetween(minT, maxT) + 1;
  const bin = (iso: string) => {
    const i = Math.floor((daysBetween(minT, iso) / span) * bins);
    return i >= 0 && i < bins ? i : -1;
  };
  for (const d of strikes ?? []) {
    const i = bin(d.date);
    if (i >= 0) out.strikes[i] += (d.launched?.drones ?? 0) + (d.launched?.missiles ?? 0);
  }
  for (const w of loc?.weeks ?? []) {
    const i = bin(w.snapshot);
    if (i >= 0) out.localities[i] += w.changes.filter((c) => !c.reverted).length;
  }
  return out;
}

export function noDataRanges(firstFrame: string | null, minT: string, maxT: string): [string, string][] {
  if (!firstFrame) return [[minT, maxT]];
  return firstFrame > minT ? [[minT, addDays(firstFrame, -1)]] : [];
}

function sparkSvg(d: { strikes: number[]; localities: number[] }, gaps: [string, string][], minT: string, maxT: string): string {
  const n = d.strikes.length || 1;
  const span = daysBetween(minT, maxT) + 1;
  const bars = (vals: number[], cls: string, h: number, y0: number) => {
    const max = Math.max(1, ...vals);
    return vals.map((v, i) => {
      const bh = (v / max) * h;
      return v ? `<rect class="${cls}" x="${(i / n) * 100}%" y="${y0 + h - bh}" width="${100 / n}%" height="${bh}"/>` : "";
    }).join("");
  };
  const grey = gaps.map(([a, b]) =>
    `<rect class="tl-gap" x="${(daysBetween(minT, a) / span) * 100}%" y="0" width="${((daysBetween(a, b) + 1) / span) * 100}%" height="24"><title>Pas de données du front avant le ${fmtDate(addDays(b, 1))}</title></rect>`).join("");
  return `<svg class="tl-density" width="100%" height="24" preserveAspectRatio="none" role="img"
    aria-label="Densité d'événements : frappes (haut) et localités ayant changé de mains (bas)">${grey}${bars(d.strikes, "tl-strikes", 12, 0)}${bars(d.localities, "tl-loc", 10, 14)}</svg>`;
}

export function mountTimeline(el: HTMLElement, store: Store,
                              opts: { maxT: string; firstFrame: string | null; density: ReturnType<typeof density> }) {
  const total = daysBetween(MIN_T, opts.maxT);
  el.classList.add("timeline");
  el.innerHTML = `
    <button class="play" type="button" aria-pressed="false" aria-label="Lecture">▶</button>
    <select class="speed" aria-label="Vitesse de lecture">
      <option value="week">1 semaine/s</option><option value="month">1 mois/s</option></select>
    <div class="tl-track">
      ${sparkSvg(opts.density, noDataRanges(opts.firstFrame, MIN_T, opts.maxT), MIN_T, opts.maxT)}
      <input type="range" min="0" max="${total}" step="1" aria-label="Date de la frise"/>
      <div class="tl-ends"><span>${fmtDate(MIN_T)}</span><span>${fmtDate(opts.maxT)}</span></div>
    </div>
    <output class="tl-date" aria-live="polite"></output>`;
  const btn = el.querySelector<HTMLButtonElement>("button.play")!;
  const range = el.querySelector<HTMLInputElement>("input[type=range]")!;
  const speed = el.querySelector<HTMLSelectElement>("select.speed")!;
  const out = el.querySelector<HTMLOutputElement>(".tl-date")!;
  let raf = 0;
  let last = 0;
  let acc = 0;
  let playing = false;
  let selfUpdate = false;

  const render = (t: string) => {
    range.value = String(daysBetween(MIN_T, t));
    out.textContent = fmtDate(t);
  };
  const setT = (t: string, replace = true) => {
    selfUpdate = true;
    store.set({ t }, { replace });
    selfUpdate = false;
  };
  const stop = () => {
    playing = false;
    cancelAnimationFrame(raf);
    btn.setAttribute("aria-pressed", "false");
    btn.textContent = "▶";
    btn.setAttribute("aria-label", "Lecture");
  };
  const tick = (now: number) => {
    if (!playing) return;
    acc += last ? now - last : 0;
    last = now;
    const cur = store.get().t;
    const r = advance(cur, speed.value as Speed, acc, opts.maxT);
    if (r.t !== cur) { acc = 0; setT(r.t); }
    if (r.ended) stop(); else raf = requestAnimationFrame(tick);
  };
  const play = () => {
    if (store.get().t >= opts.maxT) setT(MIN_T);
    playing = true;
    last = 0;
    acc = 0;
    btn.setAttribute("aria-pressed", "true");
    btn.textContent = "⏸";
    btn.setAttribute("aria-label", "Pause");
    raf = requestAnimationFrame(tick);
  };
  btn.addEventListener("click", () => (playing ? stop() : play()));
  range.addEventListener("input", () => setT(addDays(MIN_T, Number(range.value))));
  const onKey = (e: KeyboardEvent) => {
    const tag = (e.target as HTMLElement | null)?.tagName;
    if (tag === "INPUT" && e.target !== range || tag === "TEXTAREA" || tag === "SELECT") return;
    if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
      if (e.target === range && !e.shiftKey) return; // le curseur gère déjà ±1 jour
      e.preventDefault();
      const step = (e.shiftKey ? 7 : 1) * (e.key === "ArrowLeft" ? -1 : 1);
      const t = addDays(store.get().t, step);
      setT(t < MIN_T ? MIN_T : t > opts.maxT ? opts.maxT : t);
    } else if (e.key === " " && tag !== "BUTTON") {
      e.preventDefault();
      if (playing) stop(); else play();
    }
  };
  window.addEventListener("keydown", onKey);
  const off = store.subscribe((s, prev) => {
    render(s.t);
    if (playing && !selfUpdate && (s.lens !== prev.lens || s.battle !== prev.battle)) stop();
  });
  render(store.get().t);
  return {
    stop,
    play,
    destroy() { stop(); off(); window.removeEventListener("keydown", onKey); },
  };
}
