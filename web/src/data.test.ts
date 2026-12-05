import { afterEach, expect, it, vi } from "vitest";
import { loadJSON } from "./data";

afterEach(() => vi.unstubAllGlobals());

it("null si le serveur renvoie la page HTML de repli au lieu du JSON", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => new Response("<!doctype html>", { status: 200, headers: { "content-type": "text/html" } })));
  expect(await loadJSON("absent.json")).toBeNull();
});

it("null sur 404, objet sur JSON", async () => {
  vi.stubGlobal("fetch", vi.fn(async () => new Response("", { status: 404 })));
  expect(await loadJSON("x.json")).toBeNull();
  vi.stubGlobal("fetch", vi.fn(async () => new Response('{"a":1}', { status: 200, headers: { "content-type": "application/json" } })));
  expect(await loadJSON("x.json")).toEqual({ a: 1 });
});
