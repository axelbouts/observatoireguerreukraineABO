/** Incrustations HTML ancrées au terrain : cartouches des batailles, repli en pastilles quand ils se chevauchent. */
import type { Battle } from "../battles/battles";
import { escapeHtml, fmt } from "../labels";
import type { MarkerHandle, Scene } from "./scene";

export interface Box { id: string; x: number; y: number; w: number; h: number; priority: number }

const overlap = (a: Box, b: Box, m: number) =>
  Math.abs(a.x - b.x) * 2 < a.w + b.w + 2 * m && Math.abs(a.y - a.h / 2 - (b.y - b.h / 2)) * 2 < a.h + b.h + 2 * m;

/**
 * Placement glouton par priorité décroissante : un cartouche (ancré par le bas, centré en x) qui chevaucherait
 * un cartouche déjà déployé se replie en pastille. Hors de l'écran : pastille aussi (sans effet visible).
 */
export function placeCartouches(items: Box[], view?: { w: number; h: number }, margin = 6): Map<string, "full" | "pin"> {
  const out = new Map<string, "full" | "pin">();
  const placed: Box[] = [];
  for (const b of [...items].sort((p, q) => q.priority - p.priority)) {
    const off = view && (b.x < 0 || b.y < 0 || b.x > view.w || b.y > view.h);
    if (off || placed.some((p) => overlap(p, b, margin))) out.set(b.id, "pin");
    else { out.set(b.id, "full"); placed.push(b); }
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
    <i class="tw-cart-stem" aria-hidden="true"></i>`;
}

/** Cartouches ancrés : création, repli selon la caméra, retrait. */
export function mountCartouches(scene: Scene, battles: Battle[], onPick: (id: string) => void) {
  const els = new Map<string, { el: HTMLElement; marker: MarkerHandle; b: Battle }>();
  for (const b of battles) {
    const el = document.createElement("div");
    el.className = "tw-cart";
    el.innerHTML = battleCartouche(b);
    el.addEventListener("click", (e) => {
      const t = (e.target as HTMLElement).closest<HTMLElement>("[data-battle]");
      if (t) { e.stopPropagation(); onPick(t.dataset.battle!); }
    });
    els.set(b.id, { el, b, marker: scene.addMarker(el, b.center) });
  }
  let raf = 0;
  const layout = () => {
    raf = 0;
    const boxes: Box[] = [];
    for (const [id, { el, b }] of els) {
      const p = scene.project(b.center);
      if (!p) return;
      const full = el.querySelector<HTMLElement>(".tw-cart-full");
      boxes.push({ id, x: p.x, y: p.y - 14, w: full?.offsetWidth || 180, h: full?.offsetHeight || 56,
                   priority: Math.abs(b.tempo_4w ?? 0) });
    }
    for (const [id, how] of placeCartouches(boxes)) els.get(id)!.el.classList.toggle("pin", how === "pin");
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
