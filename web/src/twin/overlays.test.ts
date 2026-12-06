import { describe, expect, it } from "vitest";
import { battleCartouche, placeCartouches, shortName, type Placement, type Rect } from "./overlays";

const inside = (p: { x: number; y: number }, r: Rect, m = 0) => p.x >= r.x - m && p.x <= r.x + r.w + m && p.y >= r.y - m && p.y <= r.y + r.h + m;
const full = (p: Placement | undefined) => {
  if (!p || p.mode !== "full") throw new Error(`attendu un cartouche déployé, obtenu ${JSON.stringify(p)}`);
  return p;
};

describe("placeCartouches", () => {
  const item = (id: string, x: number, y: number, priority: number) => ({ id, x, y, w: 160, h: 50, priority });
  const view = { w: 1400, h: 900 };
  it("par défaut au nord-ouest du point (côté tenu par l'Ukraine), relié par un trait, sans couvrir le point", () => {
    const p = full(placeCartouches([item("k", 700, 500, 1)], view).get("k"));
    expect(p.slot).toBe("nw");
    expect(p.rect.x + p.rect.w).toBeLessThan(700);
    expect(p.rect.y + p.rect.h).toBeLessThan(500);
    expect(p.lead).toEqual([p.rect.x + p.rect.w - 700, p.rect.y + p.rect.h - 500]); // coin le plus proche du point
  });
  it("évite la ligne de front : si elle traverse la place nord-ouest, le cartouche prend une autre place", () => {
    const nw = full(placeCartouches([item("k", 700, 500, 1)], view).get("k")).rect;
    const line = Array.from({ length: 20 }, (_, i) => ({ x: nw.x + (i * nw.w) / 19, y: nw.y + nw.h / 2 }));
    const p = full(placeCartouches([item("k", 700, 500, 1)], view, line).get("k"));
    expect(p.slot).not.toBe("nw");
    for (const q of line) expect(inside(q, p.rect)).toBe(false);
  });
  it("ne couvre jamais le point d'une autre bataille", () => {
    const r = placeCartouches([item("a", 700, 500, 5), item("b", 640, 440, 1)], view);
    for (const [id, other] of [["a", { x: 640, y: 440 }], ["b", { x: 700, y: 500 }]] as const) {
      const p = r.get(id)!;
      if (p.mode === "full") expect(inside(other, p.rect, 4)).toBe(false);
    }
  });
  it("deux cartouches qui ne trouvent pas de place : le moins prioritaire se replie en pastille", () => {
    // une seule place libre (le nord-ouest) : le reste de l'écran est quadrillé par la ligne de front
    const free = full(placeCartouches([item("x", 700, 500, 1)], view).get("x")).rect;
    const wall = Array.from({ length: 140 * 90 }, (_, i) => ({ x: (i % 140) * 10, y: Math.floor(i / 140) * 10 }))
      .filter((q) => !inside(q, free, 8) && Math.hypot(q.x - 700, q.y - 500) > 12);
    const r = placeCartouches([item("calme", 700, 500, 1), item("actif", 700, 500, 5)], view, wall);
    expect(r.get("actif")!.mode).toBe("full");
    expect(r.get("calme")!.mode).toBe("pin");
  });
  it("cartouches déployés disjoints deux à deux", () => {
    const r = placeCartouches([item("a", 700, 500, 3), item("b", 730, 420, 2), item("c", 760, 560, 1)], view);
    const rects = [...r.values()].filter((p) => p.mode === "full").map((p) => (p as { rect: Rect }).rect);
    for (let i = 0; i < rects.length; i++) {
      for (let j = i + 1; j < rects.length; j++) {
        const [p, q] = [rects[i], rects[j]];
        expect(p.x + p.w <= q.x || q.x + q.w <= p.x || p.y + p.h <= q.y || q.y + q.h <= p.y).toBe(true);
      }
    }
  });
  it("hors de l'écran : pastille ; près du bord, le cartouche reste dans l'écran", () => {
    expect(placeCartouches([item("a", -50, 100, 1)], view).get("a")!.mode).toBe("pin");
    const p = full(placeCartouches([item("a", 60, 400, 1)], view).get("a"));
    expect(p.rect.x).toBeGreaterThanOrEqual(0);
    expect(p.rect.y).toBeGreaterThanOrEqual(0);
  });
  it("aucun trait de rappel ne traverse un autre cartouche", () => {
    // « b » juste sous la place nord-ouest de « a » : son trait vers le nord la traverserait
    const r = placeCartouches([item("a", 700, 300, 5), item("b", 600, 285, 1)], view);
    const a = full(r.get("a"));
    const b = r.get("b")!;
    if (b.mode === "full") {
      for (let k = 0; k <= 20; k++) {
        const q = { x: 600 + (b.lead[0] * k) / 20, y: 285 + (b.lead[1] * k) / 20 };
        expect(inside(q, a.rect)).toBe(false);
      }
      for (let k = 0; k <= 20; k++) expect(inside({ x: 700 + (a.lead[0] * k) / 20, y: 300 + (a.lead[1] * k) / 20 }, b.rect)).toBe(false);
    }
  });
  it("jamais au sud du point (côté territoire occupé sur ce front) : pastille plutôt", () => {
    expect(placeCartouches([item("a", 700, 15, 1)], view).get("a")!.mode).toBe("pin");
  });
  it("au plus `maxFull` cartouches déployés (les plus actifs), les autres en pastille", () => {
    const r = placeCartouches([item("a", 300, 400, 1), item("b", 700, 400, 3), item("c", 1100, 400, 2)], view, [], 2);
    expect([...r].filter(([, p]) => p.mode === "full").map(([id]) => id).sort()).toEqual(["b", "c"]);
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
