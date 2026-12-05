import { describe, expect, it, vi } from "vitest";
import { createStore, type TwinState } from "./state";
import { advance, density, mountTimeline, noDataRanges } from "./timeline";

describe("advance", () => {
  it("1 semaine par seconde", () => expect(advance("2026-11-01", "week", 1000, "2026-12-04")).toEqual({ t: "2026-11-08", ended: false }));
  it("1 mois par seconde ≈ 30 jours", () => expect(advance("2026-01-01", "month", 1000, "2026-12-04").t).toBe("2026-01-31"));
  it("pas encore un jour → date inchangée", () => expect(advance("2026-11-01", "week", 50, "2026-12-04").t).toBe("2026-11-01"));
  it("s'arrête à la fin", () => expect(advance("2026-12-01", "month", 1000, "2026-12-04")).toEqual({ t: "2026-12-04", ended: true }));
});

describe("density", () => {
  const days = [
    { date: "2026-01-02", launched: { drones: 10, missiles: 2 } },
    { date: "2026-01-03", launched: { drones: 5, missiles: 0 } },
    { date: "2026-12-31", launched: { drones: 1, missiles: 0 } },
  ];
  it("somme par case et tolère les fichiers absents", () => {
    const d = density(days as never, null, "2026-01-01", "2026-12-31", 2);
    expect(d.strikes).toEqual([17, 1]);
    expect(d.localities).toEqual([0, 0]);
    expect(density(null, null, "2026-01-01", "2026-12-31", 3)).toEqual({ strikes: [0, 0, 0], localities: [0, 0, 0] });
  });
  it("compte les changements de localités hors allers-retours", () => {
    const loc = { weeks: [{ snapshot: "2026-11-29", changes: [{ reverted: false }, { reverted: true }, { reverted: false }] }] };
    expect(density(null, loc as never, "2026-01-01", "2026-12-31", 2).localities).toEqual([0, 2]);
  });
});

describe("noDataRanges", () => {
  it("avant la première image", () =>
    expect(noDataRanges("2022-04-03", "2022-02-24", "2026-12-04")).toEqual([["2022-02-24", "2022-04-02"]]));
  it("aucune image → toute la période", () =>
    expect(noDataRanges(null, "2022-02-24", "2026-12-04")).toEqual([["2022-02-24", "2026-12-04"]]));
  it("images dès le début → rien", () => expect(noDataRanges("2022-02-24", "2022-02-24", "2026-12-04")).toEqual([]));
});

describe("mountTimeline", () => {
  const init: TwinState = { lens: "front", t: "2026-11-01", battle: null, layers: [], cam: null };
  const win = { history: { pushState: vi.fn(), replaceState: vi.fn() }, location: { hash: "" } };
  const mount = () => {
    const el = document.createElement("div");
    const store = createStore(init, win as never);
    const tl = mountTimeline(el, store, { maxT: "2026-12-04", firstFrame: "2022-04-03",
                                         density: { strikes: [1, 2], localities: [0, 1] } });
    return { el, store, tl };
  };
  it("le curseur pilote la date", () => {
    const { el, store } = mount();
    const range = el.querySelector<HTMLInputElement>("input[type=range]")!;
    range.value = String(Number(range.value) - 3);
    range.dispatchEvent(new Event("input"));
    expect(store.get().t).toBe("2026-10-29");
  });
  it("changer de bataille pendant la lecture l'arrête", () => {
    const { el, store } = mount();
    const btn = el.querySelector<HTMLButtonElement>("button.play")!;
    btn.click();
    expect(btn.getAttribute("aria-pressed")).toBe("true");
    store.set({ battle: "kostiantynivka" });
    expect(btn.getAttribute("aria-pressed")).toBe("false");
  });
  it("affiche la date et suit le store", () => {
    const { el, store } = mount();
    store.set({ t: "2026-11-15" });
    expect(el.querySelector(".tl-date")!.textContent).toContain("2026");
    expect(el.querySelector<HTMLInputElement>("input[type=range]")!.value).toBe(String(daysBetween("2022-02-24", "2026-11-15")));
  });
});

function daysBetween(a: string, b: string) {
  return Math.round((Date.parse(b) - Date.parse(a)) / 86_400_000);
}
