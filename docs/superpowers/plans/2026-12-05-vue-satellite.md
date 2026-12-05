# Plan — vue satellite immersive (jalon 1-bis)

Conception : `docs/superpowers/specs/2026-12-05-vue-satellite-design.md` (dont les arbitrages du §5.5).
Contexte : jalon 1 (`2026-12-05-jumeau-3d-jalon-1.md`). Exécution en ligne, TDD, un commit par tâche.

Commandes : `ruff check pipeline`, `pytest -q`, `python -m pipeline.validate data` (venv du dépôt) ;
dans `web/` : `npx tsc --noEmit`, `npx vitest run`, `npm run build`, `npm run budget`, `npm run e2e -- --trace off`.

## Task 1 — Pipeline : ligne de contact, avancées/reprises en bataille, précision de la vue d'ensemble

**Files:** Modify `pipeline/collectors/front_frames.py`, `pipeline/schemas/front_frame.schema.json`,
`pipeline/schemas/battle_frames.schema.json`, `pipeline/tests/test_front_frames.py` ; regenerate `data/front/frames/`,
`web/e2e/data/front/frames/` (collecteur réel sur les instantanés de test, batailles kostiantynivka + kramatorsk).

**Interfaces**
- `OVERVIEW = (0.002, 4)` ; repli `(0.005, 4)` si une image dépasse 60 Ko gzip (mesuré sur les données réelles).
- `ukraine_border(oblasts_path) -> BaseGeometry | None` : contour extérieur de l'union des oblasts (fermeture
  morphologique 0,02° pour boucher les interstices), `None` si le fichier manque (pas de soustraction).
- `frontline(occ, border, zone=None) -> BaseGeometry` : `occ.boundary − border.buffer(0.03)` (≈ 2-3 km),
  et, si `zone`, `∩ zone` (la découpe au cercle ne produit donc jamais de faux front). Morceaux gardés : longueur
  ≥ 25 km, ou s'éloignant à plus de 0,1° de la frontière ; anneaux fermés < 10 km écartés (trous minuscules).
