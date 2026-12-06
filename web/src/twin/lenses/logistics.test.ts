import { describe, expect, it } from "vitest";
import { countsByType, drawerBlock, eventTip, logisticsFeatures, recentEvents, type LogisticsEvent, type LogisticsFile } from "./logistics";

const ev = (id: string, date: string, type: string, declared_by = "UA", fire = false): LogisticsEvent => ({
  id, date, lon: 39.4, lat: 47.1, place: "Azov", precision: "ville ou localité citée par la source", type, title: `t${id}`,
  source: { name: "État-major ukrainien", url: `https://t.me/GeneralStaffZSU/${id}` }, declared_by, origin: "ru_oil",
  fire: fire ? { frp: 120, lat: 47.1, lon: 39.4, km: 1.2, date } : null,
});
const EVENTS = [ev("a", "2026-11-05", "raffinerie"), ev("b", "2026-11-06", "raffinerie", "UA", true),
                ev("c", "2026-12-04", "depot_carburant"), ev("d", "2026-12-05", "pont", "RU"), ev("e", "2026-12-06", "pont")];
const TYPES = { raffinerie: "Raffinerie", depot_carburant: "Dépôt de carburant", pont: "Pont" };
const FILE: LogisticsFile = { updated: "2026-12-06", types: TYPES, fire_km: 3, fire_days: 2, firms_available: false, events: EVENTS };

describe("recentEvents (fenêtre de 30 jours avant t)", () => {
  it("garde les 30 derniers jours, t inclus, rien après t", () => {
    expect(recentEvents(EVENTS, "2026-12-05").map((e) => e.id)).toEqual(["b", "c", "d"]);
    expect(recentEvents(EVENTS, "2026-11-05").map((e) => e.id)).toEqual(["a"]);
    expect(recentEvents(EVENTS, "2026-10-01")).toEqual([]);
  });
});

describe("logisticsFeatures", () => {
  it("âge en jours pour la taille, couleur par type, feu confirmé", () => {
    const fc = logisticsFeatures(EVENTS, "2026-12-05");
    expect(fc.features.map((f) => f.properties!.age)).toEqual([29, 1, 0]);
    expect(fc.features[0].properties!.fire).toBe(1);
    expect(new Set(fc.features.map((f) => f.properties!.color)).size).toBe(3);
  });
});

describe("countsByType", () => {
  it("décompte par type avec les déclarants", () => {
    const c = countsByType(EVENTS, "2026-12-06", TYPES);
    expect(c.map((x) => [x.type, x.count])).toEqual([["pont", 2], ["depot_carburant", 1]]);
    expect(c[0].declarers).toEqual({ RU: 1, UA: 1 });
    expect(countsByType(EVENTS, "2026-12-05", TYPES).find((x) => x.type === "raffinerie")!.fires).toBe(1);
  });
});

const text = (html: string) => { const d = document.createElement("div"); d.innerHTML = html; return d.textContent ?? ""; };

describe("textes", () => {
  it("infobulle : déclarant, source, précision ; tiroir : décompte et absence de FIRMS signalée", () => {
    const tip = text(eventTip(EVENTS[1], TYPES));
    expect(tip).toContain("selon l'Ukraine");
    expect(tip).toContain("Feu confirmé par satellite");
    expect(tip).toContain("ville ou localité citée");
    const d = text(drawerBlock(FILE, "2026-12-06"));
    expect(d).toContain("Frappes sur la logistique");
    expect(d).toContain("1 selon la Russie");
    expect(d).toContain("Feux satellite non disponibles");
    expect(drawerBlock(FILE, "2025-01-01")).toContain("Aucune frappe");
  });
});
