import { loadJSON } from "../data";
import { declaredByLabel, escapeHtml, fmtDate } from "../labels";
import type { View } from "../router";
import { matrix, ORIGIN_LABEL, THEMES, type Actor, type GeoFile, type Highlight, type Theme } from "./geo";

const when = (iso: string) => new Date(iso).toLocaleDateString("fr-FR", { day: "numeric", month: "short" });

export const geoView: View = async (el) => {
  const [file, hl] = await Promise.all([
    loadJSON<GeoFile>("geopolitics/feed.json"),
    loadJSON<{ items: Highlight[] }>("geopolitics/highlights.json"),
  ]);
  if (!file || !file.items.length) {
    el.innerHTML = `<p class="empty">Aucune déclaration collectée pour l'instant.</p>`;
    return;
  }
  const actors = Object.keys(file.actors) as Actor[];
  const m = matrix(file.items, 30);
  const state: { actor?: Actor; theme?: Theme; official?: boolean } = {};
  const errs = Object.keys(file.source_errors);

  el.innerHTML = `
    <div class="page">
      <div class="page-head"><h2>Observatoire géopolitique</h2>
        <p class="src">Déclarations des États et organisations sur la guerre : <b>communiqués officiels</b> (flux en liste blanche : GOV.UK, Conseil de l'UE, MID russe…)
          et <b>déclarations reprises par la presse</b> (GDELT sur de grands médias, fil OSINT). L'acteur et les thèmes sont détectés par mots-clés : à lire comme un tri, pas une analyse.
          ${errs.length ? `<span class="warn">Sources indisponibles à la dernière collecte : ${errs.map(escapeHtml).join(", ")}.</span>` : ""}</p></div>
      ${hl?.items.length ? `<h3>Frise des annonces majeures</h3><ol class="frise">${hl.items.map((h) => `<li><time>${fmtDate(h.date)}</time>
        <span class="badge">${escapeHtml(h.actor === "multi" ? "plusieurs acteurs" : file.actors[h.actor] ?? h.actor)}</span>
        <a href="${escapeHtml(h.source.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(h.title)}</a>${h.note ? ` <span class="muted">— ${escapeHtml(h.note)}</span>` : ""}</li>`).join("")}</ol>` : ""}
      <h3>Qui parle de quoi — 30 derniers jours</h3>
      <table class="tbl matrix"><thead><tr><th>Acteur</th><th class="num">Total</th>${THEMES.map((t) => `<th class="num">${t}</th>`).join("")}</tr></thead><tbody>
        ${actors.map((a) => `<tr><td><button class="link" data-actor="${a}">${escapeHtml(file.actors[a])}</button></td><td class="num">${m[a]?.total ?? 0}</td>
          ${THEMES.map((t) => `<td class="num"><button class="link cell" data-actor="${a}" data-theme="${t}" style="--w:${Math.min(1, (m[a]?.[t] ?? 0) / 10)}">${m[a]?.[t] ?? ""}</button></td>`).join("")}</tr>`).join("")}
      </tbody></table>
      <div class="filters"><span class="muted" id="geo-filter"></span> <label class="muted"><input type="checkbox" id="geo-official"/> communiqués officiels seulement</label>
        <button id="geo-reset">tout afficher</button></div>
      <section id="geo-list"></section>
    </div>`;

  const list = el.querySelector<HTMLElement>("#geo-list")!;
  const render = () => {
    const shown = file.items.filter((i) => (!state.actor || i.actor === state.actor) && (!state.theme || i.themes.includes(state.theme))
      && (!state.official || i.origin === "official"));
    el.querySelector("#geo-filter")!.textContent = `${state.actor ? file.actors[state.actor] : "Tous les acteurs"} · ${state.theme ?? "tous thèmes"} · ${shown.length} déclaration(s)`;
    list.innerHTML = shown.slice(0, 200).map((i) => `<article class="osint-item">
      <header><span class="badge">${escapeHtml(file.actors[i.actor])}</span><span class="badge ${i.origin === "official" ? "ok" : ""}">${ORIGIN_LABEL[i.origin]}</span>
        <span>${escapeHtml(i.source.name)}${i.origin === "official" ? ` · ${declaredByLabel(i.declared_by)}` : ""}</span><time>${when(i.date)}</time></header>
      <h4><a href="${escapeHtml(i.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(i.title)}</a></h4>
      ${i.summary ? `<p>${escapeHtml(i.summary)}</p>` : ""}
      <footer>${i.themes.map((t) => `<span class="tag">${t}</span>`).join("")}</footer></article>`).join("") || `<p class="empty">Rien pour ce filtre.</p>`;
  };
  el.querySelectorAll<HTMLButtonElement>("button[data-actor]").forEach((b) => b.addEventListener("click", () => {
    state.actor = b.dataset.actor as Actor;
    state.theme = (b.dataset.theme as Theme) || undefined;
    render();
  }));
  el.querySelector("#geo-official")!.addEventListener("change", (e) => { state.official = (e.target as HTMLInputElement).checked; render(); });
  el.querySelector("#geo-reset")!.addEventListener("click", () => { state.actor = undefined; state.theme = undefined; render(); });
  render();
};
