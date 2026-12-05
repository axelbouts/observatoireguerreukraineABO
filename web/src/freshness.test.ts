import { describe, expect, it } from "vitest";
import { dataFreshness, freshness } from "./freshness";

const now = new Date("2026-12-05T12:00:00Z");
describe("freshness", () => {
  it("frais à 47 h", () => expect(freshness("2026-12-03T13:00:00Z", now)).toBe("fresh"));
  it("obsolète à 49 h", () => expect(freshness("2026-12-03T11:00:00Z", now)).toBe("stale"));
  it("never si jamais collecté", () => expect(freshness(null, now)).toBe("never"));
});

describe("dataFreshness : la date de la donnée prime sur la date de collecte", () => {
  it("collecte fraîche mais donnée vieille de 4 jours -> obsolète", () =>
    expect(dataFreshness({ last_success: "2026-12-05T05:00:00Z", data_date: "2026-12-01" }, now)).toBe("stale"));
  it("donnée de la veille -> fraîche", () =>
    expect(dataFreshness({ last_success: "2026-12-05T05:00:00Z", data_date: "2026-12-04" }, now)).toBe("fresh"));
  it("sans data_date, on retombe sur la date de collecte", () =>
    expect(dataFreshness({ last_success: "2026-12-05T05:00:00Z" }, now)).toBe("fresh"));
});
