export interface SourceRef { name: string; url: string }

export interface CollectorMeta {
  status: "ok" | "error";
  last_success: string | null;
  last_attempt: string;
  error: string | null;
  files: string[];
  data_date?: string | null;
}

export interface Meta { generated_at: string; collectors: Record<string, CollectorMeta> }

/** Charge un fichier de /data (même origine). null si absent. */
export async function loadJSON<T>(path: string): Promise<T | null> {
  const res = await fetch(`${import.meta.env.BASE_URL}data/${path}`);
  if (res.status === 404) return null;
  if (!res.ok) throw new Error(`HTTP ${res.status} pour ${path}`);
  // Certains serveurs renvoient la page d'accueil (HTML, 200) pour un fichier absent.
  if ((res.headers.get("content-type") ?? "").includes("text/html")) return null;
  return (await res.json()) as T;
}

/** Charge un fichier texte de /data (Markdown éditorial). null si absent. */
export async function loadText(path: string): Promise<string | null> {
  const res = await fetch(`${import.meta.env.BASE_URL}data/${path}`);
  if (!res.ok || (res.headers.get("content-type") ?? "").includes("text/html")) return null;
  return res.text();
}
