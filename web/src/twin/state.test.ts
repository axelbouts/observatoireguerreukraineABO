import { describe, expect, it, vi } from "vitest";
import { createStore, isTwinHash, parseHash, toHash, type TwinState } from "./state";

const ctx = { minT: "2022-02-24", maxT: "2026-12-04", battles: ["kostiantynivka", "pokrovsk"] };
const full: TwinState = {
  lens: "front", t: "2026-11-30", battle: "kostiantynivka", layers: ["isw", "osint"],
  cam: { lon: 37.6812, lat: 48.5301, zoom: 10.5, pitch: 60, bearing: -12 },
};

describe("parseHash / toHash", () => {
  it("aller-retour", () => expect(parseHash(toHash(full), ctx)).toEqual(full));
  it("hash vide → valeurs par défaut", () =>
    expect(parseHash("", ctx)).toEqual({ lens: "front", t: "2026-12-04", battle: null, layers: [], cam: null }));
  it("date hors bornes ou mal formée", () => {
    expect(parseHash("#t=2019-01-01", ctx).t).toBe("2022-02-24");
    expect(parseHash("#t=2030-01-01", ctx).t).toBe("2026-12-04");
    expect(parseHash("#t=abc", ctx).t).toBe("2026-12-04");
    expect(parseHash("#t=2026-02-30", ctx).t).toBe("2026-12-04");
  });
  it("lentille inconnue ou non construite → front", () => {
    expect(parseHash("#lens=zzz", ctx).lens).toBe("front");
    expect(parseHash("#lens=aide", ctx).lens).toBe("front");
  });
  it("bataille inconnue → null, caméra tronquée → null", () => {
    const s = parseHash("#battle=nope&cam=1,2", ctx);
    expect(s.battle).toBeNull();
    expect(s.cam).toBeNull();
    expect(parseHash("#cam=a,b,c,d,e", ctx).cam).toBeNull();
  });
  it("caméra arrondie", () => {
    const h = toHash({ ...full, cam: { lon: 37.681234, lat: 48.530149, zoom: 10.4567, pitch: 59.6, bearing: -12.4 } });
    expect(h).toContain("cam=37.6812,48.5301,10.46,60,-12");
  });
  it("isTwinHash distingue les anciennes pages", () => {
    expect(isTwinHash("")).toBe(true);
    expect(isTwinHash("#")).toBe(true);
    expect(isTwinHash("#lens=front&t=2026-11-30")).toBe(true);
    expect(isTwinHash("#/pertes")).toBe(false);
    expect(isTwinHash("#/accueil")).toBe(true);
  });
});

describe("createStore", () => {
  const fakeWin = () => ({ history: { pushState: vi.fn(), replaceState: vi.fn() }, location: { hash: "" } });
  it("notifie (s, prev) et se désabonne", () => {
    const w = fakeWin();
    const st = createStore(full, w as never);
    const fn = vi.fn();
    const off = st.subscribe(fn);
    st.set({ battle: null });
    expect(fn).toHaveBeenCalledWith({ ...full, battle: null }, full);
    expect(w.history.pushState).toHaveBeenCalledOnce();
    off();
    st.set({ battle: "pokrovsk" });
    expect(fn).toHaveBeenCalledOnce();
  });
  it("replace utilise replaceState", () => {
    const w = fakeWin();
    const st = createStore(full, w as never);
    st.set({ t: "2026-11-01" }, { replace: true });
    expect(w.history.replaceState).toHaveBeenCalledWith(null, "", toHash({ ...full, t: "2026-11-01" }));
    expect(w.history.pushState).not.toHaveBeenCalled();
  });
  it("set sans changement ne notifie pas", () => {
    const st = createStore(full, fakeWin() as never);
    const fn = vi.fn();
    st.subscribe(fn);
    st.set({ t: full.t });
    expect(fn).not.toHaveBeenCalled();
  });
});
