/** Écran du jumeau : carte plein écran, bandeau flottant, cartouches incrustés, tiroir « Détails », légende, frise. */
import type { BattlesFile } from "../battles/battles";
import type { LocalitiesFile } from "../battles/localities";
import { loadJSON, type Meta } from "../data";
import { escapeHtml, fmtDate } from "../labels";
import type { StrikesFile } from "../strikes/aggregate";
import { imageryCredit, imageryLabel } from "./basemap";
import { createFrameCache } from "./frames";
import { createAttacksLens } from "./lenses/attacks";
import { createRuUnitsLens } from "./lenses/ruUnits";
import { createBattleLens } from "./lenses/battle";
import { createClaimsLens } from "./lenses/claims";
import { createFortificationsLens } from "./lenses/fortifications";
import { createFrontLens } from "./lenses/front";
import { createLogisticsLens } from "./lenses/logistics";
import { createUkraineLens } from "./lenses/ukraine";
import type { Lens, LensContext, LensUi } from "./lenses/types";
import { createScene, hasWebGL2, sceneMode } from "./scene";
import { createStore, parseHash, toHash, type LensId, type TwinState } from "./state";
import { density, MIN_T, mountTimeline } from "./timeline";
import { mountToggles } from "./toggles";
import { freshnessIssues } from "../freshness";
import "./twin.css";

/** Lentilles de la barre : construites dans la scène, ou renvoi vers la vue classique en attendant. */
export const LENS_BAR: { id: LensId; label: string; classic?: string }[] = [
  { id: "ensemble", label: "Ensemble", classic: "synthese" },
  { id: "front", label: "Front" },
  { id: "frappes", label: "Frappes", classic: "frappes" },
  { id: "energie", label: "Énergie" },
  { id: "aide", label: "Aide" },
  { id: "hybride", label: "Hybride", classic: "hybride" },
  { id: "pertes", label: "Pertes", classic: "pertes" },
  { id: "diplomatie", label: "Diplomatie", classic: "geopolitique" },
];

function lensBar(active: LensId): string {
  return LENS_BAR.map((l) => l.classic
    ? `<a href="#/${l.classic}" title="Vue classique en attendant la lentille 3D">${l.label}<sup>·</sup></a>`
    : l.id === active ? `<a href="#lens=${l.id}" class="active" aria-current="page">${l.label}</a>`
    : l.id === "front" ? `<a href="#lens=${l.id}">${l.label}</a>`
    : `<span class="soon" title="Bientôt (jalon 4)">${l.label}</span>`).join("");
}

export interface Twin { destroy(): void }

const NOOP: Twin = { destroy() {} };
const MODE_NOTICE: Record<string, string> = {
  "2d": "Mode 2D",
  none: "Carte indisponible sur cet appareil (WebGL2 requis) : tiroir « Détails » et frise restent utilisables.",
};
const BASEMAP_TIMEOUT_MS = 10_000;

/**
 * `isCurrent` : faux dès que l'utilisateur a quitté la scène (vue classique) pendant le chargement ;
 * on s'arrête alors sans toucher à l'adresse ni au DOM.
 */
