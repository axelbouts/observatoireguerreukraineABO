/** État central du jumeau 3D : lentille, date de la frise, bataille, couches, caméra — porté par le hash. */

export type LensId = "ensemble" | "front" | "frappes" | "energie" | "aide" | "hybride" | "pertes" | "diplomatie";
export interface Camera { lon: number; lat: number; zoom: number; pitch: number; bearing: number }
export interface TwinState { lens: LensId; t: string; battle: string | null; layers: string[]; cam: Camera | null }
export interface HashContext { minT: string; maxT: string; battles: string[] }

export const DEFAULT_LENS: LensId = "front";
/** Lentilles disponibles dans la scène (les autres renvoient vers les vues classiques). */
export const BUILT_LENSES: LensId[] = ["front"];

const ISO = /^\d{4}-\d{2}-\d{2}$/;

function validDate(s: string): boolean {
  if (!ISO.test(s)) return false;
  const d = new Date(`${s}T00:00:00Z`);
  return !Number.isNaN(d.getTime()) && d.toISOString().slice(0, 10) === s;
}

function parseCam(v: string | null): Camera | null {
  if (!v) return null;
  const n = v.split(",").map(Number);
  if (n.length !== 5 || n.some((x) => !Number.isFinite(x))) return null;
  const [lon, lat, zoom, pitch, bearing] = n;
  if (Math.abs(lon) > 180 || Math.abs(lat) > 90 || zoom < 0 || zoom > 22 || pitch < 0 || pitch > 85) return null;
  return { lon, lat, zoom, pitch, bearing };
}

export function parseHash(hash: string, ctx: HashContext): TwinState {
  const p = new URLSearchParams(hash.replace(/^#\/?/, "").replace(/^accueil\b/, ""));
  const lens = p.get("lens") as LensId | null;
  const t = p.get("t") ?? "";
  const battle = p.get("battle");
  return {
    lens: lens && BUILT_LENSES.includes(lens) ? lens : DEFAULT_LENS,
    t: !validDate(t) ? ctx.maxT : t < ctx.minT ? ctx.minT : t > ctx.maxT ? ctx.maxT : t,
    battle: battle && ctx.battles.includes(battle) ? battle : null,
    layers: (p.get("layers") ?? "").split(",").filter((x) => /^[a-z0-9_-]+$/.test(x)),
    cam: parseCam(p.get("cam")),
  };
}

const r = (x: number, d: number) => String(Number(x.toFixed(d)));

export function toHash(s: TwinState): string {
  const parts = [`lens=${s.lens}`, `t=${s.t}`];
  if (s.battle) parts.push(`battle=${encodeURIComponent(s.battle)}`);
  if (s.layers.length) parts.push(`layers=${s.layers.join(",")}`);
  if (s.cam) {
    const c = s.cam;
    parts.push(`cam=${[r(c.lon, 4), r(c.lat, 4), r(c.zoom, 2), r(c.pitch, 0), r(c.bearing, 0)].join(",")}`);
  }
  return `#${parts.join("&")}`;
}

/** Vrai pour l'adresse de la scène ("", "#", "#lens=…", ancien accueil) ; faux pour une vue classique "#/page". */
export function isTwinHash(hash: string): boolean {
  return !/^#\/./.test(hash) || /^#\/accueil\b/.test(hash);
}

export interface Store {
  get(): TwinState;
  set(p: Partial<TwinState>, opts?: { replace?: boolean }): void;
  subscribe(fn: (s: TwinState, prev: TwinState) => void): () => void;
}

const same = (a: TwinState, b: TwinState) => toHash(a) === toHash(b);

export function createStore(initial: TwinState, win: Pick<Window, "history" | "location"> = window): Store {
  let state = initial;
  const subs = new Set<(s: TwinState, prev: TwinState) => void>();
  return {
    get: () => state,
    set(p, opts) {
      const next = { ...state, ...p };
      if (same(next, state)) return;
      const prev = state;
      state = next;
      const h = toHash(next);
      if (opts?.replace) win.history.replaceState(null, "", h);
      else win.history.pushState(null, "", h);
      subs.forEach((fn) => fn(state, prev));
    },
    subscribe(fn) {
      subs.add(fn);
      return () => subs.delete(fn);
    },
  };
}
