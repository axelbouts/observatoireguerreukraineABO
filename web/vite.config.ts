/// <reference types="vitest/config" />
import { cpSync, existsSync, rmSync } from "node:fs";
import { resolve } from "node:path";
import { defineConfig, type Plugin } from "vite";

// Copie ../data (produit par le pipeline) dans public/data : le site ne lit que ses propres fichiers.
function copyData(): Plugin {
  return {
    name: "copy-data",
    buildStart() {
      const src = resolve(import.meta.dirname, process.env.DATA_DIR ?? "../data");
      const dst = resolve(import.meta.dirname, "public/data");
      rmSync(dst, { recursive: true, force: true });
      if (existsSync(src)) cpSync(src, dst, { recursive: true });
    },
  };
}

export default defineConfig({
  base: process.env.BASE_PATH ?? "/observatoireguerreukraineABO/",
  plugins: [copyData()],
  test: { environment: "jsdom", include: ["src/**/*.test.ts"] },
});
