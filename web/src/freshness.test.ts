import { describe, expect, it } from "vitest";
import { freshness } from "./freshness";

const now = new Date("2026-12-05T12:00:00Z");
describe("freshness", () => {
  it("frais à 47 h", () => expect(freshness("2026-12-03T13:00:00Z", now)).toBe("fresh"));
  it("obsolète à 49 h", () => expect(freshness("2026-12-03T11:00:00Z", now)).toBe("stale"));
  it("never si jamais collecté", () => expect(freshness(null, now)).toBe("never"));
});
