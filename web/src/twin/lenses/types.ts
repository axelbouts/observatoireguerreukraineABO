import type { Meta } from "../../data";
import type { FrameCache } from "../frames";
import type { Scene } from "../scene";
import type { LensId, Store, TwinState } from "../state";

/** Éléments de l'interface que les lentilles remplissent (la coquille les dispose). */
export interface LensUi {
  /** Contenu du tiroir « Détails ». */
  drawer: HTMLElement;
  /** Blocs des couches optionnelles, sous le contenu du tiroir et sous la légende (non réécrits par les lentilles). */
  drawerExtra: HTMLElement;
  legendExtra: HTMLElement;
  /** Trois chiffres clés du bandeau haut (HTML, chacun avec son déclarant). */
  setKpis(html: string): void;
  /** Légende compacte en bas à gauche. */
  setLegend(html: string): void;
  /** Cartouche à position fixe à droite sous le bandeau (chiffres d'une bataille) ; null pour le retirer. */
  setCard(html: string | null): void;
  /** Titre contextuel du bandeau (« Front », nom de la bataille) et bouton de retour éventuel. */
  setTitle(title: string, back?: boolean): void;
  /** Infobulle près du pointeur (null pour la cacher). */
  tip(html: string | null, at?: { x: number; y: number }): void;
  openDrawer(open?: boolean): void;
  /** Emplacement persistant d'une couche facultative : sous sa case dans la légende, ou bloc du tiroir « Détails ». */
  slot(id: string, where: "legend" | "drawer"): HTMLElement;
}

export interface LensContext { scene: Scene; store: Store; frames: FrameCache; ui: LensUi; meta: Meta }

export interface Lens {
  id: LensId | "bataille" | "couche" | "fortifications";
  label: string;
  activate(ctx: LensContext): Promise<void>;
  update(s: TwinState, prev: TwinState): Promise<void>;
  deactivate(): void;
}
