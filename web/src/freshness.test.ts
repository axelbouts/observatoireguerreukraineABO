import { describe, expect, it } from "vitest";
import { dataFreshness, freshness, freshnessIssues } from "./freshness";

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

describe("freshnessIssues : cadence attendue propre à chaque source", () => {
  const now = new Date("2026-12-06T12:00:00Z");
  const ok = (data_date: string) => ({ status: "ok", last_success: "2026-12-06T05:00:00Z", data_date });
  it("une source mensuelle (Kiel) à 4 jours n'est pas signalée", () =>
    expect(freshnessIssues({ collectors: { aid_kiel: ok("2026-12-02") } }, now)).toEqual([]));
  it("une source quotidienne à 4 jours est signalée", () =>
    expect(freshnessIssues({ collectors: { strikes_airforce: ok("2026-12-02") } }, now)).toHaveLength(1));
  it("ISW figée depuis septembre reste signalée", () =>
    expect(freshnessIssues({ collectors: { front_isw: ok("2026-09-29") } }, now)).toHaveLength(1));
});
