/**
 * « Revendications russes vs carte » : localités dont le ministère russe de la Défense annonce la prise
 * (front/ru_capture_claims.json), confrontées à la carte DeepStateMap. Bloc du tiroir « Détails » (vue d'ensemble et
 * mode bataille) et couche facultative `claims` (points colorés par statut, désactivée par défaut).
 * Le statut est celui calculé par le pipeline sur la carte la plus récente ; la frise filtre les revendications
 * (date ≤ t), sans recalculer le statut à cette date.
 */
import type { LayerSpecification } from "maplibre-gl";
import { loadJSON } from "../../data";
import { escapeHtml, fmt, fmtDate } from "../../labels";
import { isOn } from "../toggles";
import type { TwinState } from "../state";
import { addDays } from "../timeline";
import type { Lens, LensContext } from "./types";

export const CLAIMS = "claims";
export const CLAIMS_SLOT = "ru-claims";
export const RECENT_DAYS = 90;
export const DECLARED = "déclaré par la Russie (MoD)";
export const MAP_SRC = "carte : DeepStateMap";

export type ClaimStatus = "occupee_avant" | "confirmee" | "confirmee_tardive" | "contestee" | "non_confirmee" | "en_attente"
  | "non_localisee" | "hors_ukraine";
export interface Claim {
  date: string; name_ru: string; oblast: string | null; oblast_fr?: string | null; group: string | null;
  posts: { date: string; post_id: number; url: string }[]; n_posts: number; status: ClaimStatus; reason: string | null;
  match: { id: number; name: string; name_en?: string; lat: number; lon: number; method: string; front_km: number } | null;
  sector: string | null; battle: string | null; status_on_claim: string | null; status_now: string | null;
  lag_days: number | null; lag_precision_days: number | null; map_date: string | null;
}
export interface ClaimsFile {
  source: { name: string; url: string }; map_source: { name: string; url: string }; updated: string; since: string;
  latest_map: string | null; last_claim?: string | null; window_days: number; claims: Claim[];
}

export const STATUS_LABEL: Record<ClaimStatus, string> = {
  occupee_avant: "déjà occupée sur la carte",
  confirmee: "confirmée par la carte",
  confirmee_tardive: "confirmée tardivement",
  contestee: "toujours contestée",
  non_confirmee: "non confirmée par la carte",
  en_attente: "trop récente pour conclure",
  non_localisee: "non localisée",
  hors_ukraine: "en Russie (hors carte)",
};
export const STATUS_COLOR: Record<ClaimStatus, string> = {
  occupee_avant: "#e8432f", confirmee: "#ff7a5c", confirmee_tardive: "#ffb199", contestee: "#d9b46a",
  non_confirmee: "#b48cff", en_attente: "#9aa3ad", non_localisee: "#6b7480", hors_ukraine: "#6b7480",
};
/** Ordre de la légende (statuts portés sur la carte). */
export const MAP_STATUSES: ClaimStatus[] = ["occupee_avant", "confirmee", "confirmee_tardive", "contestee", "non_confirmee", "en_attente"];
const CONFIRMED: ClaimStatus[] = ["occupee_avant", "confirmee"];
const EVALUATED: ClaimStatus[] = ["occupee_avant", "confirmee", "confirmee_tardive", "contestee", "non_confirmee"];

export const claimName = (c: Claim) => c.match ? (c.match.name_en || c.match.name) : c.name_ru;

/** Revendications publiées au plus tard à t (et après `from` si donné), d'une bataille si `battle`. */
export function claimsAt(file: Pick<ClaimsFile, "claims"> | null, t: string, opts: { from?: string; battle?: string | null } = {}): Claim[] {
  return (file?.claims ?? []).filter((c) => c.date <= t && (!opts.from || c.date > opts.from) && (!opts.battle || c.battle === opts.battle))
    .sort((a, b) => b.date.localeCompare(a.date) || a.name_ru.localeCompare(b.name_ru));
}

export interface ClaimStats { claims: number; evaluated: number; confirmed: number; pct: number | null; medianLag: number | null;
  nonConfirmed: number; contested: number; late: number; pending: number; unmatched: number }

