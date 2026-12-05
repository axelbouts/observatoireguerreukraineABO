import { describe, expect, it } from "vitest";
import { battleCartouche, placeCartouches, shortName } from "./overlays";

describe("placeCartouches", () => {
  const box = (id: string, x: number, y: number, priority: number) => ({ id, x, y, w: 160, h: 50, priority });
  it("deux cartouches qui se chevauchent : le moins prioritaire se replie en pastille", () => {
    const r = placeCartouches([box("calme", 100, 100, 1), box("actif", 120, 110, 5), box("loin", 600, 400, 0)]);
    expect(r.get("actif")).toBe("full");
    expect(r.get("calme")).toBe("pin");
    expect(r.get("loin")).toBe("full");
  });
  it("hors de l'écran : pastille", () => {
    expect(placeCartouches([box("a", -50, 100, 1)], { w: 800, h: 600 }).get("a")).toBe("pin");
  });
  it("côte à côte sans chevauchement : tous déployés", () => {
    const r = placeCartouches([box("a", 100, 100, 1), box("b", 300, 100, 2)]);
    expect([...r.values()]).toEqual(["full", "full"]);
  });
});

describe("battleCartouche", () => {
  it("nom, tendance colorée selon le camp qui avance, déclarant", () => {
    const html = battleCartouche({ id: "k", name: "Kostiantynivka–Droujkivka", tempo_4w: 5.7 });
    expect(html).toContain("Kostiantynivka–Droujkivka");
    expect(html).toContain("trend ru");
    expect(html).toContain("+5,7 km²/sem. avance russe"); // dans l'infobulle et l'étiquette accessible
    expect(html).toContain("DeepStateMap");
    expect(html.match(/data-battle="k"/g)).toHaveLength(2); // cartouche et pastille cliquables
  });
  it("recul russe en bleu, stable en neutre", () => {
    expect(battleCartouche({ id: "h", name: "H", tempo_4w: -2.8 })).toContain("trend ua");
    expect(battleCartouche({ id: "v", name: "V", tempo_4w: 0 })).toContain("stable");
  });
  it("nom court sans parenthèse", () => expect(shortName("Vovtchansk (nord de Kharkiv)")).toBe("Vovtchansk"));
});
