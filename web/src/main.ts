import { loadJSON, type Meta } from "./data";
import { freshnessIssues } from "./freshness";
import { escapeHtml, fmtDate } from "./labels";
import { currentRoute, ROUTES } from "./router";
import { isTwinHash } from "./twin/state";

function banner(meta: Meta, now: Date): string {
  const issues = freshnessIssues(meta, now).map((i) => `<li class="${i.level}">${escapeHtml(i.text)}</li>`).join("");
  return `<span>Dernière collecte : ${fmtDate(meta.generated_at)}</span>${issues ? `<ul>${issues}</ul>` : ""}`;
}

function nav(active: string): string {
  return `<a href="#lens=front" class="twin-link">◉ Jumeau 3D</a>` + ROUTES.map((r) =>
    r.view
      ? `<a href="#/${r.path}" class="${r.path === active ? "active" : ""}">${r.label}</a>`
      : `<span class="soon" title="Bientôt">${r.label}</span>`,
  ).join("");
}

async function startClassic(root: HTMLElement, meta: Meta | null): Promise<void> {
  root.innerHTML = `
    <header><h1>Observatoire · guerre en Ukraine</h1><nav></nav></header>
    <div id="banner"></div><main id="view"></main>`;
  const view = root.querySelector<HTMLElement>("#view")!;
  if (!meta) {
    view.innerHTML = `<p class="empty">Aucune donnée collectée pour l'instant.</p>`;
    root.querySelector("nav")!.innerHTML = nav("");
    return;
  }
  root.querySelector("#banner")!.innerHTML = banner(meta, new Date());
  const route = currentRoute(location.hash);
  root.querySelector("nav")!.innerHTML = nav(route.path);
  view.className = `view-${route.path}`;
  try {
    await (await route.view!())(view, meta);
  } catch (e) {
    view.innerHTML = `<p class="empty">Erreur d'affichage : ${escapeHtml(String(e))}</p>`;
  }
}

/** Deux formes d'adresse : « #lens=… » (scène 3D, accueil) et « #/page » (vues classiques, jusqu'au jalon 6). */
export async function start(root: HTMLElement): Promise<void> {
  const meta = await loadJSON<Meta>("meta.json");
  let twin: { destroy(): void } | null = null;
  let twinStarting = false;
  let classicHash: string | null = null;
  let generation = 0; // chaque changement de forme d'adresse annule le rendu précédent encore en cours
  const render = async () => {
    const wantTwin = isTwinHash(location.hash) && meta !== null;
    if (wantTwin && (twin || twinStarting)) return; // navigation interne à la scène (popstate)
    if (!wantTwin && classicHash === location.hash) return;
    const gen = ++generation;
    twin?.destroy();
    twin = null;
    twinStarting = false;
    classicHash = null;
    document.body.classList.toggle("twin-mode", wantTwin);
    if (wantTwin) {
      twinStarting = true;
      const { startTwin } = await import("./twin/entry");
      if (gen !== generation) return;
      const t = await startTwin(root, meta!, { isCurrent: () => gen === generation });
      if (gen !== generation) { t.destroy(); return; }
      twin = t;
      twinStarting = false;
    } else {
      classicHash = location.hash;
      await startClassic(root, meta);
    }
  };
  window.addEventListener("hashchange", render);
  await render();
}