export function median(xs: number[]): number | null {
  if (!xs.length) return null;
  const s = [...xs].sort((a, b) => a - b), m = s.length >> 1;
  return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
}

/** Même définition que le pipeline : % confirmées parmi les revendications localisées et assez anciennes. */
export function claimStats(cs: Claim[]): ClaimStats {
  const n = (st: ClaimStatus[]) => cs.filter((c) => st.includes(c.status)).length;
  const evaluated = n(EVALUATED), confirmed = n(CONFIRMED);
  return {
    claims: cs.length, evaluated, confirmed, pct: evaluated ? Math.round((1000 * confirmed) / evaluated) / 10 : null,
    medianLag: median(cs.filter((c) => CONFIRMED.includes(c.status) && c.lag_days != null).map((c) => c.lag_days!)),
    nonConfirmed: n(["non_confirmee"]), contested: n(["contestee"]), late: n(["confirmee_tardive"]), pending: n(["en_attente"]),
    unmatched: n(["non_localisee"]),
  };
}

/** « carte en avance de 12 j », « carte +5 j », « même jour ». */
export function lagText(c: Pick<Claim, "lag_days" | "lag_precision_days">): string {
  if (c.lag_days == null) return "";
  const prec = c.lag_precision_days && c.lag_precision_days > 1 ? ` (± ${c.lag_precision_days} j)` : "";
  if (c.lag_days < 0) return `carte en avance de ${fmt(-c.lag_days)} j${prec}`;
  if (c.lag_days === 0) return `carte le même jour${prec}`;
  return `carte +${fmt(c.lag_days)} j${prec}`;
}

const signedDays = (x: number | null) => x == null ? "—" : `${x > 0 ? "+" : x < 0 ? "−" : ""}${fmt(Math.abs(x))} j`;
const pct = (x: number | null) => x == null ? "—" : `${fmt(x)} %`;

export const badge = (s: ClaimStatus) =>
  `<span class="tw-rc-badge" style="--c:${STATUS_COLOR[s]}">${escapeHtml(STATUS_LABEL[s])}</span>`;

function claimItem(c: Claim): string {
  const post = c.posts[0];
  const sub = [fmtDate(c.date), c.match ? null : `« ${c.name_ru} »${c.reason ? ` — ${c.reason}` : ""}`,
    c.match && c.match.name_en && c.name_ru ? `RU : ${c.name_ru}` : null, lagText(c) || null].filter(Boolean) as string[];
  return `<li><b>${escapeHtml(claimName(c))}</b> ${badge(c.status)}
    <span class="muted">${sub.map(escapeHtml).join(" · ")}${post ? ` · <a href="${escapeHtml(post.url)}" target="_blank" rel="noopener noreferrer">message</a>` : ""}</span></li>`;
}

function statsRow(label: string, s: ClaimStats): string {
  return `<tr><td>${escapeHtml(label)}</td><td class="num">${fmt(s.claims)}</td><td class="num">${pct(s.pct)}</td><td class="num">${signedDays(s.medianLag)}</td></tr>`;
}

const HEAD = `<thead><tr><th></th><th class="num">revend.</th><th class="num">confirmées</th><th class="num">délai médian</th></tr></thead>`;

