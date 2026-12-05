import type { Meta } from "./data";

export interface View { (el: HTMLElement, meta: Meta): Promise<void> | void }

export interface Route { path: string; label: string; view?: () => Promise<View> }

export const ROUTES: Route[] = [
  { path: "synthese", label: "Synthèse", view: async () => (await import("./home/homeView")).homeView },
  { path: "carte", label: "Carte", view: async () => (await import("./map/mapView")).mapView },
  { path: "batailles", label: "Batailles", view: async () => (await import("./battles/battlesView")).battlesView },
  { path: "frappes", label: "Frappes", view: async () => (await import("./strikes/strikesView")).strikesView },
  { path: "osint", label: "Fil OSINT", view: async () => (await import("./osint/osintView")).osintView },
  { path: "pertes", label: "Pertes", view: async () => (await import("./losses/lossesView")).lossesView },
  { path: "geopolitique", label: "Géopolitique", view: async () => (await import("./geopolitics/geoView")).geoView },
  { path: "hybride", label: "Guerre hybride", view: async () => (await import("./hybrid/hybridView")).hybridView },
  { path: "drones", label: "Drones", view: async () => (await import("./drones/dronesView")).dronesView },
];

export function currentRoute(hash: string): Route {
  const path = hash.replace(/^#\/?/, "").split("?")[0];
  return ROUTES.find((r) => r.path === path && r.view) ?? ROUTES[0];
}
