import { loadJSON, type Meta } from "./data";
import { freshness } from "./freshness";
import { escapeHtml, fmtDate } from "./labels";
import { currentRoute, ROUTES } from "./router";

const COLLECTOR_LABELS: Record<string, string> = {
  front_deepstate: "Front (DeepState)",
  front_isw: "Front (ISW)",
  front_weekly: "Bilan hebdomadaire",
  strikes_airforce: "Frappes (armée de l'air UA)",
};

function banner(meta: Meta, now: Date): string {
  const issues = Object.entries(meta.collectors)
    .map(([name, c]) => {
      const f = freshness(c.last_success, now);
      const label = escapeHtml(COLLECTOR_LABELS[name] ?? name);
      if (c.status === "error") return `<li class="err">${label} : erreur à la dernière collecte</li>`;
      if (f !== "fresh") return `<li class="warn">${label} : données obsolètes</li>`;
      return "";
    })
    .filter(Boolean)
    .join("");
  return `<span>Dernière collecte : ${fmtDate(meta.generated_at)}</span>${issues ? `<ul>${issues}</ul>` : ""}`;
}

function nav(active: string): string {
  return ROUTES.map((r) =>
    r.view
      ? `<a href="#/${r.path}" class="${r.path === active ? "active" : ""}">${r.label}</a>`
      : `<span class="soon" title="Bientôt">${r.label}</span>`,
  ).join("");
}

export async function start(root: HTMLElement): Promise<void> {
  root.innerHTML = `
    <header><h1>Observatoire · guerre en Ukraine</h1><nav></nav></header>
    <div id="banner"></div><main id="view"></main>`;
  const meta = await loadJSON<Meta>("meta.json");
  const view = root.querySelector<HTMLElement>("#view")!;
  if (!meta) {
    view.innerHTML = `<p class="empty">Aucune donnée collectée pour l'instant.</p>`;
    root.querySelector("nav")!.innerHTML = nav("");
    return;
  }
  root.querySelector("#banner")!.innerHTML = banner(meta, new Date());
  const render = async () => {
    const route = currentRoute(location.hash);
    root.querySelector("nav")!.innerHTML = nav(route.path);
    view.innerHTML = "";
    view.className = `view-${route.path}`;
    try {
      await (await route.view!())(view, meta);
    } catch (e) {
      view.innerHTML = `<p class="empty">Erreur d'affichage : ${escapeHtml(String(e))}</p>`;
    }
  };
  window.addEventListener("hashchange", render);
  await render();
}
