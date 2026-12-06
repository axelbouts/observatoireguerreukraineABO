/** Forces en présence : sélection à une date, disposition en grappe autour d'un point d'ancrage, symboles. */

export interface Unit {
  side: "UA" | "RU"; unit: string; kind: string; echelon: string; anchor: [number, number]; anchor_label: string;
  start: string; end: string | null; confidence: "confirmée" | "probable" | "signalée"; declared_by: string;
  source: { name: string; url: string }; origin: "saisie" | "osint" | "deepstate"; note?: string;
  /** Marqueurs DeepStateMap : identifiant de l'unité et formation de rattachement (si DeepState la donne). */
  ru_id?: string; parent?: string;
}
export interface ForcesFile { updated: string; battles: Record<string, Unit[]> }

export function unitsAt(units: Unit[], t: string): Unit[] {
  return units.filter((u) => u.start <= t && (u.end === null || t <= u.end));
}

/** Même ancre → anneau de rayon `spacingKm` (ordre alphabétique stable) ; une unité seule reste sur l'ancre. */
export function layoutUnits(units: Unit[], spacingKm = 1.2): { unit: Unit; position: [number, number] }[] {
  const groups = new Map<string, Unit[]>();
  for (const u of units) {
    const k = u.anchor.join(",");
    groups.set(k, [...(groups.get(k) ?? []), u]);
  }
  const out: { unit: Unit; position: [number, number] }[] = [];
  for (const g of groups.values()) {
    const sorted = [...g].sort((a, b) => a.unit.localeCompare(b.unit, "fr"));
    if (sorted.length === 1) {
      out.push({ unit: sorted[0], position: sorted[0].anchor });
      continue;
    }
    sorted.forEach((u, i) => {
      const a = (2 * Math.PI * i) / sorted.length - Math.PI / 2;
      const [lon, lat] = u.anchor;
      const dLat = (spacingKm * Math.sin(a)) / 110.57;
      const dLon = (spacingKm * Math.cos(a)) / (111.32 * Math.cos((lat * Math.PI) / 180));
      out.push({ unit: u, position: [lon + dLon, lat + dLat] });
    });
  }
  return out;
}

const ECHELON: Record<string, string> = { "détachement": "I", bataillon: "II", "régiment": "III", brigade: "X", division: "XX", corps: "XXX", "armée": "XXXX" };
const KIND: Record<string, string> = {
  "mécanisé": "MÉC", assaut: "ASS", "aéroporté": "AÉR", "infanterie de marine": "IM", "motorisé": "MOT", "blindé": "BL",
  artillerie: "ART", drones: "DR", "défense territoriale": "DT", "garde nationale": "GN", "forces spéciales": "FS",
  reconnaissance: "REC", "génie": "GÉN", infanterie: "INF", interarmes: "IA", "Storm-Z": "SZ", "BARS (volontaires)": "VOL",
  Akhmat: "AKH", Wagner: "WAG", Rosgvardia: "RG", "forces biélorusses": "BY", autre: "?",
};

/**
 * Symbole simplifié (inspiré de l'APP-6) : cadre rectangle bleu pour l'Ukraine, losange rouge pour la Russie,
 * échelon au-dessus, type en abrégé au centre, trait pointillé si l'unité n'est que « signalée ».
 */
export function unitIcon(u: Pick<Unit, "side" | "kind" | "echelon" | "confidence">) {
  const ua = u.side === "UA";
  const stroke = ua ? "#7cc0ff" : "#ff8a7a";
  const fill = ua ? "#1c4f80" : "#7a2119";
  const dash = u.confidence === "signalée" ? ` stroke-dasharray="4 3"` : "";
  const shape = ua ? `<rect x="6" y="16" width="36" height="24" rx="2"` : `<polygon points="24,9 43,28 24,47 5,28"`;
  // liseré sombre sous le cadre : le symbole reste lisible sur l'image satellite
  const frame = `${shape} fill="none" stroke="#0b0f14" stroke-opacity=".75" stroke-width="5"/>` +
    `${shape} fill="${fill}" stroke="${stroke}" stroke-width="2.5"${dash}/>`;
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="48" height="48" viewBox="0 0 48 48">${frame}` +
    `<text x="24" y="${ua ? 12 : 8}" font-family="sans-serif" font-size="${ua ? 9 : 8}" font-weight="700" fill="#fff" text-anchor="middle">${ECHELON[u.echelon] ?? ""}</text>` +
    `<text x="24" y="${ua ? 32 : 31}" font-family="sans-serif" font-size="9" font-weight="700" fill="#fff" text-anchor="middle">${KIND[u.kind] ?? "?"}</text></svg>`;
  return { id: `${u.side}-${u.kind}-${u.echelon}-${u.confidence}`, url: `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`,
           width: 48 as const, height: 48 as const };
}

const ECHELON_RANK = ["armée", "corps", "division", "brigade", "régiment", "bataillon", "détachement"];

/**
 * Priorité d'affichage quand les symboles se chevauchent (plus petit = placé d'abord) : saisies et Ukraine d'abord,
 * puis les marqueurs DeepStateMap des grands échelons.
 */
export function unitRank(u: Pick<Unit, "side" | "origin" | "echelon">): number {
  if (u.origin !== "deepstate") return u.side === "UA" ? 0 : 1;
  const e = ECHELON_RANK.indexOf(u.echelon);
  return 2 + (e < 0 ? ECHELON_RANK.length : e);
}

/** Unités présentes à `t`, en points GeoJSON (icône, nom, camp) ; dispersion plus large qu'en liste. */
export function unitFeatures(units: Unit[], t: string, spacingKm = 2.4): GeoJSON.FeatureCollection {
  return { type: "FeatureCollection", features: layoutUnits(unitsAt(units, t), spacingKm).map(({ unit, position }) => ({
    type: "Feature", geometry: { type: "Point", coordinates: position },
    properties: { icon: unitIcon(unit).id, unit: unit.unit, side: unit.side, idx: units.indexOf(unit),
                  rank: unitRank(unit), origin: unit.origin },
  })) };
}
