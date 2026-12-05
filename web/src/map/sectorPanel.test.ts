import { describe, expect, it } from "vitest";

describe("forcesHtml", () => {
  it("affiche activité, unités et l'avertissement de couverture, en échappant les textes", async () => {
    const { forcesHtml } = await import("./sectorPanel");
    const html = forcesHtml("Pokrovsk", {
      osint_7d: 3, osint_30d: 9, by_tag: { combat: 5 },
      latest: [{ date: "2026-12-05", title: "<b>x</b>", url: "https://a.org", declared_by: "RU", source: "Rybar" }],
      units_cited: [{ name: "47 ОМБр", side: "UA", mentions: 2, last_seen: "2026-12-05", url: "https://a.org/1" }],
      units_manual: [],
    });
    expect(html).toContain("estimation, couverture partielle");
    expect(html).toContain("47 ОМБр");
    expect(html).toContain("selon la Russie");
    expect(html).not.toContain("<b>x</b>");
    expect(forcesHtml("X", undefined)).toBe("");
  });
});
