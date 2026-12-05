// Budget du code de la scène : somme compressée (gzip) des fragments JS chargés pour ouvrir le jumeau.
// Échoue au-delà de 800 Ko. À lancer après `npm run build`.
import { readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { gzipSync } from "node:zlib";

const LIMIT = 800 * 1024;
const dist = new URL("../dist/", import.meta.url).pathname;
const html = readFileSync(join(dist, "index.html"), "utf8");
const assets = join(dist, "assets");
const files = readdirSync(assets).filter((f) => f.endsWith(".js"));

// fragments importés (statiquement) à partir d'un point d'entrée, en suivant les import "./x.js"
function closure(start) {
  const seen = new Set();
  const todo = [start];
  while (todo.length) {
    const f = todo.pop();
    if (seen.has(f) || !files.includes(f)) continue;
    seen.add(f);
    const src = readFileSync(join(assets, f), "utf8");
    for (const m of src.matchAll(/(?:import|from)\s*["']\.\/([\w.-]+\.js)["']/g)) todo.push(m[1]);
  }
  return seen;
}

const entry = html.match(/assets\/([\w.-]+\.js)/)[1];
const twin = files.find((f) => /^entry-/.test(f));
if (!twin) throw new Error("fragment de la scène (twin/entry) introuvable");
const set = new Set([...closure(entry), ...closure(twin)]);
let total = 0;
for (const f of set) {
  const n = gzipSync(readFileSync(join(assets, f))).length;
  total += n;
  console.log(`${f.padEnd(40)} ${(n / 1024).toFixed(1).padStart(8)} Ko`);
}
console.log(`Total scène : ${(total / 1024).toFixed(1)} Ko gzip (budget ${LIMIT / 1024} Ko)`);
if (total > LIMIT) { console.error("Budget dépassé"); process.exit(1); }
