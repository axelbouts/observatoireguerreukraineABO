import type { SourceRef } from "../data";

export interface DatedCounts { date: string; [k: string]: number | string }

export interface HistoryFile {
  source: SourceRef; declared_by: string; subject: "RU" | "UA"; updated: string;
  records?: DatedCounts[]; history?: DatedCounts[];
}

export interface OryxCounts { total: number; destroyed: number; damaged: number; abandoned: number; captured: number }
export interface OryxCategory extends OryxCounts { name: string }
export interface OryxFile {
  source: SourceRef; declared_by: string; updated: string;
  current: Record<"RU" | "UA", { totals: OryxCounts; categories: OryxCategory[] }>;
  history: ({ date: string } & Record<"RU" | "UA", OryxCounts>)[];
}

export interface Statement {
  date: string; declared_by: string; subject: "RU" | "UA" | "civilians_UA";
  killed?: number; wounded?: number; killed_or_wounded?: number; missing?: number;
  period?: string; note?: string; source: SourceRef;
}

export const UAGS_FIELDS: [string, string][] = [
  ["personnel_units", "Personnel (tués + blessés)"],
  ["tanks", "Chars"],
  ["armoured_fighting_vehicles", "Véhicules blindés de combat"],
  ["artillery_systems", "Systèmes d'artillerie"],
  ["mlrs", "Lance-roquettes multiples"],
  ["aa_warfare_systems", "Défense antiaérienne"],
  ["planes", "Avions"],
  ["helicopters", "Hélicoptères"],
  ["uav_systems", "Drones (niveau opératif-tactique)"],
  ["cruise_missiles", "Missiles de croisière"],
  ["warships_cutters", "Navires et vedettes"],
  ["submarines", "Sous-marins"],
  ["vehicles_fuel_tanks", "Véhicules et camions-citernes"],
  ["special_military_equip", "Équipements spéciaux"],
  ["atgm_srbm_systems", "Systèmes de missiles tactiques"],
];

const num = (r: DatedCounts | undefined, f: string): number => (r && typeof r[f] === "number" ? (r[f] as number) : 0);

/** Pertes du mois = cumul en fin de mois − cumul en fin du mois précédent. */
export function monthly(records: DatedCounts[], field: string): { month: string; value: number }[] {
  const lastOfMonth = new Map<string, number>();
  for (const r of records) lastOfMonth.set(r.date.slice(0, 7), num(r, field));
  let prev = 0;
  return [...lastOfMonth.entries()].map(([month, cum]) => {
    const value = Math.max(0, cum - prev);
    prev = cum;
    return { month, value };
  });
}

/** Hausse du cumul sur les `days` derniers jours (par rapport au dernier relevé antérieur). */
export function delta(records: DatedCounts[], field: string, days: number): number | null {
  if (!records.length) return null;
  const last = records[records.length - 1];
  const cutoff = new Date(Date.parse(`${last.date}T00:00:00Z`) - days * 86_400_000).toISOString().slice(0, 10);
  const before = [...records].reverse().find((r) => r.date <= cutoff);
  return before ? num(last, field) - num(before, field) : null;
}

export interface OryxRow { name: string; RU: OryxCounts | null; UA: OryxCounts | null }

/** Catégories Oryx alignées RU / UA (même nom, sinon ligne à part). */
export function oryxRows(f: OryxFile): OryxRow[] {
  const rows = new Map<string, OryxRow>();
  for (const side of ["RU", "UA"] as const) {
    for (const c of f.current[side].categories) {
      const key = canonical(c.name);
      const row = rows.get(key) ?? { name: c.name, RU: null, UA: null };
      row[side] = c;
      rows.set(key, row);
    }
  }
  return [...rows.values()];
}

// Oryx nomme parfois différemment la même catégorie selon le camp.
function canonical(name: string): string {
  const n = name.toLowerCase();
  if (n.startsWith("radars")) return "radars";
  if (n.startsWith("naval ships")) return "naval ships";
  return n;
}

const ORYX_FR: Record<string, string> = {
  "tanks": "Chars",
  "armoured fighting vehicles": "Véhicules blindés de combat",
  "infantry fighting vehicles": "Véhicules de combat d'infanterie",
  "armoured personnel carriers": "Véhicules de transport de troupes",
  "mine-resistant ambush protected (mrap) vehicles": "Véhicules MRAP",
  "infantry mobility vehicles": "Véhicules de mobilité d'infanterie",
  "command posts and communications stations": "Postes de commandement et transmissions",
  "engineering vehicles and equipment": "Engins du génie",
  "self-propelled anti-tank missile systems": "Systèmes antichars automoteurs",
  "artillery and missile support vehicles and equipment": "Soutien artillerie et missiles",
  "towed artillery": "Artillerie tractée",
  "self-propelled artillery": "Artillerie automotrice",
  "rocket and missile artillery": "Artillerie à roquettes et missiles",
  "anti-aircraft guns": "Canons antiaériens",
  "self-propelled anti-aircraft guns": "Canons antiaériens automoteurs",
  "surface-to-air missile systems": "Systèmes sol-air",
  "radars": "Radars",
  "radars and communications equipment": "Radars et transmissions",
  "jammers and deception systems": "Brouilleurs et leurres",
  "aircraft": "Avions",
  "helicopters": "Hélicoptères",
  "unmanned combat aerial vehicles": "Drones de combat",
  "reconnaissance unmanned aerial vehicles": "Drones de reconnaissance",
  "naval ships": "Navires",
  "naval ships and submarines": "Navires et sous-marins",
  "trucks and similar vehicles": "Camions et véhicules similaires",
};

export const oryxLabel = (name: string): string => ORYX_FR[name.toLowerCase()] ?? name;

export const SUBJECT_LABEL: Record<Statement["subject"], string> = {
  RU: "militaires russes", UA: "militaires ukrainiens", civilians_UA: "civils en Ukraine",
};
