import { describe, expect, it, vi } from "vitest";
import { createFrameCache, frameAt } from "./frames";

const dates = ["2022-04-03", "2022-04-10", "2026-11-29"];

describe("frameAt", () => {
  it("avant la première image → null", () => expect(frameAt(dates, "2022-03-01")).toBeNull());
  it("entre deux images → la précédente", () => expect(frameAt(dates, "2022-04-09")).toBe("2022-04-03"));
  it("date exacte", () => expect(frameAt(dates, "2022-04-10")).toBe("2022-04-10"));
  it("après la dernière → la dernière", () => expect(frameAt(dates, "2026-12-04")).toBe("2026-11-29"));
  it("liste vide → null", () => expect(frameAt([], "2026-12-04")).toBeNull());
});

describe("createFrameCache", () => {
  it("charge une seule fois chaque fichier", async () => {
    const load = vi.fn(async (p: string) => ({ path: p }));
    const c = createFrameCache(load as never);
    await Promise.all([c.overview("2026-11-29"), c.overview("2026-11-29")]);
    expect(load).toHaveBeenCalledTimes(1);
    expect(load).toHaveBeenCalledWith("front/frames/w/2026-11-29.json");
  });
  it("index absent → null, bataille inconnue → null, sans exception", async () => {
    const load = vi.fn(async () => null);
    const c = createFrameCache(load as never);
    expect(await c.index()).toBeNull();
    expect(await c.battle("kostiantynivka")).toBeNull();
  });
  it("bataille lue via le chemin de l'index", async () => {
    const load = vi.fn(async (p: string) =>
      p === "front/frames/index.json" ? { dates, battles: { k: { file: "front/frames/b/k.json", bytes: 1 } } } : { id: "k" });
    const c = createFrameCache(load as never);
    expect(await c.battle("k")).toEqual({ id: "k" });
    expect(load).toHaveBeenCalledWith("front/frames/b/k.json");
  });
  it("une erreur réseau donne null et n'est pas mise en cache", async () => {
    const load = vi.fn().mockRejectedValueOnce(new Error("HTTP 500")).mockResolvedValueOnce({ date: "x" });
    const c = createFrameCache(load as never);
    expect(await c.overview("2026-11-29")).toBeNull();
    expect(await c.overview("2026-11-29")).toEqual({ date: "x" });
  });
});
