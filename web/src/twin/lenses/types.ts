import type { Meta } from "../../data";
import type { FrameCache } from "../frames";
import type { Scene } from "../scene";
import type { LensId, Store, TwinState } from "../state";

export interface LensContext { scene: Scene; store: Store; frames: FrameCache; panel: HTMLElement; meta: Meta }

export interface Lens {
  id: LensId | "bataille";
  label: string;
  activate(ctx: LensContext): Promise<void>;
  update(s: TwinState, prev: TwinState): Promise<void>;
  deactivate(): void;
}

/** Objet affichable dont le survol donne une infobulle (voir scene.ts). */
export interface Tip { tooltip?: string }
