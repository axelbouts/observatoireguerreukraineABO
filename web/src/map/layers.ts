export type Layer = "occupied" | "contested" | "ua_counteroffensive" | "claimed" | "infiltration" | "occupied_outline" | "osint" | "fires";

export const LAYERS: Layer[] = ["occupied", "contested", "ua_counteroffensive", "claimed", "infiltration", "occupied_outline", "osint", "fires"];

export const LAYER_STYLE: Record<Layer, { label: string; color: string; opacity: number; defaultOn: boolean }> = {
  occupied: { label: "Territoire sous contrôle russe", color: "#c0392b", opacity: 0.45, defaultOn: true },
  contested: { label: "Zone grise / contestée", color: "#9e9e9e", opacity: 0.5, defaultOn: true },
  ua_counteroffensive: { label: "Territoire repris par l'Ukraine (depuis 2022)", color: "#2e86de", opacity: 0.25, defaultOn: false },
  claimed: { label: "Revendications russes non vérifiées (ISW)", color: "#f39c12", opacity: 0.35, defaultOn: false },
  infiltration: { label: "Zones d'infiltration russes évaluées (ISW)", color: "#d35400", opacity: 0.35, defaultOn: false },
  occupied_outline: { label: "Limite du territoire occupé", color: "#ff6b5b", opacity: 1, defaultOn: true },
  osint: { label: "Lieux cités par le fil OSINT (7 jours)", color: "#f1c40f", opacity: 0.8, defaultOn: false },
  fires: { label: "Feux satellite NASA FIRMS (7 jours)", color: "#ff7a1a", opacity: 0.85, defaultOn: false },
};