/** Bloc du tiroir. `battle` : mode bataille (revendications de la zone), sinon vue d'ensemble (par bataille). */
export function claimsBlock(file: ClaimsFile | null, t: string, battle: string | null, battleNames: Record<string, string> = {}): string {
  const title = `<h3>Revendications russes vs carte <span class="muted">(${DECLARED} · ${MAP_SRC})</span></h3>`;
  if (!file) return `${title}<p class="src">Données indisponibles.</p>`;
  const all = claimsAt(file, t, { battle });
  const recent = claimsAt(file, t, { battle, from: addDays(t, -RECENT_DAYS) });
  const r = claimStats(recent), a = claimStats(all);
  const months = new Map<string, Claim[]>();
  for (const c of all) months.set(c.date.slice(0, 7), [...(months.get(c.date.slice(0, 7)) ?? []), c]);
  const monthRows = [...months.entries()].slice(0, 6).map(([m, cs]) =>
    statsRow(new Date(`${m}-15T12:00:00Z`).toLocaleDateString("fr-FR", { month: "short", year: "numeric" }), claimStats(cs))).join("");
  const byBattle = battle ? "" : Object.entries(battleNames).map(([id, name]) => [name, claimStats(all.filter((c) => c.battle === id))] as const)
    .filter(([, s]) => s.claims).map(([name, s]) => statsRow(name, s)).join("");
  const unconfirmed = all.filter((c) => c.status === "non_confirmee" || c.status === "contestee");
  return `${title}
    ${all.length ? `<div class="tw-rc-kpis">
      <div><b>${fmt(r.claims)}</b><span>revendications, ${RECENT_DAYS} j</span></div>
      <div><b>${pct(r.pct)}</b><span>confirmées par la carte</span></div>
      <div><b>${signedDays(r.medianLag)}</b><span>délai médian</span></div></div>
      <p class="src">Depuis le ${escapeHtml(fmtDate(file.since))} : ${fmt(a.claims)} localités revendiquées, ${pct(a.pct)} confirmées
        (occupées sur la carte au plus tard ${file.window_days} jours après l'annonce), ${fmt(a.nonConfirmed)} non confirmées,
        ${fmt(a.contested)} toujours contestées, ${fmt(a.late)} confirmées plus tard, ${fmt(a.unmatched)} non localisées.
        Délai médian ${signedDays(a.medianLag)} (négatif : la carte montrait déjà la localité occupée).</p>
      <table class="tw-table tw-rc-months">${HEAD}<tbody>${monthRows}</tbody></table>
      ${byBattle ? `<table class="tw-table tw-rc-battles">${HEAD.replace("<th></th>", "<th>Bataille</th>")}<tbody>${byBattle}</tbody></table>` : ""}
      <p class="src">Dernières revendications :</p>
      <ul class="tw-list tw-rc-list">${all.slice(0, 10).map(claimItem).join("")}</ul>
      ${unconfirmed.length ? `<p class="src">Non confirmées ou contestées les plus récentes :</p>
        <ul class="tw-list tw-rc-unconf">${unconfirmed.slice(0, 5).map(claimItem).join("")}</ul>` : ""}`
      : `<p class="src">Aucune revendication de prise ${battle ? "dans cette zone " : ""}avant le ${escapeHtml(fmtDate(t))} (série depuis le ${escapeHtml(fmtDate(file.since))}).</p>`}
    <p class="src">Selon la Russie : annonces du ministère russe de la Défense (<a href="${escapeHtml(file.source.url)}" target="_blank" rel="noopener noreferrer">Telegram</a>),
      rapprochées du répertoire OpenStreetMap ; statut d'après la carte ${escapeHtml(file.map_source.name)} (source indépendante)
      ${file.latest_map ? `du ${escapeHtml(fmtDate(file.latest_map))}` : ""}. Délai mesuré à l'instantané de la carte (hebdomadaire avant octobre 2026).
      Une revendication non localisée n'est jamais attribuée à un homonyme.</p>`;
}

export function claimFeatures(file: Pick<ClaimsFile, "claims"> | null, t: string, battle: string | null = null): GeoJSON.FeatureCollection {
  return { type: "FeatureCollection", features: claimsAt(file, t, { from: addDays(t, -RECENT_DAYS), battle })
    .filter((c) => c.match && MAP_STATUSES.includes(c.status)).map((c) => ({
      type: "Feature", geometry: { type: "Point", coordinates: [c.match!.lon, c.match!.lat] },
      properties: { name: claimName(c), status: c.status, color: STATUS_COLOR[c.status], date: c.date, lag: lagText(c) },
    })) };
}

export const CLAIMS_LAYER = "ru-claims";
export const CLAIMS_LAYERS: LayerSpecification[] = [
  { id: CLAIMS_LAYER, type: "circle", source: CLAIMS_LAYER,
    paint: { "circle-radius": ["interpolate", ["linear"], ["zoom"], 5, 3, 9, 5.5, 12, 7], "circle-color": ["get", "color"],
             "circle-stroke-color": "#0b0f14", "circle-stroke-width": 1.4, "circle-pitch-alignment": "map", "circle-opacity": 0.95 } },
];

export function claimTip(p: { name?: string; status?: string; date?: string; lag?: string }): string {
  const st = (p.status ?? "") as ClaimStatus;
  return `<b>${escapeHtml(p.name ?? "")}</b> — prise revendiquée le ${escapeHtml(fmtDate(p.date ?? ""))}<br>
    ${STATUS_LABEL[st] ? badge(st) : ""} ${escapeHtml(p.lag ?? "")}<br><span class="muted">${DECLARED} · ${MAP_SRC}</span>`;
}

export function legendSlot(fc: GeoJSON.FeatureCollection | null): string {
  return `${MAP_STATUSES.map((s) => `<div class="lg-row"><i class="lg-dot" style="background:${STATUS_COLOR[s]}"></i>${escapeHtml(STATUS_LABEL[s])}</div>`).join("")}
    <div>${fc ? `${fmt(fc.features.length)} localité${fc.features.length > 1 ? "s" : ""} revendiquée${fc.features.length > 1 ? "s" : ""} en ${RECENT_DAYS} jours` : "Données indisponibles"}
      · ${DECLARED} · ${MAP_SRC}</div>`;
}

export function createClaimsLens(): Lens {
  let ctx: LensContext | null = null;
  let file: ClaimsFile | null = null;
  let battleNames: Record<string, string> = {};
  let token = 0;
  let loading: Promise<void> = Promise.resolve();
  const offs: (() => void)[] = [];

  const render = async (s: TwinState) => {
    if (!ctx) return;
    const my = ++token;
    await loading;
    if (my !== token || !ctx) return;
    const { ui, scene } = ctx;
    ui.slot(CLAIMS_SLOT, "drawer").innerHTML = `<section class="tw-rc">${claimsBlock(file, s.t, s.battle, battleNames)}</section>`;
    if (isOn(s, CLAIMS)) {
      const fc = claimFeatures(file, s.t, s.battle);
      scene.setSource(CLAIMS_LAYER, fc);
      scene.addLayers(CLAIMS_LAYERS);
      ui.slot(CLAIMS, "legend").innerHTML = legendSlot(file ? fc : null);
    } else {
      scene.removeLayers([CLAIMS_LAYER]);
      ui.slot(CLAIMS, "legend").innerHTML = "";
    }
  };
  return {
    id: "couche",
    label: "Revendications russes vs carte",
    async activate(c) {
      ctx = c;
      loading = Promise.all([
        loadJSON<ClaimsFile>("front/ru_capture_claims.json").catch(() => null),
        loadJSON<{ battles: { id: string; name: string }[] }>("battles/battles.json").catch(() => null),
      ]).then(([f, b]) => {
        file = f;
        battleNames = Object.fromEntries((b?.battles ?? []).map((x) => [x.id, x.name]));
      });
      offs.push(
        c.scene.onLayer("mousemove", CLAIMS_LAYER, (e) => {
          const p = e.lngLat ? c.scene.project([e.lngLat.lng, e.lngLat.lat]) : null;
          const props = e.features?.[0]?.properties as Record<string, string> | undefined;
          c.ui.tip(props ? claimTip(props) : null, p ?? undefined);
        }),
        c.scene.onLayer("mouseleave", CLAIMS_LAYER, () => c.ui.tip(null)),
      );
      void render(c.store.get());
    },
    async update(s, prev) {
      if (s.t !== prev.t || s.battle !== prev.battle || isOn(s, CLAIMS) !== isOn(prev, CLAIMS)) await render(s);
    },
    deactivate() {
      token++;
      offs.splice(0).forEach((f) => f());
      if (ctx) {
        ctx.scene.removeLayers([CLAIMS_LAYER]);
        ctx.ui.slot(CLAIMS_SLOT, "drawer").innerHTML = "";
        ctx.ui.slot(CLAIMS, "legend").innerHTML = "";
      }
      ctx = null;
    },
  };
}