export async function startTwin(root: HTMLElement, meta: Meta, opts: { isCurrent?: () => boolean; extraLenses?: (() => Lens)[] } = {}): Promise<Twin> {
  const isCurrent = opts.isCurrent ?? (() => true);
  root.innerHTML = `
    <div class="twin">
      <div class="tw-scene" id="tw-map"></div>
      <header class="tw-top">
        <div class="tw-title"><a href="#lens=front" class="brand">◉ Observatoire</a>
          <button type="button" class="tw-exit" data-exit hidden>← Vue d'ensemble</button>
          <h1><span class="tw-ctx">Front</span> <time class="tw-date"></time></h1></div>
        <div class="tw-kpis" aria-label="Chiffres clés"></div>
        <div class="tw-tools">
          <a class="tw-classic" href="#/synthese">vues classiques</a>
          <button type="button" class="tw-details" aria-expanded="false" aria-controls="tw-drawer">Détails</button>
        </div>
      </header>
      <nav class="tw-lenses" aria-label="Lentilles"></nav>
      <div class="tw-fresh"></div>
      <div class="tw-mode" hidden></div>
      <aside class="tw-drawer" id="tw-drawer" aria-label="Détails" aria-hidden="true">
        <button type="button" class="tw-drawer-close" aria-label="Fermer les détails">×</button>
        <div class="tw-drawer-body"><div class="tw-drawer-main"></div><div class="tw-drawer-extra"></div><div class="tw-drawer-fort"></div></div>
      </aside>
      <div class="tw-legend" aria-label="Légende"><div class="tw-legend-main"></div><div class="tw-layers"></div><div class="tw-legend-extra"></div></div>
      <div class="tw-card" hidden></div>
      <div class="tw-imagery" aria-live="polite"></div>
      <div class="tw-tip" role="tooltip" hidden></div>
      <div class="tw-timeline"></div>
    </div>`;
  const $ = <T extends HTMLElement>(sel: string) => root.querySelector<T>(sel)!;
  const issues = freshnessIssues(meta, new Date());
  $(".tw-fresh").innerHTML = `Collecte : ${fmtDate(meta.generated_at)}${issues.length
    ? ` · <span class="warn" title="${escapeHtml(issues.map((i) => i.text).join("\n"))}">${issues.length} source(s) en retard ou en erreur</span>` : ""}`;

  const frames = createFrameCache();
  const [idx, battles, strikes, loc] = await Promise.all([
    frames.index(),
    loadJSON<BattlesFile>("battles/battles.json").catch(() => null),
    loadJSON<StrikesFile>("strikes/daily.json").catch(() => null),
    loadJSON<LocalitiesFile>("front/localities.json").catch(() => null),
  ]);
  if (!isCurrent()) return NOOP;
  const dates = idx?.dates ?? [];
  // la frise va jusqu'au jour de la collecte (dernière image du front reprise au-delà)
  const today = meta.generated_at.slice(0, 10);
  const maxT = dates.length && dates[dates.length - 1] > today ? dates[dates.length - 1] : today;
  const hctx = { minT: MIN_T, maxT, battles: (battles?.battles ?? []).map((b) => b.id) };
  const initial = parseHash(location.hash, hctx);
  const store = createStore(initial);
  history.replaceState(null, "", `${location.pathname}${location.search}${toHash(initial)}`);

  const twin = $(".twin");
  const mode = sceneMode(hasWebGL2(), new URLSearchParams(location.search).get("mode"));
  const scene = createScene($("#tw-map"), { mode, cam: initial.cam });
  twin.classList.add(`mode-${scene.mode}`);
  const notice = $(".tw-mode");
  const say = (text: string) => { notice.textContent = text; notice.hidden = !text; };
  say(MODE_NOTICE[scene.mode] ?? "");
  let imageryDown = false;
  scene.onImageryFailure(() => {
    imageryDown = true;
    say("Image satellite indisponible pour l'instant : front, cartouches et détails restent affichés.");
  });
  const basemapTimer = scene.mode === "none" ? 0 : window.setTimeout(() => {
    if (!scene.loaded() && !scene.imageryReceived()) say("Fond de carte indisponible pour l'instant : couches et détails restent affichés.");
  }, BASEMAP_TIMEOUT_MS);
  scene.onCamera((cam) => store.set({ cam }, { replace: true }));

  // badge d'imagerie : la source visible change avec le zoom
  const badge = $(".tw-imagery");
  const setBadge = () => {
    if (scene.mode === "none") { badge.hidden = true; return; }
    const z = scene.camera().zoom;
    badge.innerHTML = `<b>Image : ${escapeHtml(imageryLabel(z))}</b>${imageryDown ? " (indisponible)" : ""}
      <span class="muted">— pas une vue actuelle · ${escapeHtml(imageryCredit(z))}</span>`;
  };
  setBadge();
  const offBadge = scene.onMove(() => setBadge());

  // tiroir « Détails », fermé par défaut
  const drawer = $(".tw-drawer");
  const detailsBtn = $<HTMLButtonElement>(".tw-details");
  const openDrawer = (open = !twin.classList.contains("drawer-open")) => {
    twin.classList.toggle("drawer-open", open);
    detailsBtn.setAttribute("aria-expanded", String(open));
    drawer.setAttribute("aria-hidden", String(!open));
    if (open) drawer.querySelector<HTMLElement>(".tw-drawer-close")?.focus({ preventScroll: true });
  };
  detailsBtn.addEventListener("click", () => openDrawer());
  $(".tw-drawer-close").addEventListener("click", () => { openDrawer(false); detailsBtn.focus(); });
  const onKey = (e: KeyboardEvent) => {
    if (e.key === "Escape" && twin.classList.contains("drawer-open")) { e.stopPropagation(); openDrawer(false); detailsBtn.focus(); }
  };
  window.addEventListener("keydown", onKey, true);
  $(".tw-exit").addEventListener("click", () => store.set({ battle: null }));

  const tipEl = $(".tw-tip");
  const ui: LensUi = {
    drawer: $(".tw-drawer-main"),
    drawerExtra: $(".tw-drawer-fort"),
    legendExtra: $(".tw-legend-extra"),
    setKpis: (html) => { $(".tw-kpis").innerHTML = html; },
    setLegend: (html) => { $(".tw-legend-main").innerHTML = html; },
    setCard(html) {
      const card = $(".tw-card");
      card.hidden = !html;
      card.innerHTML = html ?? "";
    },
    setTitle(title, back = false) {
      $(".tw-ctx").textContent = title;
      $(".tw-exit").hidden = !back;
    },
    tip(html, at) {
      if (!html || !at) { tipEl.hidden = true; return; }
      tipEl.innerHTML = html;
      tipEl.hidden = false;
      tipEl.style.transform = `translate(${Math.round(at.x + 14)}px, ${Math.round(at.y + 14)}px)`;
    },
    openDrawer,
    slot(id, where) {
      const box = $(where === "legend" ? ".tw-layers" : ".tw-drawer-extra");
      const sel = `[data-slot="${CSS.escape(id)}"]`;
      let el = box.querySelector<HTMLElement>(sel);
      if (!el) {
        el = document.createElement("div");
        el.dataset.slot = id;
        box.append(el);
      }
      return el;
    },
  };
  const setDate = (t: string) => { $(".tw-date").textContent = fmtDate(t); };
  setDate(initial.t);

  const nav = $(".tw-lenses");
  nav.innerHTML = lensBar(initial.lens);
  const offToggles = mountToggles($(".tw-layers"), store);
  const timeline = mountTimeline($(".tw-timeline"), store, {
    maxT, firstFrame: dates[0] ?? null,
    density: density(strikes?.days ?? null, loc, MIN_T, maxT, 160),
  });

  // pas d'attente du fond de carte : tiroir et frise n'en dépendent pas
  const ctx: LensContext = { scene, store, frames, ui, meta };
  const lenses: Lens[] = [createFrontLens(), createBattleLens(), createRuUnitsLens(), createAttacksLens(), createLogisticsLens(),
    createFortificationsLens(), createUkraineLens(), createClaimsLens(), ...(opts.extraLenses ?? []).map((f) => f())];
  const teardown = () => {
    window.clearTimeout(basemapTimer);
    window.removeEventListener("keydown", onKey, true);
    offBadge();
    offToggles();
    timeline.destroy();
    lenses.forEach((l) => l.deactivate());
    scene.destroy();
  };
  for (const l of lenses) {
    await l.activate(ctx);
    if (!isCurrent()) { teardown(); return NOOP; }
  }
  twin.classList.toggle("in-battle", !!initial.battle);
  const off = store.subscribe((s: TwinState, prev: TwinState) => {
    if (s.lens !== prev.lens) nav.innerHTML = lensBar(s.lens);
    if (s.t !== prev.t) setDate(s.t);
    if (s.battle !== prev.battle) twin.classList.toggle("in-battle", !!s.battle);
    lenses.forEach((l) => void l.update(s, prev));
  });
  const onPop = () => store.set(parseHash(location.hash, hctx), { replace: true });
  window.addEventListener("popstate", onPop);
  return {
    destroy() {
      off();
      window.removeEventListener("popstate", onPop);
      teardown();
    },
  };
}
