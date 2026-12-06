import { describe, expect, it } from "vitest";
import { ARROW_BEFORE, ARROW_LAYERS, arrowBearing, arrowDay, arrowFeatures, arrowTip, legendSlot, type ArrowFile } from "./attacks";

const FILE: ArrowFile = {
  date: "2026-12-04", source: { name: "DeepStateMap", url: "https://deepstatemap.live" }, declared_by: "independent",
  arrows: [{ lon: 37.6, lat: 48.5, icon: 12, bearing: 270, toward: "ukrainian_held" },
           { lon: 37.7, lat: 48.6, icon: 4, bearing: 90, toward: "occupied" }],
};

describe("arrowBearing (convention des icônes DeepState arrow_N)", () => {
  it("pas de 22,5° dans le sens horaire, arrow_16 au nord", () => {
    expect(arrowBearing(4)).toBe(90);
    expect(arrowBearing(8)).toBe(180);
    expect(arrowBearing(12)).toBe(270);
    expect(arrowBearing(16)).toBe(0);
    expect(arrowBearing(1)).toBe(22.5);
    expect(arrowBearing(15)).toBe(337.5);
  });
  it("icône inconnue : null", () => {
    expect(arrowBearing(0)).toBeNull();
    expect(arrowBearing(17)).toBeNull();
    expect(arrowBearing(2.5)).toBeNull();
  });
});

describe("arrowDay", () => {
  const days = ["2026-11-27", "2026-11-30", "2026-12-04", "2026-12-05"];
  const frames = ["2026-11-27", "2026-12-04"];
  it("suit l'image du front affichée, pas le dernier jour disponible", () => {
    expect(arrowDay(days, frames, "2026-12-02")).toBe("2026-11-27");
    expect(arrowDay(days, frames, "2026-12-06")).toBe("2026-12-04");
  });
  it("rien avant la première image ; repli sur les jours sans index d'images", () => {
    expect(arrowDay(days, frames, "2026-11-01")).toBeNull();
    expect(arrowDay(days, [], "2026-12-01")).toBe("2026-11-30");
  });
});

describe("arrowFeatures et couche", () => {
  it("rotation = cap de l'icône, alignée sur la carte", () => {
    const fc = arrowFeatures(FILE);
    expect(fc.features.map((f) => f.properties!.rotate)).toEqual([270, 90]);
    expect(fc.features[0].geometry).toEqual({ type: "Point", coordinates: [37.6, 48.5] });
    expect(arrowFeatures(null).features).toEqual([]);
    const layout = ARROW_LAYERS[0].layout as Record<string, unknown>;
    expect(layout["icon-rotate"]).toEqual(["get", "rotate"]);
    expect(layout["icon-rotation-alignment"]).toBe("map");
    expect(ARROW_BEFORE).toBe("lbl-places-abroad");
  });
  it("infobulle et légende nomment la source et le déclarant", () => {
    const text = (html: string) => { const d = document.createElement("div"); d.innerHTML = html; return d.textContent ?? ""; };
    expect(text(arrowTip(FILE, "ukrainian_held"))).toContain("Direction d'attaque russe (DeepStateMap)");
    expect(arrowTip(FILE, "ukrainian_held")).toContain("source indépendante");
    expect(arrowTip(FILE, "occupied")).toContain("territoire occupé");
    expect(legendSlot(FILE)).toContain("2 flèches");
    expect(legendSlot(null)).toContain("Pas de flèches");
  });
});
