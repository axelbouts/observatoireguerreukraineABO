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

export async function startTwin(root: HTMLElement, meta: Meta, extraLenses: (() => Lens)[] = []): Promise<Twin> {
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
  const dates = idx?.dates ?? [];
  const maxT = dates.at(-1) ?? meta.generated_at.slice(0, 10);
  const hctx = { minT: MIN_T, maxT, battles: (battles?.battles ?? []).map((b) => b.id) };
  const initial = parseHash(location.hash, hctx);
  const store = createStore(initial);
  history.replaceState(null, "", `${location.pathname}${location.search}${toHash(initial)}`);

  const mode = sceneMode(hasWebGL2(), new URLSearchParams(location.search).get("mode"));
  root.querySelector<HTMLElement>(".tw-mode")!.hidden = mode !== "2d";
  const scene = createScene(root.querySelector<HTMLElement>("#tw-map")!, { mode, cam: initial.cam });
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

  await scene.ready;
  const ctx: LensContext = { scene, store, frames, panel, meta };
  const lenses: Lens[] = [createFrontLens(), createBattleLens(), ...extraLenses.map((f) => f())];
  for (const l of lenses) await l.activate(ctx);
  const off = store.subscribe((s: TwinState, prev: TwinState) => {
    if (s.lens !== prev.lens) nav.innerHTML = lensBar(s.lens);
    lenses.forEach((l) => void l.update(s, prev));
  });
  const onPop = () => store.set(parseHash(location.hash, hctx), { replace: true });
  window.addEventListener("popstate", onPop);
  return {
    destroy() {
      off();
      timeline.destroy();
      lenses.forEach((l) => l.deactivate());
      window.removeEventListener("popstate", onPop);
    },
  };
}
