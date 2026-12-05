import { beforeEach, expect, it, vi } from "vitest";

vi.mock("./data", () => ({ loadJSON: vi.fn(async () => null) }));

beforeEach(() => {
  document.body.innerHTML = '<div id="app"></div>';
  location.hash = "";
});

it("renders empty state when meta missing", async () => {
  const { start } = await import("./main");
  await start(document.getElementById("app")!);
  expect(document.body.textContent).toContain("Aucune donnée collectée pour l'instant");
});
