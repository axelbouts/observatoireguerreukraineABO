/** Incrustations HTML ancrées au terrain : cartouches des batailles, repli en pastilles quand ils se chevauchent. */
import type { Battle } from "../battles/battles";
import { escapeHtml, fmt } from "../labels";
import type { MarkerHandle, Scene } from "./scene";

/** Point de bataille à l'écran (x, y) et taille de son cartouche (w, h). */
export interface Item { id: string; x: number; y: number; w: number; h: number; priority: number }
export interface Rect { x: number; y: number; w: number; h: number }
export type Slot = "nw" | "w" | "n" | "ne";
/** Cartouche déployé : rectangle à l'écran, et extrémité du trait de rappel relative au point de la bataille. */
export type Placement = { mode: "full"; slot: Slot; rect: Rect; lead: [number, number] } | { mode: "pin" };

/**
 * Places essayées, dans l'ordre : le nord-ouest d'abord (sur ce front, le côté tenu par l'Ukraine est à l'ouest et
 * au nord des batailles), puis ouest, nord, nord-est ; trait de rappel court, puis long. Jamais au sud : le
 * territoire occupé y est, et le cartouche cacherait ce qui se passe derrière la ligne.
 */
const SLOTS: Slot[] = ["nw", "w", "n", "ne"];
const LEADS = [40, 76];

function slotRect(p: { x: number; y: number }, w: number, h: number, s: Slot, L: number): { rect: Rect; lead: [number, number] } {
  const d = L * 0.7; // diagonale
  switch (s) {
    case "nw": return { rect: { x: p.x - d - w, y: p.y - d - h, w, h }, lead: [-d, -d] };
    case "w": return { rect: { x: p.x - L - w, y: p.y - h / 2, w, h }, lead: [-L, 0] };
    case "n": return { rect: { x: p.x - w / 2, y: p.y - L - h, w, h }, lead: [0, -L] };
    case "ne": return { rect: { x: p.x + d, y: p.y - d - h, w, h }, lead: [d, -d] };
  }
}

const hits = (r: Rect, q: { x: number; y: number }, m: number) =>
  q.x >= r.x - m && q.x <= r.x + r.w + m && q.y >= r.y - m && q.y <= r.y + r.h + m;
const overlaps = (a: Rect, b: Rect, m: number) =>
  a.x < b.x + b.w + m && b.x < a.x + a.w + m && a.y < b.y + b.h + m && b.y < a.y + a.h + m;

/**
 * Placement glouton par priorité décroissante. Chaque cartouche est décalé de son point (relié par un trait) vers la
 * première place qui ne couvre ni la ligne de front (`obstacles` : points de la ligne projetés à l'écran), ni le
 * point d'une autre bataille, ni un cartouche déjà posé, et qui tient dans l'écran. Sans place : pastille sur le point.
 */
export function placeCartouches(items: Item[], view?: { w: number; h: number }, obstacles: { x: number; y: number }[] = [],
                                maxFull = Infinity, margin = 6): Map<string, Placement> {
  const out = new Map<string, Placement>();
  const placed: Rect[] = [];
  const leads: { x: number; y: number }[][] = []; // points des traits de rappel déjà posés
  const along = (p: { x: number; y: number }, lead: [number, number]) =>
    Array.from({ length: 13 }, (_, k) => ({ x: p.x + (lead[0] * k) / 12, y: p.y + (lead[1] * k) / 12 }));
  for (const b of [...items].sort((p, q) => q.priority - p.priority)) {
    const off = view && (b.x < 0 || b.y < 0 || b.x > view.w || b.y > view.h);
    let found: Placement = { mode: "pin" };
    if (!off && placed.length < maxFull) {
      search: for (const L of LEADS) {
        for (const slot of SLOTS) {
          const { rect, lead } = slotRect(b, b.w, b.h, slot, L);
          if (view && (rect.x < 0 || rect.y < 0 || rect.x + rect.w > view.w || rect.y + rect.h > view.h)) continue;
          if (placed.some((r) => overlaps(r, rect, margin))) continue;
          if (items.some((o) => hits(rect, o, 8))) continue;
          if (obstacles.some((q) => hits(rect, q, 4))) continue;
          const mine = along(b, lead);
          if (placed.some((r) => mine.some((q) => hits(r, q, 2)))) continue; // mon trait sous un cartouche
          if (leads.some((l) => l.some((q) => hits(rect, q, 2)))) continue; // mon cartouche sur un trait
          found = { mode: "full", slot, rect, lead };
          break search;
        }
      }
    }
    out.set(b.id, found);
    if (found.mode === "full") { placed.push(found.rect); leads.push(along(b, found.lead)); }
  }
  return out;
}

/** Nom court d'une bataille pour le cartouche (« Kostiantynivka–Droujkivka » → tel quel, parenthèses retirées). */
export const shortName = (name: string) => name.replace(/\s*\(.*\)\s*$/, "");

