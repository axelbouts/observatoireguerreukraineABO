import { describe, expect, it } from "vitest";
import { colorFor, pathOf, projector, totalsByOblast, type AlertsFile } from "./regions";

const f: AlertsFile = {
  source: { name: "x", url: "https://x" }, declared_by: "UA", updated: "2026-12-05", since: "2026-11-01",
  weapons: ["drone", "bombe guidée"],
  days: {
    "2026-11-01": { "UA-63": { drone: 5 } },
    "2026-12-04": { "UA-63": { drone: 2, "bombe guidée": 1 }, "UA-23": { "bombe guidée": 4 } },
    "2026-12-05": { "UA-32": { drone: 3 } },
  },
};

describe("totalsByOblast", () => {
  it("somme sur la fenêtre et filtre par arme", () => {
    expect(totalsByOblast(f, 7, null).totals).toEqual({ "UA-63": 3, "UA-23": 4, "UA-32": 3 });
    expect(totalsByOblast(f, 7, "bombe guidée").totals).toEqual({ "UA-63": 1, "UA-23": 4 });
    expect(totalsByOblast(f, 90, "drone").totals["UA-63"]).toBe(7);
  });
  it("borne le début à la première donnée disponible", () => {
    expect(totalsByOblast(f, 90, null).from).toBe("2026-11-01");
    expect(totalsByOblast(f, 2, null)).toMatchObject({ from: "2026-12-04", to: "2026-12-05" });
  });
});

describe("carte", () => {
  it("projette Kyiv dans le cadre et génère un chemin fermé", () => {
    const p = projector(600);
    const [x, y] = p.xy(30.52, 50.45);
    expect(x).toBeGreaterThan(0); expect(x).toBeLessThan(600); expect(y).toBeGreaterThan(0); expect(y).toBeLessThan(p.height);
    expect(pathOf({ type: "Polygon", coordinates: [[[30, 50], [31, 50], [31, 51], [30, 50]]] }, p.xy)).toMatch(/^M.*Z$/);
  });
  it("colore zéro en neutre", () => {
    expect(colorFor(0, 10)).toBe("#1d232b");
    expect(colorFor(10, 10)).toBe("rgb(229,70,55)");
  });
});
