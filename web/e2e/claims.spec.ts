import type { Page } from "@playwright/test";
import { expect, test } from "./tiles";

/** « Revendications russes vs carte » : bloc du tiroir (vue d'ensemble, bataille) et couche facultative `claims`. */
function watch(page: Page): string[] {
  const errors: string[] = [];
  page.on("console", (m) => m.type() === "error" && !/Failed to load resource/.test(m.text()) && errors.push(m.text()));
  page.on("pageerror", (e) => errors.push(String(e)));
  return errors;
}
const ready = (page: Page) => expect(page.locator(".tw-drawer-body h2")).toContainText(/\S/, { timeout: 20_000 });

test("tiroir : revendications russes face à la carte, vue d'ensemble puis bataille", async ({ page, tiles }) => {
  test.slow();
  const errors = watch(page);
  await page.goto("/#lens=front&t=2026-12-05");
  await ready(page);
  await page.locator("button.tw-details").click();
  const rc = page.locator(".tw-drawer .tw-rc");
  await expect(rc).toContainText("Revendications russes vs carte");
  await expect(rc).toContainText("déclaré par la Russie (MoD)");
  await expect(rc).toContainText("carte : DeepStateMap");
  await expect(rc.locator(".tw-rc-kpis > div")).toHaveCount(3);
  await expect(rc.locator(".tw-rc-list li")).toHaveCount(10);
  await expect(rc.locator(".tw-rc-list a").first()).toHaveAttribute("href", /^https:\/\/t\.me\/mod_russia\/\d+$/);
  await expect(rc.locator(".tw-rc-badge").first()).toBeVisible();
  await expect(rc.locator(".tw-rc-battles")).toContainText("Kostiantynivka");
  await expect(rc.locator(".tw-rc-unconf")).toContainText("non confirmée par la carte");
  // la couche n'est pas affichée par défaut
  await expect(page.locator("input[data-toggle=claims]")).not.toBeChecked();

  await page.goto("/#lens=front&t=2026-12-05&battle=kostiantynivka");
  await ready(page);
  const b = page.locator(".tw-drawer .tw-rc");
  await expect(b).toContainText("Revendications russes vs carte");
  await expect(b.locator(".tw-rc-battles")).toHaveCount(0);
  await expect(b.locator(".tw-rc-list li").first()).toBeVisible();
  expect(tiles.outside).toEqual([]);
  expect(errors).toEqual([]);
});

test("couche claims : adresse, légende par statut, décochage", async ({ page, tiles }) => {
  test.slow();
  const errors = watch(page);
  await page.goto("/#lens=front&t=2026-12-05&layers=claims");
  await ready(page);
  await expect(page.locator("input[data-toggle=claims]")).toBeChecked();
  const slot = page.locator('.tw-layers [data-slot="claims"]');
  await expect(slot).toContainText("confirmée par la carte");
  await expect(slot).toContainText("non confirmée par la carte");
  await expect(slot).toContainText(/\d+ localités revendiquées en 90 jours/);
  await expect(slot).toContainText("déclaré par la Russie (MoD) · carte : DeepStateMap");
  await page.locator("input[data-toggle=claims]").uncheck();
  await expect(page).not.toHaveURL(/layers=/);
  await expect(slot).toBeHidden();
  expect(tiles.outside).toEqual([]);
  expect(errors).toEqual([]);
});
