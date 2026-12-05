import { describe, expect, it } from "vitest";
import { byIntensity, lastChange, tempoLabel, type Battle } from "./battles";

describe("batailles", () => {
  it("dernier changement de contrôle", () => {
    expect(lastChange({ name: "A", lon: 0, lat: 0, status: "occupée", history: [
      { since: "2025-01-01", status: "ukrainienne" }, { since: "2025-06-01", status: "contestée" }, { since: "2025-09-01", status: "occupée" }] }))
      .toEqual({ since: "2025-09-01", from: "contestée", to: "occupée" });
    expect(lastChange({ name: "B", lon: 0, lat: 0, status: "ukrainienne", history: [{ since: "2025-01-01", status: "ukrainienne" }] })).toBeNull();
  });
  it("tri par intensité et libellé du rythme", () => {
    const b = (id: string, t: number | null) => ({ id, tempo_4w: t }) as Battle;
    expect(byIntensity([b("a", 1), b("b", -5), b("c", null)]).map((x) => x.id)).toEqual(["b", "a", "c"]);
    expect(tempoLabel(5.7)).toContain("avance russe");
    expect(tempoLabel(-2.8)).toContain("recul russe");
    expect(tempoLabel(0)).toBe("stable");
  });
});
