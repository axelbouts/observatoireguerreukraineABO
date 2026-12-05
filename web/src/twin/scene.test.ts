import { describe, expect, it } from "vitest";
import { sceneMode } from "./scene";

describe("sceneMode", () => {
  it("sans WebGL2 → 2d", () => expect(sceneMode(false)).toBe("2d"));
  it("forcé en 2d", () => expect(sceneMode(true, "2d")).toBe("2d"));
  it("par défaut 3d", () => expect(sceneMode(true)).toBe("3d"));
  it("valeur forcée inconnue ignorée", () => expect(sceneMode(true, "xyz")).toBe("3d"));
});
