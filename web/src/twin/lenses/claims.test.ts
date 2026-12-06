import { describe, expect, it } from "vitest";
import { OPTIONAL_LAYERS } from "../toggles";
import {
  claimFeatures, claimsAt, claimsBlock, claimStats, claimTip, lagText, legendSlot, median, type Claim, type ClaimsFile,
} from "./claims";

const claim = (p: Partial<Claim>): Claim => ({
  date: "2026-12-01", name_ru: "Петровское", oblast: "UA-14", oblast_fr: "Donetsk", group: "Центр",
  posts: [{ date: "2026-12-01", post_id: 1, url: "https://t.me/mod_russia/1" }], n_posts: 1, status: "confirmee", reason: null,
  match: { id: 1, name: "Петрівське", name_en: "Petrivske", lat: 48.4, lon: 37.3, method: "exact", front_km: 2 },
  sector: "Pokrovsk", battle: "pokrovsk", status_on_claim: "contestée", status_now: "occupée",
  lag_days: 5, lag_precision_days: 1, map_date: "2026-12-06", ...p,
});

const FILE: ClaimsFile = {
  source: { name: "MoD", url: "https://t.me/mod_russia" }, map_source: { name: "DeepStateMap", url: "https://deepstatemap.live" },
  updated: "2026-12-06", since: "2025-01-01", latest_map: "2026-12-05", window_days: 30,
  claims: [
    claim({}),
    claim({ date: "2026-11-20", name_ru: "Юрьевка", status: "occupee_avant", lag_days: -12, lag_precision_days: 7, match: { id: 2, name: "Юр'ївка", name_en: "Yurivka", lat: 48.3, lon: 37.2, method: "exact", front_km: 0 } }),
    claim({ date: "2026-10-01", name_ru: "Сосновый Бор", status: "non_confirmee", lag_days: null, battle: "kupiansk", sector: "Koupiansk",
            match: { id: 3, name: "Соснове", name_en: "Sosnove", lat: 49.6, lon: 37.6, method: "approx", front_km: 9 } }),
    claim({ date: "2026-09-01", name_ru: "Неизвестное", status: "non_localisee", match: null, reason: "nom absent du répertoire", battle: null, lag_days: null }),
    claim({ date: "2026-12-05", name_ru: "Новое", status: "en_attente", lag_days: null }),
  ],
};

describe("claimsAt et claimStats", () => {
  it("filtre par date de frise et bataille, du plus récent au plus ancien", () => {
    expect(claimsAt(FILE, "2026-11-30").map((c) => c.name_ru)).toEqual(["Юрьевка", "Сосновый Бор", "Неизвестное"]);
    expect(claimsAt(FILE, "2026-12-06", { battle: "kupiansk" }).map((c) => c.name_ru)).toEqual(["Сосновый Бор"]);
    expect(claimsAt(FILE, "2026-12-06", { from: "2026-11-25" })).toHaveLength(2);
    expect(claimsAt(null, "2026-12-06")).toEqual([]);
  });
  it("% confirmées hors revendications récentes et non localisées ; délai médian signé", () => {
    const s = claimStats(FILE.claims);
    expect(s).toMatchObject({ claims: 5, evaluated: 3, confirmed: 2, pct: 66.7, nonConfirmed: 1, pending: 1, unmatched: 1 });
    expect(s.medianLag).toBe(-3.5);
    expect(median([3, 1, 2])).toBe(2);
    expect(median([])).toBeNull();
  });
  it("délai en clair, avec la précision de l'instantané", () => {
    expect(lagText({ lag_days: -12, lag_precision_days: 7 })).toBe("carte en avance de 12 j (± 7 j)");
    expect(lagText({ lag_days: 5, lag_precision_days: 1 })).toBe("carte +5 j");
    expect(lagText({ lag_days: 0, lag_precision_days: null })).toBe("carte le même jour");
    expect(lagText({ lag_days: null, lag_precision_days: null })).toBe("");
  });
});

describe("tiroir", () => {
  const text = (html: string) => { const d = document.createElement("div"); d.innerHTML = html; return d; };
  it("vue d'ensemble : chiffres, déclarant, source de la carte, lien vers le message, table par bataille", () => {
    const d = text(claimsBlock(FILE, "2026-12-06", null, { pokrovsk: "Pokrovsk", kupiansk: "Koupiansk" }));
    expect(d.textContent).toContain("Revendications russes vs carte");
    expect(d.textContent).toContain("déclaré par la Russie (MoD)");
    expect(d.textContent).toContain("carte : DeepStateMap");
    expect(d.querySelectorAll(".tw-rc-list li")).toHaveLength(5);
    expect(d.querySelector(".tw-rc-list a")!.getAttribute("href")).toBe("https://t.me/mod_russia/1");
    expect(d.querySelector(".tw-rc-battles")!.textContent).toContain("Koupiansk");
    expect(d.querySelector(".tw-rc-unconf")!.textContent).toContain("non confirmée par la carte");
    expect(d.textContent).toContain("nom absent du répertoire");
  });
  it("mode bataille : seulement la zone ; message si rien", () => {
    const d = text(claimsBlock(FILE, "2026-12-06", "kupiansk"));
    expect(d.querySelectorAll(".tw-rc-list li")).toHaveLength(1);
    expect(d.querySelector(".tw-rc-battles")).toBeNull();
    expect(text(claimsBlock(FILE, "2026-12-06", "lyman")).textContent).toContain("Aucune revendication de prise dans cette zone");
    expect(text(claimsBlock(null, "2026-12-06", null)).textContent).toContain("Données indisponibles");
  });
});

describe("couche claims", () => {
  it("déclarée dans les couches facultatives, désactivée par défaut", () => {
    expect(OPTIONAL_LAYERS.map((l) => l.id)).toContain("claims");
  });
  it("points des localités localisées des 90 derniers jours, colorés par statut", () => {
    const fc = claimFeatures(FILE, "2026-12-06");
    expect(fc.features.map((f) => f.properties!.status)).toEqual(["en_attente", "confirmee", "occupee_avant", "non_confirmee"]);
    expect(fc.features).toHaveLength(4); // non localisée exclue
    expect(fc.features[0].geometry).toEqual({ type: "Point", coordinates: [37.3, 48.4] });
    expect(claimFeatures(FILE, "2026-12-06", "kupiansk").features).toHaveLength(1);
    expect(legendSlot(fc)).toContain("4 localités revendiquées");
    expect(claimTip({ name: "Petrivske", status: "confirmee", date: "2026-12-01", lag: "carte +5 j" })).toContain("déclaré par la Russie (MoD)");
  });
});
