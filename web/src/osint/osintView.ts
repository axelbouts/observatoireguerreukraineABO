import { loadJSON } from "../data";
import { declaredByLabel, escapeHtml } from "../labels";
import type { View } from "../router";
import { applyFilters, filtersFromHash, TAG_LABEL, type Filters, type OsintFile, type OsintItem, type Tag } from "./feed";

const when = (iso: string) => new Date(iso).toLocaleString("fr-FR", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

function itemHtml(i: OsintItem): string {
  return `<article class="osint-item">
    <header><span class="badge camp-${escapeHtml(i.declared_by)}">${escapeHtml(i.source.name)} · ${declaredByLabel(i.declared_by)}</span>
      <span class="badge ${i.confidence === "confirmé" ? "ok" : ""}">${i.confidence}</span>
      <time>${when(i.date)}</time></header>
    <h4><a href="${escapeHtml(i.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(i.title)}</a></h4>
    ${i.text ? `<p>${escapeHtml(i.text)}</p>` : ""}
    <footer>${i.tags.map((t) => `<span class="tag">${TAG_LABEL[t]}</span>`).join("")}
      ${i.places.map((p) => `<a class="tag place" href="#/osint?place=${encodeURIComponent(p)}">📍 ${escapeHtml(p)}</a>`).join("")}</footer>
  </article>`;
}

function select(name: keyof Filters, label: string, opts: [string, string][], cur?: string): string {
  return `<select data-f="${name}" aria-label="${label}"><option value="">${label}</option>
    ${opts.map(([v, l]) => `<option value="${escapeHtml(v)}"${v === cur ? " selected" : ""}>${escapeHtml(l)}</option>`).join("")}</select>`;
}

export const osintView: View = async (el) => {
  const file = await loadJSON<OsintFile>("osint/feed.json");
  if (!file || !file.items.length) {
    el.innerHTML = `<p class="empty">Aucun élément OSINT collecté pour l'instant.</p>`;
    return;
  }
  const f: Filters = filtersFromHash(location.hash);
  const sources = [...new Map(file.items.map((i) => [i.source_key, i.source.name])).entries()];
  const sectors = [...new Set(file.items.flatMap((i) => i.sectors))].sort();
  const places = [...new Set(file.items.flatMap((i) => i.places))].sort();
  const errs = Object.keys(file.source_errors);

  el.innerHTML = `
    <div class="page">
      <div class="page-head"><h2>Fil OSINT</h2>
        <p class="src">Flux publics en liste blanche (médias, chaînes Telegram), 30 derniers jours, texte brut sans média. Le camp affiché est celui de la source.
          « Confirmé » : même lieu et même thème rapportés par au moins deux sources distinctes en 36 h (heuristique automatique, pas une vérification).
          ${errs.length ? `<span class="warn">Sources en échec à la dernière collecte : ${errs.map(escapeHtml).join(", ")}.</span>` : ""}</p></div>
      <div class="filters osint-filters">
        <input type="search" data-f="q" placeholder="Rechercher…" value="${escapeHtml(f.q ?? "")}"/>
        ${select("source", "Toutes les sources", sources, f.source)}
        ${select("camp", "Tous les camps", [["UA", "selon l'Ukraine"], ["RU", "selon la Russie"], ["independent", "indépendant"]], f.camp)}
        ${select("tag", "Tous les thèmes", (Object.keys(TAG_LABEL) as Tag[]).map((t) => [t, TAG_LABEL[t]]), f.tag)}
        ${select("sector", "Tous les secteurs", sectors.map((s) => [s, s]), f.sector)}
        ${select("place", "Tous les lieux", places.map((s) => [s, s]), f.place)}
        <label><input type="checkbox" data-f="confirmed"${f.confirmed ? " checked" : ""}/> confirmés seulement</label>
      </div>
      <p class="src" id="osint-count"></p>
      <section id="osint-list"></section>
    </div>`;

  const list = el.querySelector<HTMLElement>("#osint-list")!;
  const render = () => {
    const shown = applyFilters(file.items, f);
    el.querySelector("#osint-count")!.textContent = `${shown.length} élément(s) sur ${file.items.length}`;
    list.innerHTML = shown.slice(0, 300).map(itemHtml).join("") || `<p class="empty">Aucun élément pour ces filtres.</p>`;
  };
  el.querySelectorAll<HTMLInputElement | HTMLSelectElement>("[data-f]").forEach((c) =>
    c.addEventListener(c.type === "search" ? "input" : "change", () => {
      const k = c.dataset.f as keyof Filters;
      if (c instanceof HTMLInputElement && c.type === "checkbox") f.confirmed = c.checked || undefined;
      else (f as Record<string, string | undefined>)[k] = c.value || undefined;
      render();
    }));
  render();
};