/** Contenu d'un cartouche de bataille : nom, tendance sur 4 semaines colorée selon le camp qui avance, déclarant. */
export function battleCartouche(b: Pick<Battle, "id" | "name" | "tempo_4w">): string {
  const t = b.tempo_4w;
  const side = t == null || t === 0 ? "eq" : t > 0 ? "ru" : "ua";
  const short = t == null ? "rythme inconnu" : t === 0 ? "stable" : `${t > 0 ? "+" : "−"}${fmt(Math.abs(t))} km²/sem.`;
  const trend = t == null || t === 0 ? (t == null ? short : "front stable") : `${short} ${t > 0 ? "avance russe" : "recul russe"}`;
  return `<button type="button" class="tw-cart-full" data-battle="${escapeHtml(b.id)}"
      title="${escapeHtml(trend)} (moyenne sur 4 semaines, DeepStateMap) — entrer dans la bataille">
      <b>${escapeHtml(shortName(b.name))}</b>
      <span><span class="trend ${side}">${escapeHtml(short)}</span> <small>4 sem. · DeepStateMap</small></span></button>
    <button type="button" class="tw-cart-pin ${side}" data-battle="${escapeHtml(b.id)}" aria-label="${escapeHtml(shortName(b.name))} : ${escapeHtml(trend)}" title="${escapeHtml(shortName(b.name))} — ${escapeHtml(trend)}"></button>
    <svg class="tw-cart-lead" width="1" height="1" aria-hidden="true"><line x1="0" y1="0" x2="-28" y2="-28"/></svg>
    <i class="tw-cart-dot" aria-hidden="true"></i>`;
}

/** Bandeau haut et frise basse recouvrent la carte : un cartouche n'y est jamais placé. */
const UI_TOP = 120;
const UI_BOTTOM = 130;
/** Au-delà, l'écran est surchargé : les batailles les moins actives restent en pastille (liste complète au tiroir). */
const MAX_FULL = 4;

/**
 * Cartouches ancrés : création, placement à l'écart de la ligne de front (trait de rappel vers le point de la
 * bataille), repli en pastille faute de place, retrait. `obstacles` : points (lon, lat) de la ligne de front.
 */
export function mountCartouches(scene: Scene, battles: Battle[], onPick: (id: string) => void,
                                obstacles: () => [number, number][] = () => []) {
  const els = new Map<string, { el: HTMLElement; marker: MarkerHandle; b: Battle; size?: { w: number; h: number } }>();
  for (const b of battles) {
    const el = document.createElement("div");
    el.className = "tw-cart pin";
    el.innerHTML = battleCartouche(b);
    el.addEventListener("click", (e) => {
      const t = (e.target as HTMLElement).closest<HTMLElement>("[data-battle]");
      if (t) { e.stopPropagation(); onPick(t.dataset.battle!); }
    });
    els.set(b.id, { el, b, marker: scene.addMarker(el, b.center, "center") });
  }
  let raf = 0;
  const layout = () => {
    raf = 0;
    const items: Item[] = [];
    let view: { w: number; h: number } | undefined;
    for (const [id, e] of els) {
      const p = scene.project(e.b.center);
      if (!p) return;
      const box = e.el.parentElement;
      if (box && !view) view = { w: box.clientWidth, h: box.clientHeight };
      const full = e.el.querySelector<HTMLElement>(".tw-cart-full");
      if (!e.size && full?.offsetWidth) e.size = { w: full.offsetWidth, h: full.offsetHeight };
      items.push({ id, x: p.x, y: p.y - UI_TOP, w: e.size?.w ?? 190, h: e.size?.h ?? 46, priority: Math.abs(e.b.tempo_4w ?? 0) });
    }
    const pts = obstacles().map((ll) => scene.project(ll)).filter((q): q is { x: number; y: number } => !!q)
      .map((q) => ({ x: q.x, y: q.y - UI_TOP }));
    const usable = view && view.h > UI_TOP + UI_BOTTOM ? { w: view.w, h: view.h - UI_TOP - UI_BOTTOM } : undefined;
    for (const [id, how] of placeCartouches(items, usable, pts, MAX_FULL)) {
      const { el } = els.get(id)!;
      el.classList.toggle("pin", how.mode === "pin");
      if (how.mode !== "full") continue;
      const it = items.find((i) => i.id === id)!;
      const full = el.querySelector<HTMLElement>(".tw-cart-full")!;
      full.style.left = `${Math.round(how.rect.x - it.x)}px`;
      full.style.top = `${Math.round(how.rect.y - it.y)}px`;
      el.querySelector("line")?.setAttribute("x2", String(how.lead[0]));
      el.querySelector("line")?.setAttribute("y2", String(how.lead[1]));
    }
  };
  const schedule = () => { if (!raf) raf = requestAnimationFrame(layout); };
  const off = scene.onMove(schedule);
  void scene.ready.then(schedule);
  schedule();
  return {
    remove() {
      cancelAnimationFrame(raf);
      off();
      els.forEach(({ marker }) => marker.remove());
      els.clear();
    },
  };
}
