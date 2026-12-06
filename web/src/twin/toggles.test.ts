import { describe, expect, it } from "vitest";
import { createStore, type TwinState } from "./state";
import { mountToggles, toggleLayer } from "./toggles";

describe("toggleLayer", () => {
  it("ordre stable, ids inconnus conservés", () => {
    expect(toggleLayer([], "logistique", true)).toEqual(["logistique"]);
    expect(toggleLayer(["logistique"], "attaques", true)).toEqual(["attaques", "logistique"]);
    expect(toggleLayer(["attaques", "autre"], "attaques", false)).toEqual(["autre"]);
    expect(toggleLayer(["autre"], "attaques", true)).toEqual(["attaques", "autre"]);
  });
});

describe("mountToggles", () => {
  it("cases à cocher reliées à l'adresse (layers=)", () => {
    const hist: string[] = [];
    const win = { history: { pushState: (_: unknown, __: string, h: string) => hist.push(h), replaceState: () => {} }, location: {} };
    const s: TwinState = { lens: "front", t: "2026-12-04", battle: null, layers: ["logistique"], cam: null };
    const store = createStore(s, win as never);
    const el = document.createElement("div");
    mountToggles(el, store);
    const box = (id: string) => el.querySelector<HTMLInputElement>(`input[data-toggle=${id}]`)!;
    expect(box("logistique").checked).toBe(true);
    expect(box("attaques").checked).toBe(false);
    box("attaques").checked = true;
    box("attaques").dispatchEvent(new Event("change", { bubbles: true }));
    expect(store.get().layers).toEqual(["attaques", "logistique"]);
    expect(hist.at(-1)).toContain("layers=attaques,logistique");
    store.set({ layers: [] });
    expect(box("logistique").checked).toBe(false);
    expect(el.querySelector("[data-slot=attaques]")).not.toBeNull();
  });
});
