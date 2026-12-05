import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "e2e",
  timeout: 30_000,
  use: {
    baseURL: "http://localhost:4173/", trace: "off",
    // WebGL logiciel (pas de carte graphique en CI) : nécessaire à la scène 3D
    launchOptions: { args: ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"] },
  },
  webServer: {
    command: "npx vite build && npx vite preview --port 4173 --strictPort",
    env: { DATA_DIR: "e2e/data", BASE_PATH: "/" },
    url: "http://localhost:4173/",
    reuseExistingServer: false,
    timeout: 60_000,
  },
});
