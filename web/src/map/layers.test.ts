import { expect, it } from "vitest";
import { LAYERS, LAYER_STYLE } from "./layers";

it("chaque couche a un libellé et une couleur", () => {
  expect(LAYERS).toEqual(["occupied", "contested", "ua_counteroffensive", "claimed", "infiltration", "occupied_outline", "osint", "fires"]);
  for (const l of LAYERS) {
    expect(LAYER_STYLE[l].label.length).toBeGreaterThan(3);
    expect(LAYER_STYLE[l].color).toMatch(/^#[0-9a-f]{6}$/i);
  }
  expect(LAYER_STYLE.occupied.label).toBe("Territoire sous contrôle russe");
  expect(LAYER_STYLE.claimed.label).toBe("Revendications russes non vérifiées (ISW)");
});
