/** Écran du jumeau : barre des lentilles, scène plein écran, panneau contextuel, frise. */
import type { BattlesFile } from "../battles/battles";
import type { LocalitiesFile } from "../battles/localities";
import { loadJSON, type Meta } from "../data";
import { escapeHtml, fmtDate } from "../labels";
import type { StrikesFile } from "../strikes/aggregate";
import { createFrameCache } from "./frames";
import { createBattleLens } from "./lenses/battle";
import { createFrontLens } from "./lenses/front";
import type { Lens, LensContext } from "./lenses/types";
import { createScene, hasWebGL2, sceneMode } from "./scene";
import { createStore, parseHash, toHash, type LensId, type TwinState } from "./state";
import { density, MIN_T, mountTimeline } from "./timeline";
import { freshnessIssues } from "../freshness";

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
  none: "Carte indisponible sur cet appareil (WebGL2 requis) : panneau et frise restent utilisables.",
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
      <header class="tw-top">
        <h1><a href="#lens=front">◉ Observatoire</a></h1>
        <nav class="tw-lenses" aria-label="Lentilles"></nav>
        <a class="tw-classic" href="#/synthese">vues classiques</a>
        <span class="tw-fresh"></span>
      </header>
      <div class="tw-scene" id="tw-map"></div>
      <div class="tw-mode" hidden>Mode 2D (WebGL2 indisponible)</div>
      <aside class="tw-panel" aria-label="Panneau contextuel">
        <button class="tw-fold" type="button" aria-expanded="true" aria-label="Replier le panneau">⟩</button>
        <div class="tw-panel-body"></div>
      </aside>
      <div class="tw-timeline"></div>
    </div>`;
  const issues = freshnessIssues(meta, new Date());
  root.querySelector(".tw-fresh")!.innerHTML = `Collecte : ${fmtDate(meta.generated_at)}${issues.length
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

  const mode = sceneMode(hasWebGL2(), new URLSearchParams(location.search).get("mode"));
  const scene = createScene(root.querySelector<HTMLElement>("#tw-map")!, { mode, cam: initial.cam });
  const notice = root.querySelector<HTMLElement>(".tw-mode")!;
  const say = (text: string) => { notice.textContent = text; notice.hidden = !text; };
  say(MODE_NOTICE[scene.mode] ?? "");
  const basemapTimer = scene.mode === "none" ? 0 : window.setTimeout(() => {
    if (!scene.loaded()) say("Fond de carte indisponible pour l'instant : couches et panneau restent affichés.");
  }, BASEMAP_TIMEOUT_MS);
  scene.onCamera((cam) => store.set({ cam }, { replace: true }));

  const panel = root.querySelector<HTMLElement>(".tw-panel-body")!;
  const aside = root.querySelector<HTMLElement>(".tw-panel")!;
  const fold = root.querySelector<HTMLButtonElement>(".tw-fold")!;
  fold.addEventListener("click", () => {
    const open = aside.classList.toggle("folded");
    fold.setAttribute("aria-expanded", String(!open));
    fold.textContent = open ? "⟨" : "⟩";
  });

  const nav = root.querySelector<HTMLElement>(".tw-lenses")!;
  nav.innerHTML = lensBar(initial.lens);
  const timeline = mountTimeline(root.querySelector<HTMLElement>(".tw-timeline")!, store, {
    maxT, firstFrame: dates[0] ?? null,
    density: density(strikes?.days ?? null, loc, MIN_T, maxT, 160),
  });

  // pas d'attente du fond de carte : le panneau et la frise n'en dépendent pas
  const ctx: LensContext = { scene, store, frames, panel, meta };
  const lenses: Lens[] = [createFrontLens(), createBattleLens(), ...(opts.extraLenses ?? []).map((f) => f())];
  const teardown = () => {
    window.clearTimeout(basemapTimer);
    timeline.destroy();
    lenses.forEach((l) => l.deactivate());
    scene.destroy();
  };
  for (const l of lenses) {
    await l.activate(ctx);
    if (!isCurrent()) { teardown(); return NOOP; }
  }
  const off = store.subscribe((s: TwinState, prev: TwinState) => {
    if (s.lens !== prev.lens) nav.innerHTML = lensBar(s.lens);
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
