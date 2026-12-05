import { escapeHtml } from "./labels";

/** Markdown minimal et sûr (texte échappé d'abord) : titres, paragraphes, listes, gras, italique, liens https. */
export function renderMarkdown(md: string): string {
  const inline = (s: string) =>
    escapeHtml(s)
      .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
      .replace(/\*(.+?)\*/g, "<em>$1</em>")
      .replace(/\[([^\]]+)\]\((https:\/\/[^\s)"]+)\)/g, '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>');
  const out: string[] = [];
  let para: string[] = [];
  let list: string[] = [];
  const flush = () => {
    if (para.length) out.push(`<p>${inline(para.join(" "))}</p>`);
    if (list.length) out.push(`<ul>${list.map((li) => `<li>${inline(li)}</li>`).join("")}</ul>`);
    para = [];
    list = [];
  };
  for (const raw of md.split(/\r?\n/)) {
    const line = raw.trim();
    const h = /^(#{1,3})\s+(.*)$/.exec(line);
    if (!line) flush();
    else if (h) { flush(); const lvl = h[1].length + 2; out.push(`<h${lvl}>${inline(h[2])}</h${lvl}>`); }
    else if (/^[-*]\s+/.test(line)) { if (para.length) { const l = list; list = []; flush(); list = l; } list.push(line.replace(/^[-*]\s+/, "")); }
    else { if (list.length) flush(); para.push(line); }
  }
  flush();
  return out.join("\n");
}
