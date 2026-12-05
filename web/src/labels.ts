export function declaredByLabel(d: string): string {
  if (d === "UA") return "selon l'Ukraine";
  if (d === "RU") return "selon la Russie";
  if (d === "independent") return "source indépendante";
  if (d.startsWith("other:")) return `selon ${d.slice(6)}`;
  return d;
}

const nf = new Intl.NumberFormat("fr-FR");
export const fmt = (n: number | null | undefined): string => (n == null ? "—" : nf.format(n));

export function fmtDate(iso: string): string {
  return new Date(iso).toLocaleDateString("fr-FR", { day: "numeric", month: "long", year: "numeric" });
}

export function escapeHtml(s: string): string {
  return s.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]!);
}
