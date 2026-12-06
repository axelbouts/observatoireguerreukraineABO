/**
 * Couches facultatives de la scène, activées par l'adresse (`layers=attaques,logistique`) et par des cases à cocher
 * dans la légende. Chaque couche a un emplacement sous sa case (légende propre, remplie par sa lentille).
 */
import { escapeHtml } from "../labels";
import type { Store, TwinState } from "./state";
import "./toggles.css";

export interface OptionalLayer { id: string; label: string; title?: string }

/** Ordre d'affichage dans la légende ; une lentille réagit à la présence de son id dans `state.layers`. */
export const OPTIONAL_LAYERS: OptionalLayer[] = [
  { id: "attaques", label: "Directions d'attaque", title: "Flèches DeepStateMap (source indépendante)" },
  { id: "logistique", label: "Frappes sur la logistique", title: "Frappes et feux signalés par des sources attribuées" },
  { id: "unites-ru", label: "Unités russes (DeepStateMap)",
    title: "Position indicative publiée par DeepStateMap (source indépendante), pas une position précise" },
  { id: "claims", label: "Prises revendiquées (MoD russe)",
    title: "Localités dont le ministère russe de la Défense revendique la prise, colorées selon la carte DeepStateMap" },
];

export const isOn = (s: Pick<TwinState, "layers">, id: string) => s.layers.includes(id);

/** Liste des couches après bascule de `id` (ordre de OPTIONAL_LAYERS, ids inconnus conservés). */
export function toggleLayer(layers: string[], id: string, on: boolean, defs: OptionalLayer[] = OPTIONAL_LAYERS): string[] {
  const set = new Set(layers);
  if (on) set.add(id); else set.delete(id);
  const known = defs.map((d) => d.id);
  return [...known.filter((k) => set.has(k)), ...[...set].filter((k) => !known.includes(k))];
}

export function mountToggles(el: HTMLElement, store: Store, defs: OptionalLayer[] = OPTIONAL_LAYERS): () => void {
  el.innerHTML = `<p class="tw-layers-title">Couches</p>${defs.map((d) => `
    <div class="tw-layer" data-layer="${escapeHtml(d.id)}">
      <label${d.title ? ` title="${escapeHtml(d.title)}"` : ""}><input type="checkbox" data-toggle="${escapeHtml(d.id)}"> ${escapeHtml(d.label)}</label>
      <div class="tw-slot" data-slot="${escapeHtml(d.id)}"></div>
    </div>`).join("")}`;
  const sync = (s: TwinState) => {
    el.querySelectorAll<HTMLInputElement>("input[data-toggle]").forEach((i) => {
      i.checked = isOn(s, i.dataset.toggle!);
      i.closest(".tw-layer")?.classList.toggle("on", i.checked);
    });
  };
  const onChange = (e: Event) => {
    const i = e.target as HTMLInputElement;
    if (!i.dataset.toggle) return;
    store.set({ layers: toggleLayer(store.get().layers, i.dataset.toggle, i.checked, defs) });
  };
  el.addEventListener("change", onChange);
  sync(store.get());
  const off = store.subscribe((s) => sync(s));
  return () => { off(); el.removeEventListener("change", onChange); };
}