- `simplify_lines(geom, tol, dec) -> list` : coordonnées MultiLineString simplifiées/arrondies.
- Image théâtre : `{"date", "layers": {occupied, contested, gained, lost}, "frontline": MultiLineString}`.
- Image bataille : `{"date", "occupied", "contested", "gained", "lost", "frontline"}` (gained/lost = différence
  avec l'image précédente dans la zone ; vides pour la première).

**Tests (rouges d'abord)** : frontline ne longe pas la frontière (carré occupé collé à la frontière d'un faux
`oblasts.geojson` → seul le côté intérieur sort) ; en bataille, aucun point de la ligne sur le cercle de découpe ;
gained/lost bataille ≈ surface du gain ; arrondi à 4 décimales ; schémas valident.

## Task 2 — Scène MapLibre seule : style satellite construit dans le code, API de couches

**Files:** Create `web/src/twin/basemap.ts`, `web/src/twin/basemap.test.ts` ; rewrite `web/src/twin/scene.ts`,
`web/src/twin/scene.test.ts` ; Modify `web/package.json`/`package-lock.json` (retrait `@deck.gl/*`), `web/index.html` (CSP).

**Interfaces**
- `basemap.ts` : `S2_URL`, `ESRI_URL`, `TERRAIN_URL`, `OFM_URL`, `GLYPHS_URL` ; `buildStyle(mode): StyleSpecification`
  (sources `s2`, `esri`, `terrain`, `ofm` ; couches `sat-s2`, `sat-esri` avec fondu 11,5→12,5, `raster-saturation`
  −0,25, `raster-brightness-max` 0,85 ; frontières pays/oblasts ; villes `name:fr` → `name:latin` ; `sky` ;
  `projection` globe→mercator par interpolation de zoom en 3D, mercator en 2D) ; `BEFORE_LABELS` (id de la
  première couche d'étiquettes : les couches de données s'insèrent dessous) ;
  `imageryLabel(zoom, pitch): string` (badge : « Sentinel-2 2024 », « Esri 2019-2023 », ou les deux au-delà de
  11,5 avec caméra inclinée).
- `Scene` : `setSource(id, data)`, `addLayers(specs, before?)`, `removeLayers(ids)`, `addMarker(el, lngLat) → {remove,
  setLngLat}`, `addImage(id, img)`, `project(lngLat) → {x,y}`, `onRender/onMove(fn)`, plus `flyTo`, `camera`,
  `onCamera`, `ready`, `loaded`, `destroy` inchangés. Opérations avant chargement du style mises en file.
  Relief Terrarium actif dès l'ouverture en 3D (1,3), 1,6 en bataille.

**Tests** : `buildStyle` (ids et ordre des couches, sources, fondu, projection 3D/2D, pas de deck.gl), `imageryLabel`,
file d'attente avant `load`, `removeLayers` ignore les absentes, 2D sans relief ni inclinaison, scène vide sans WebGL2.

## Task 3 — Lentille Front : couches natives, cartouches de batailles, légende, tiroir

**Files:** Rewrite `web/src/twin/lenses/front.ts`, `front.test.ts` ; Create `web/src/twin/overlays.ts`,
`overlays.test.ts` ; Modify `web/src/twin/lenses/types.ts` (`LensContext` : `drawer`, `overlay` au lieu de `panel`).

**Interfaces**
- `mpFeature(mp) / mlFeature(ml)` → GeoJSON ; `frontSources(frame, changes)` → `{id: FeatureCollection}` ;
  `FRONT_LAYERS: LayerSpecification[]` (occupé 0,15, contesté hachuré `fill-pattern` + pointillé, gagné/perdu,
  lueur + trait vif de `frontline`, localités `circle` + `symbol` avec collisions).
- `overlays.ts` : `placeCartouches(items: {id, x, y, w, h, priority}[]) → Map<id, "full" | "pin">` (glouton par
  priorité, repli en pastille si chevauchement) ; `battleCartouche(b)` HTML (nom, tendance 4 sem., couleur du camp
  qui avance, « DeepStateMap » comme déclarant).
- Tiroir (vue d'ensemble) : rythme par secteur, localités ayant changé de mains, liste des batailles (boutons
  `data-battle`).

**Tests** : sources vides sans image ; ids/ordre des couches ; frontline alimente la lueur ; `placeCartouches`
replie le moins prioritaire ; cartouche affiche le déclarant.

## Task 4 — Mode bataille : couches A/B en fondu, localités, unités en symboles, cartouche principal

**Files:** Rewrite `web/src/twin/lenses/battle.ts`, `battle.test.ts` ; Modify `web/src/twin/units.ts` (`unitIcon`
renvoie aussi le SVG brut ; `unitFeatures(units, t)`), `units.test.ts`, `frames.ts` (types).

**Interfaces** : `battleSources(frame, b, t, units)`, `battleLayers(slot: "a" | "b")`, `BATTLE_SYMBOL_LAYERS` ;
fondu par `fill-opacity-transition` en alternant les jeux A/B ; `battleKpi(b, t)` → `{status, sinceStart, last4w}`
(km² gagnés/perdus, déclarant DeepStateMap) ; unités via `addImage` + couche `symbol` (`icon-allow-overlap: false`,
collisions avec les étiquettes) ; survol/clic = fiche unité ; tiroir : contrôle de la zone, forces, revendications,
chronologie.

**Tests** : fonctions pures conservées (battleFrame, chronology, claimsVsMap, localityStatusAt) ; `battleKpi` ;
`battleLayers` alterne les ids ; `unitFeatures` positionne les unités présentes à t.

## Task 5 — Coquille : bandeau haut, tiroir « Détails », légende compacte, badge d'imagerie, frise en verre

**Files:** Modify `web/src/twin/shell.ts`, `web/src/style.css`, `web/src/twin/timeline.ts` (classes seulement).

Bandeau flottant (titre, date, 3 chiffres clés avec déclarant, lentilles), tiroir fermé par défaut (bouton
« Détails », Échap ferme), légende compacte bas-gauche, badge d'imagerie + attributions bas-droite.

## Task 6 — E2E sans tiers, budgets

**Files:** Modify `web/e2e/twin.spec.ts` ; Create `web/e2e/tiles.ts` (interception des hôtes EOX, Esri, Terrarium,
OpenFreeMap : tuiles JPEG/PNG/PBF locales générées, style/TileJSON/glyphes de test) ; `web/scripts/budget.mjs` inchangé.

Tests : les 11 existants adaptés (panneau → tiroir/cartouches), + badge d'imagerie et attributions, + aucune requête
vers un tiers non interceptée. `@budget` : Front ≤ 1,5 Mo, bataille ≤ +1 Mo, première image ≤ 6 s.

## Task 7 — Vérification visuelle et réglages

Captures 2x (vue d'ensemble, bataille Kostiantynivka) sur `vite preview` avec données et tuiles réelles ; critique
(lueur sur la ligne de contact seulement, image visible sous le voile rouge, étiquettes françaises sans chevauchement,
relief visible) ; itérations de style.

## Task 8 — Documentation

README (sources d'imagerie, licences, attributions), conception jumeau §8 (« jalon 1-bis livré », écarts, mesures).
