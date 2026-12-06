import { describe, expect, it } from "vitest";
import {
  countsBySideType, countsByType, drawerBlock, eventTip, legendSlot, LOGI_LAYERS, logisticsFeatures, recentEvents,
  squareImage, TYPE_COLORS, type LogisticsEvent, type LogisticsFile,
} from "./logistics";

const ev = (id: string, date: string, type: string, declared_by = "UA", fire = false): LogisticsEvent => ({
  id, date, lon: 39.4, lat: 47.1, place: "Azov", precision: "ville ou localité citée par la source", type, title: `t${id}`,
  source: { name: "État-major ukrainien", url: `https://t.me/GeneralStaffZSU/${id}` }, declared_by, origin: "ru_oil",
  side: declared_by === "RU" ? "RU" : "UA", level: "ville", claim: null,
  fire: fire ? { frp: 120, lat: 47.1, lon: 39.4, km: 1.2, date } : null,
});
const mod = (id: string, date: string, type: string): LogisticsEvent => ({
  ...ev(id, date, type, "RU"), place: "Oblast de Tchernihiv", level: "oblast", origin: "ru_mod",
  precision: "région citée par la source, aucune localité : point au centre de l'oblast",
  claim: "revendication du ministère russe de la Défense, non vérifiée",
  source: { name: "Ministère russe de la Défense (Telegram)", url: `https://t.me/mod_russia/${id}` },
  excerpt: "В городе Сновск Черниговской области операторы БПЛА поразили железнодорожный локомотив.",
});
const EVENTS = [ev("a", "2026-11-05", "raffinerie"), ev("b", "2026-11-06", "raffinerie", "UA", true),
                ev("c", "2026-12-04", "depot_carburant"), ev("d", "2026-12-05", "pont", "RU"), ev("e", "2026-12-06", "pont")];
const TYPES = { raffinerie: "Raffinerie", depot_carburant: "Dépôt de carburant", pont: "Pont", ferroviaire: "Infrastructure ferroviaire" };
const FILE: LogisticsFile = { updated: "2026-12-06", types: TYPES, fire_km: 3, fire_days: 2, firms_available: false, events: EVENTS };

describe("recentEvents (fenêtre de 30 jours avant t)", () => {
  it("garde les 30 derniers jours, t inclus, rien après t", () => {
    expect(recentEvents(EVENTS, "2026-12-05").map((e) => e.id)).toEqual(["b", "c", "d"]);
    expect(recentEvents(EVENTS, "2026-11-05").map((e) => e.id)).toEqual(["a"]);
    expect(recentEvents(EVENTS, "2026-10-01")).toEqual([]);
  });
});

describe("logisticsFeatures", () => {
  it("âge en jours pour la taille, couleur par type, feu confirmé, camp pour la forme", () => {
    const fc = logisticsFeatures(EVENTS, "2026-12-05");
    expect(fc.features.map((f) => f.properties!.age)).toEqual([29, 1, 0]);
    expect(fc.features[0].properties!.fire).toBe(1);
    expect(new Set(fc.features.map((f) => f.properties!.color)).size).toBe(3);
    expect(fc.features.map((f) => f.properties!.side)).toEqual(["UA", "UA", "RU"]);
  });
  it("un ancien fichier sans camp : frappes ukrainiennes", () => {
    const { side: _side, ...old } = ev("z", "2026-12-05", "raffinerie");
    expect(logisticsFeatures([old as LogisticsEvent], "2026-12-05").features[0].properties!.side).toBe("UA");
  });
});

describe("couches : rond = frappe ukrainienne, carré = frappe russe", () => {
  it("filtre par camp et image de carré par type et feu", () => {
    const [circles, squares] = LOGI_LAYERS;
    expect(circles.type).toBe("circle");
    expect(JSON.stringify((circles as { filter?: unknown }).filter)).toContain('"UA"');
    expect(squares.type).toBe("symbol");
    expect(JSON.stringify((squares as { filter?: unknown }).filter)).toContain('"RU"');
    expect(squareImage("pont", 1)).toBe("logi-sq-pont-1");
    expect(TYPE_COLORS.port).toBeDefined();
    expect(TYPE_COLORS.transport).toBeDefined();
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

describe("countsBySideType", () => {
  it("tableau camp × type, totaux et points placés à l'oblast", () => {
    const all = [...EVENTS, mod("m1", "2026-12-01", "ferroviaire"), mod("m2", "2026-12-02", "ferroviaire")];
    const { rows, totals, regional } = countsBySideType(all, "2026-12-06", TYPES);
    expect(rows.map((r) => [r.type, r.UA, r.RU])).toEqual([["ferroviaire", 0, 2], ["pont", 1, 1], ["depot_carburant", 1, 0]]);
    expect(totals).toEqual({ UA: 2, RU: 3 });
    expect(regional).toBe(2);
  });
});

const text = (html: string) => { const d = document.createElement("div"); d.innerHTML = html; return d.textContent ?? ""; };

describe("textes", () => {
  it("infobulle : déclarant, source, précision ; tiroir : décompte et absence de FIRMS signalée", () => {
    const tip = text(eventTip(EVENTS[1], TYPES));
    expect(tip).toContain("Frappe ukrainienne");
    expect(tip).toContain("selon l'Ukraine");
    expect(tip).toContain("Feu confirmé par satellite");
    expect(tip).toContain("ville ou localité citée");
    const d = text(drawerBlock(FILE, "2026-12-06"));
    expect(d).toContain("Frappes sur la logistique");
    expect(d).toContain("Total");
    expect(d).toContain("Feux satellite non disponibles");
    expect(drawerBlock(FILE, "2025-01-01")).toContain("Aucune frappe");
  });
  it("revendication russe : étiquetée « non vérifiée », position à l'oblast", () => {
    const e = mod("m1", "2026-12-01", "ferroviaire");
    const tip = text(eventTip(e, TYPES));
    expect(tip).toContain("Frappe russe");
    expect(tip).toContain("Revendication du ministère russe de la Défense, non vérifiée");
    expect(tip).toContain("centre de l'oblast");
    const d = text(drawerBlock({ ...FILE, events: [...EVENTS, e] }, "2026-12-06"));
    expect(d).toContain("revendication du ministère russe de la Défense, non vérifiée");
    expect(d).toContain("1 frappe sans ville citée par la source");
    const lg = text(legendSlot(FILE, recentEvents([...EVENTS, e], "2026-12-06"), "2026-12-06"));
    expect(lg).toContain("Carré : frappe russe");
    expect(lg).toContain("(2 ukrainiennes, 2 russes)");
  });
});
