# Jumeau 3D — jalon 1 (scène, état, frise, lentille Front, mode bataille Kostiantynivka) — plan de construction

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** remplacer l'accueil par une scène 3D persistante (globe → théâtre → bataille) pilotée par une frise temporelle et
un état partagé dans l'URL, avec la lentille Front et le mode bataille complet sur Kostiantynivka.

**Architecture:** le pipeline Python pré-calcule des images du front compactes (une par semaine pour le théâtre, un
fichier par bataille découpé autour de la zone) et un fichier de forces par bataille. Le site crée une seule fois une
carte MapLibre (globe + relief Terrarium) surmontée d'un `MapboxOverlay` deck.gl ; un magasin d'état unique (lentille,
date, bataille, couches, caméra) synchronisé avec le hash pilote les couches fournies par la lentille active et le
panneau. Les anciennes pages restent servies sous `#/page`.

**Tech Stack:** Python 3.13 (shapely 2, pyproj, PyYAML, jsonschema, pytest, ruff) ; Vite 8, TypeScript, MapLibre GL
6.21, deck.gl 9.4 (`@deck.gl/core`, `@deck.gl/layers`, `@deck.gl/mapbox`), uPlot, vitest, Playwright.

**Spec:** `docs/superpowers/specs/2026-12-05-jumeau-numerique-3d-design.md`

## Global Constraints

- Site statique : aucun calcul géométrique lourd dans le navigateur ; il ne lit que des fichiers de `data/`.
- Fonds sans clé : style `https://tiles.openfreemap.org/styles/dark` ; relief
  `https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png` (encodage `terrarium`). La CSP de
  `web/index.html` est étendue à `https://s3.amazonaws.com` (img-src et connect-src), rien d'autre.
- deck.gl épinglé en `^9.4.2` ; pas de framework d'interface.
- Chaque chiffre et chaque unité affiche son déclarant (`declaredByLabel`) ; une estimation n'est jamais présentée
  comme un fait ; information jamais portée par la seule couleur (libellé ou forme en plus).
- Couleurs de statut existantes : ukrainienne bleu, contestée gris, occupée rouge (reprendre `LAYER_STYLE`).
- Mode bataille : inclinaison 60°, exagération du relief 1,6, découpe des images à 2× le rayon de la bataille.
- Vitesses de lecture : 1 semaine/s et 1 mois/s ; pas de la frise : 1 jour ; bornes 2022-02-24 → date du dernier
  instantané.
- Fichiers absents ou vides : jamais d'exception visible ; la couche affiche « pas de données à cette date ».
- Repli 2D (projection `mercator`, sans relief ni extrusion) si WebGL2 est absent.
- Texte d'interface en français ; tout texte venant des données passe par `escapeHtml`.
- Commits : messages en français, terminés par les deux lignes d'attribution de la session ; aucun identifiant de
  modèle.
- Budgets bloquants en CI (choix du constructeur, à ajuster au vu des mesures) : JS de la scène ≤ 800 Ko gzip ;
  données chargées par la lentille Front ≤ 1,5 Mo ; mode bataille ≤ 1 Mo de plus ; première image ≤ 6 s en CI
  (WebGL logiciel, approximation de la cible 3 s en 4G mesurée à la main).

## Review Focus

1. URL trafiquée ou périmée (`lens=inconnue`, `battle=supprimée`, `t=2019-01-01`, `t=abc`, `cam=` tronqué) → état
   par défaut pour le seul champ invalide, aucune erreur console. Test : Task 3 `parseHash` ; e2e Task 9.
2. Date de frise sans image (avant le 2022-04-03, ou index absent) → couche vide + mention « pas de données à cette
   date », frise grisée sur la période. Test : Task 4 `frameAt`, Task 6 rendu.
3. Lecture en cours puis changement de bataille, de lentille ou fin de frise → la lecture s'arrête proprement, aucune
   image d'une autre bataille n'est affichée. Test : Task 5 `advance`, Task 7 `battleFrame`.
4. Unité sans date de fin, ou à la date de frise hors de sa période → visible si `start ≤ t` et (`end` nul ou
   `t ≤ end`). Test : Task 2 schéma, Task 7 `unitsAt`.
5. Pas de WebGL2 → repli 2D sans relief, carte utilisable. Test : Task 4 `sceneMode`, e2e Task 9.

---

## Fichiers

Pipeline
- Create `pipeline/collectors/front_frames.py` — images simplifiées du front (théâtre hebdomadaire + par bataille).
- Create `pipeline/collectors/battle_forces.py` — forces par bataille (saisie + relevé OSINT).
- Create `pipeline/schemas/front_frames_index.schema.json`, `front_frame.schema.json`, `battle_frames.schema.json`,
  `battle_forces.schema.json`.
- Create `data/battles/forces.yaml` ; Delete `data/forces/units.yaml`.
- Modify `pipeline/collectors/forces.py` (retirer `units_manual`), `pipeline/run.py`, `pipeline/validate.py`.
- Tests : `pipeline/tests/test_front_frames.py`, `pipeline/tests/test_battle_forces.py`.

Web (`web/src/twin/`)
- `state.ts` — état, analyse et écriture du hash, magasin observable.
- `scene.ts` — carte MapLibre + relief + overlay deck.gl, mode 3D/2D, vols de caméra.
- `frames.ts` — index des images, choix de l'image à une date, cache de chargement.
- `timeline.ts` — logique de frise (pas, lecture, densité) + composant DOM.
- `shell.ts` — gabarit de l'écran (barre, scène, panneau, frise), barre de lentilles, lien « vues classiques ».
- `lenses/types.ts` — contrat d'une lentille.
- `lenses/front.ts` — couches et panneau de la lentille Front.
- `lenses/battle.ts` — mode bataille (couches, forces, chronologie, revendiqué / mesuré).
- `units.ts` — symboles d'unités (SVG) et disposition en grappe.
- Tests `*.test.ts` à côté de chaque module pur.
- Modify `web/src/main.ts`, `web/src/router.ts`, `web/index.html`, `web/package.json`, `web/src/style.css`.
- e2e : `web/e2e/twin.spec.ts`, fixtures `web/e2e/data/front/frames/…`, `web/e2e/data/battles/forces.json`.
- CI : `.github/workflows/ci.yml` (Playwright + budgets), `web/scripts/budget.mjs`.

---

### Task 1: Images du front pré-calculées (pipeline)

**Files:**
- Create: `pipeline/collectors/front_frames.py`, schémas `front_frames_index`, `front_frame`, `battle_frames`
- Modify: `pipeline/run.py` (après `BattlesCollector`), `pipeline/validate.py` (RULES)
- Test: `pipeline/tests/test_front_frames.py`

**Interfaces:**
- Consumes: `data/front/daily/*.geojson` (couches `occupied`, `contested`), `pipeline.collectors.battles.circle`,
  `_week_snapshots` de `pipeline.geo.weekly`, `clean` de `pipeline.geo.normalize`, `data/battles/battles.yaml`.
- Produces (lu par Tasks 4, 6, 7) :
  - `front/frames/index.json` : `{"updated": str, "dates": [str], "battles": {id: {"file": "front/frames/b/<id>.json", "bytes": int}}}`
    (`dates` croissantes, une par semaine, mêmes instantanés que `_week_snapshots`).
  - `front/frames/w/<date>.json` : `{"date": str, "layers": {"occupied": MultiPolygonCoords, "contested": MultiPolygonCoords, "gained": MultiPolygonCoords, "lost": MultiPolygonCoords}}`
    où `gained` = occupé(t) − occupé(semaine précédente) (avancée russe), `lost` = l'inverse ; première semaine : vides.
  - `front/frames/b/<id>.json` : `{"id": str, "bbox": [w,s,e,n], "frames": [{"date": str, "occupied": …, "contested": …}]}`
    (uniquement les semaines ≥ `since` − 26 semaines, découpe au cercle de 2× `radius_km`).
  - `simplify_layer(geom, tolerance: float, decimals: int) -> list` (coordonnées MultiPolygon arrondies).

- [ ] **Step 1: Tests**

```python
def test_overview_frame_is_compact_and_rounded(tmp_path):  # 2 instantanés de fixture
    paths = run_collector(tmp_path)
    f = json.loads((tmp_path / "front/frames/w/2026-11-29.json").read_text())
    assert set(f["layers"]) == {"occupied", "contested", "gained", "lost"}
    assert all(len(str(x).split(".")[-1]) <= 3 for x in flatten(f["layers"]["occupied"]))
    assert (tmp_path / "front/frames/w/2026-11-29.json").stat().st_size < 60_000

def test_gained_is_difference_between_weeks(tmp_path):
    # fixture : la semaine 2 ajoute un carré de ~10 km² à l'occupé
    gained = shape({"type": "MultiPolygon", "coordinates": frame(tmp_path, "2026-12-06")["layers"]["gained"]})
    assert 8 < km2(gained) < 12

def test_battle_file_clipped_to_twice_radius(tmp_path):
    b = json.loads((tmp_path / "front/frames/b/kostiantynivka.json").read_text())
    assert b["frames"][0]["date"] >= "2024-04-01"   # since 2024-10-01 − 26 semaines
    for fr in b["frames"]:
        assert shape(mp(fr["occupied"])).within(circle(37.68, 48.53, 32.5))

def test_index_lists_dates_and_battles(tmp_path): ...  # dates triées, battles[id]["bytes"] == taille réelle
def test_frames_validate_against_schemas(tmp_path): ...  # validate.RULES couvre les 3 formes
```

- [ ] **Step 2: Lancer** `pytest pipeline/tests/test_front_frames.py -q` → échec (module absent).
- [ ] **Step 3: Implémenter** `FrontFramesCollector` (`name = "front_frames"`). Théâtre : `shapely.simplify(tol=0.01)`,
  3 décimales ; bataille : `tol=0.0005`, 4 décimales, `intersection` avec `circle(..., 2*radius_km)`. Ne réécrire un
  fichier hebdomadaire que s'il manque (les instantanés passés ne changent pas) ; supprimer les fichiers dont la date
  n'est plus dans l'index. Ruff : ajouter le fichier aux ignores E501 seulement si nécessaire.
- [ ] **Step 4: Lancer** les tests, puis `python -m pipeline.run --data-dir data --only front_frames` (ou l'appel
  direct équivalent) et `python -m pipeline.validate data` → OK ; contrôler `du -sh data/front/frames` (cible :
  < 15 Mo au total, < 60 Ko par semaine) et noter les chiffres dans le message de commit.
- [ ] **Step 5: Commit** « Images du front pré-calculées pour l'animation » (code, schémas, tests, données produites).

### Task 2: Forces par bataille (saisie + relevé OSINT) et données de Kostiantynivka

**Files:**
- Create: `pipeline/collectors/battle_forces.py`, `pipeline/schemas/battle_forces.schema.json`, `data/battles/forces.yaml`
- Delete: `data/forces/units.yaml` ; Modify: `pipeline/collectors/forces.py` (retirer `units_manual` et la lecture de
  units.yaml), schéma de `forces/by_sector.json`, `web/src/map/sectorPanel.ts` (retirer l'affichage `units_manual`),
  `pipeline/run.py`, `pipeline/validate.py`
- Test: `pipeline/tests/test_battle_forces.py`

**Interfaces:**
- Consumes: `find_units` de `forces.py`, `data/osint/feed.json`, `data/battles/battles.yaml`.
- `forces.yaml` : `items: [{battle, side: UA|RU, unit, kind, echelon, anchor: [lon, lat], anchor_label, start, end|null, confidence: confirmée|probable|signalée, source: {name, url}, note?}]`
  - `kind` ∈ `mécanisé, assaut, aéroporté, infanterie de marine, motorisé, blindé, artillerie, drones, défense territoriale, garde nationale, autre`
  - `echelon` ∈ `bataillon, régiment, brigade, division, corps, armée`
- Produces (lu par Task 7) : `battles/forces.json` :
  `{"updated": str, "battles": {id: [{"side", "unit", "kind", "echelon", "anchor", "anchor_label", "start", "end", "confidence", "declared_by", "source", "origin": "saisie"|"osint", "note"?}]}}`
  - `declared_by` : pour une unité russe, camp de la source (`UA`, `RU` ou `independent`) déduit de `source.name` via
    une table `SOURCE_SIDE` ; pour une saisie, champ obligatoire dans le YAML (`declared_by`).
  - entrées OSINT : items du fil dont le titre ou le texte cite une localité clé de la bataille, sur 30 jours ;
    `confidence: "signalée"`, `anchor` = la localité citée, `start = end = ` date de l'item ; dédoublonnées contre
    les saisies (même `unit` normalisée → la saisie l'emporte).

- [ ] **Step 1: Tests**

```python
def test_manual_entry_validated_and_kept(tmp_path): ...  # entrée valide → présente, origin "saisie"
def test_entry_outside_battle_circle_rejected(tmp_path):
    with pytest.raises(ValueError, match="hors de la zone"): load_manual(...)  # ancre à > radius_km du centre
def test_end_before_start_rejected(tmp_path): ...
def test_osint_unit_attached_to_battle_by_locality(tmp_path):
    # item « 93 ОМБр під Костянтинівкою » → battles["kostiantynivka"] contient unit "93 ОМБр", side UA, origin osint
def test_manual_wins_over_osint_duplicate(tmp_path): ...
def test_forces_json_matches_schema(tmp_path): ...
```

- [ ] **Step 2: Lancer** → échec. **Step 3: Implémenter** `BattleForcesCollector` (`name = "battle_forces"`), lancé
  après `OsintCollector`. Comparer les localités en minuscules sans accents, formes UA/RU/translittération FR
  (`Костянтинівк`, `Константиновк`, `Kostiantynivk`, `Droujkivk|Дружківк|Дружковк`…) via un champ facultatif
  `aliases` ajouté aux localités de `battles.yaml`.
- [ ] **Step 4: Saisir Kostiantynivka** dans `forces.yaml` : au moins 6 unités UA et 4 RU présentes depuis 2025,
  chacune avec lien vérifié (ouvert pendant la saisie : canal Telegram de la brigade, état-major, DeepState,
  ministère russe, presse), date de début, `end` si l'unité a été relevée, confiance selon la règle de la section 7
  de la conception. Ne rien saisir qu'on ne peut sourcer ; noter dans `note` ce qui reste incertain. Une recherche
  web peut servir de point d'entrée, la source retenue est la page lue.
- [ ] **Step 5: Lancer** `pytest -q`, `ruff check pipeline`, le collecteur sur `data/`, `python -m pipeline.validate data`.
- [ ] **Step 6: Commit** « Forces par bataille : saisie sourcée (Kostiantynivka) et relevé OSINT ».

### Task 3: État central et URL

**Files:** Create `web/src/twin/state.ts`, `web/src/twin/state.test.ts`

**Interfaces:**
- Produces :
  ```ts
  export type LensId = "ensemble" | "front" | "frappes" | "energie" | "aide" | "hybride" | "pertes" | "diplomatie";
  export interface Camera { lon: number; lat: number; zoom: number; pitch: number; bearing: number }
  export interface TwinState { lens: LensId; t: string; battle: string | null; layers: string[]; cam: Camera | null }
  export const DEFAULT_LENS: LensId = "front";
  export function parseHash(hash: string, ctx: { minT: string; maxT: string; battles: string[] }): TwinState;
  export function toHash(s: TwinState): string;            // "#lens=front&t=2026-11-30&battle=…&layers=a,b&cam=lon,lat,z,p,b"
  export function isTwinHash(hash: string): boolean;       // true pour "", "#", "#lens=…" ; false pour "#/frappes"
  export interface Store { get(): TwinState; set(p: Partial<TwinState>, opts?: { replace?: boolean }): void; subscribe(fn: (s: TwinState, prev: TwinState) => void): () => void }
  export function createStore(initial: TwinState, win?: Pick<Window, "history" | "location">): Store;
  ```
  `set` écrit le hash avec `history.replaceState` quand `replace` (frise en lecture, caméra) et `pushState` sinon
  (changement de lentille ou de bataille) ; `cam` arrondie (4 décimales lon/lat, 2 zoom, 0 pitch/bearing).

- [ ] **Step 1: Tests** — aller-retour `parseHash(toHash(s)) == s` ; `t` absent → `maxT` ; `t` hors bornes ou mal formé
  → borne la plus proche / `maxT` ; `lens=inconnue` → `front` (lentilles non construites au jalon 1 → `front` aussi,
  via `BUILT_LENSES`) ; `battle` inconnue → `null` ; `cam=1,2` tronqué → `null` ; `isTwinHash("#/pertes") === false` ;
  `subscribe` reçoit `(s, prev)` et le désabonnement fonctionne ; `set({t}, {replace: true})` appelle `replaceState`.
- [ ] **Step 2: Lancer** `npx vitest run src/twin/state.test.ts` → échec. **Step 3: Implémenter.** **Step 4:** PASS.
- [ ] **Step 5: Commit** « Jumeau : état central synchronisé avec l'URL ».

### Task 4: Scène persistante (MapLibre globe + relief + deck.gl) et chargeur d'images

**Files:**
- Create `web/src/twin/scene.ts`, `web/src/twin/frames.ts`, `web/src/twin/frames.test.ts`, `web/src/twin/scene.test.ts`
- Modify `web/package.json` (`@deck.gl/core`, `@deck.gl/layers`, `@deck.gl/mapbox` `^9.4.2`), `web/index.html` (CSP)

**Interfaces:**
- Consumes: Task 1 (`front/frames/index.json`, `w/<date>.json`, `b/<id>.json`), `loadJSON`.
- Produces :
  ```ts
  // frames.ts
  export interface FramesIndex { updated: string; dates: string[]; battles: Record<string, { file: string; bytes: number }> }
  export interface OverviewFrame { date: string; layers: Record<"occupied"|"contested"|"gained"|"lost", number[][][][]> }
  export interface BattleFrames { id: string; bbox: [number, number, number, number]; frames: { date: string; occupied: number[][][][]; contested: number[][][][] }[] }
  export function frameAt(dates: string[], t: string): string | null;   // dernière date ≤ t, null si t < dates[0]
  export function createFrameCache(load?: typeof loadJSON): { index(): Promise<FramesIndex | null>; overview(date: string): Promise<OverviewFrame | null>; battle(id: string): Promise<BattleFrames | null> };
  // scene.ts
  export type SceneMode = "3d" | "2d";
  export function sceneMode(gl2: boolean, forced?: string | null): SceneMode;   // forced = ?mode=2d (tests e2e)
  export interface Scene { map: maplibregl.Map; mode: SceneMode; setLayers(owner: string, layers: Layer[]): void; flyTo(cam: Partial<Camera>, opts?: { duration?: number; terrain?: number }): void; onCamera(fn: (c: Camera) => void): void; ready: Promise<void> }
  export function createScene(container: HTMLElement, opts: { mode: SceneMode; cam: Camera | null }): Scene;
  ```
  `setLayers(owner, …)` remplace les couches d'un propriétaire (`"lens"`, `"battle"`) et pousse l'union à l'overlay ;
  `flyTo` avec `terrain` règle `setTerrain({source, exaggeration})` (1 hors bataille, 1,6 en bataille ; aucun relief
  en 2D). Globe (`projection: {type: "globe"}`) à l'ouverture, caméra par défaut centrée sur l'Ukraine
  (lon 31.5, lat 48.6, zoom 5.2). Attribution : OSM/ODbL, OpenFreeMap, DeepStateMap, ISW, NASA FIRMS, Kiel, AWS
  Terrain Tiles. `performance.mark("twin:first-frame")` au premier événement `idle`.

- [ ] **Step 1: Tests** — `frameAt` : avant la première date → `null`, entre deux dates → la précédente, après la
  dernière → la dernière ; cache : deux appels `overview(d)` → un seul chargement ; index absent → `null` sans
  exception ; `sceneMode(false) === "2d"`, `sceneMode(true, "2d") === "2d"`, `sceneMode(true) === "3d"`.
- [ ] **Step 2–4:** échec → implémentation → PASS (`npx vitest run src/twin`). `npm run build` passe.
- [ ] **Step 5: Commit** « Jumeau : scène 3D persistante et chargeur d'images du front ».

### Task 5: Frise temporelle

**Files:** Create `web/src/twin/timeline.ts`, `web/src/twin/timeline.test.ts`

**Interfaces:**
- Consumes: `Store` (Task 3), `strikes/daily.json` (`days[].date`, `launched.drones + launched.missiles`),
  `front/localities.json` (`weeks[].snapshot`, `changes` non `reverted`) — chacun facultatif.
- Produces :
  ```ts
  export const MIN_T = "2022-02-24";
  export type Speed = "week" | "month";                       // 1 semaine/s, 1 mois/s
  export function advance(t: string, speed: Speed, dtMs: number, maxT: string): { t: string; ended: boolean };
  export function density(strikes: StrikeDay[] | null, loc: LocalitiesFile | null, minT: string, maxT: string, bins: number): { strikes: number[]; localities: number[] };
  export function noDataRanges(firstFrame: string | null, minT: string, maxT: string): [string, string][];
  export function mountTimeline(el: HTMLElement, store: Store, opts: { maxT: string; firstFrame: string | null; density: ReturnType<typeof density> }): { stop(): void };
  ```
  Le composant : bouton lecture/pause (`aria-label`), choix de vitesse, curseur `input[type=range]` au pas d'un jour,
  date affichée (`fmtDate`), histogramme SVG des deux densités, zones sans données grisées. Lecture : `requestAnimationFrame`,
  `store.set({t}, {replace: true})`, arrêt à `ended` ; toute modification de `lens` ou `battle` par un autre acteur
  arrête la lecture. Touches ← → (±1 jour), Maj+← → (±1 semaine), espace (lecture).

- [ ] **Step 1: Tests** — `advance("2026-11-01","week",1000,max)` → `2026-11-08` ; à `maxT` → `ended: true` et `t = maxT` ;
  `density` somme bien par case et tolère `null` ; `noDataRanges("2022-04-03", …)` → `[["2022-02-24","2022-04-02"]]` ;
  DOM (jsdom) : changer de bataille via le store pendant la lecture appelle l'arrêt.
- [ ] **Step 2–4:** échec → implémentation → PASS.
- [ ] **Step 5: Commit** « Jumeau : frise temporelle avec lecture et densité d'événements ».

### Task 6: Coquille, routage et lentille Front

**Files:**
- Create `web/src/twin/shell.ts`, `web/src/twin/lenses/types.ts`, `web/src/twin/lenses/front.ts`, `web/src/twin/lenses/front.test.ts`
- Modify `web/src/main.ts`, `web/src/router.ts`, `web/src/style.css`

**Interfaces:**
- Consumes: Tasks 3–5 ; `sectorTempo` (`front/tempo.ts`), `byIntensity`, `tempoLabel` (`battles/battles.ts`),
  `solid` (`battles/localities.ts`), `LAYER_STYLE`.
- Produces :
  ```ts
  // lenses/types.ts
  export interface LensContext { scene: Scene; store: Store; frames: ReturnType<typeof createFrameCache>; panel: HTMLElement; meta: Meta }
  export interface Lens { id: LensId; label: string; activate(ctx: LensContext): Promise<void>; update(s: TwinState, prev: TwinState): Promise<void>; deactivate(): void }
  // lenses/front.ts
  export function frontLayers(frame: OverviewFrame | null, changes: Change[], t: string): Layer[];   // ids: "front-occupied", "front-contested", "front-gained", "front-lost", "front-localities"
  export const frontLens: Lens;
  // shell.ts
  export async function startTwin(root: HTMLElement, meta: Meta): Promise<void>;
  ```
  - `main.ts` : si `isTwinHash(location.hash)` → `startTwin`, sinon l'ancien rendu (inchangé). Le passage de l'un à
    l'autre se fait par rechargement de la vue (`hashchange`), la scène est créée une seule fois par session.
  - `router.ts` : la route `accueil` est renommée `synthese` (vue classique conservée) ; `#/accueil` est redirigé
    vers `#lens=front`.
  - Barre de lentilles : Front actif ; les lentilles non construites au jalon 1 renvoient vers leur vue classique
    (Frappes → `#/frappes`, Pertes → `#/pertes`, Hybride → `#/hybride`, Diplomatie → `#/geopolitique`, Ensemble →
    `#/synthese`) avec la mention « vue classique ». Lien « vues classiques » dans
    la barre. Bannière de fraîcheur reprise de `main.ts` (extraire `banner()` dans `freshness.ts` pour la partager).
  - Lentille Front : occupé (rouge sombre, extrusion 2 000 m en 3D), contesté (gris hachuré par motif), gains de la
    semaine (`gained` rouge vif, `lost` bleu, chacun avec libellé dans la légende), localités ayant changé de mains
    dans la semaine de `t` (marqueurs `ScatterplotLayer` + nom au survol). Panneau : rythme par secteur
    (`sectorTempo`), liste des localités de la semaine, liste des batailles triées par `byIntensity` — clic →
    `store.set({battle: id})`. Sans image à `t` : couches vides + « pas de données à cette date » dans la légende.
  - Mise en page : panneau à droite (≥ 900 px) translucide et repliable, volet bas sur mobile ; tout texte de données
    via `escapeHtml`.

- [ ] **Step 1: Tests** — `frontLayers(null, [], t)` → couches vides et `layers[i].props.data` vide sans exception ;
  `frontLayers(frame, changes, t)` → cinq couches aux ids ci-dessus, `front-localities` ne garde que les changements
  `!reverted` de la semaine de `t` ; `currentRoute("#/accueil")` ne plante pas (redirigé) ; `isTwinHash("")`.
- [ ] **Step 2–4:** échec → implémentation → PASS ; `npm run build` ; vérification visuelle `npm run dev` + capture
  Playwright (deviceScaleFactor 1) de la lentille Front à `t=2026-11-30`.
- [ ] **Step 5: Commit** « Jumeau : la scène devient l'accueil, lentille Front ».

### Task 7: Mode bataille

**Files:**
- Create `web/src/twin/lenses/battle.ts`, `web/src/twin/lenses/battle.test.ts`, `web/src/twin/units.ts`, `web/src/twin/units.test.ts`

**Interfaces:**
- Consumes: `BattleFrames` (Task 4), `battles/forces.json` (Task 2), `battles/battles.json` (`Battle`, `Locality`),
  `firms/fires.json` (`FiresFile`), `osint` de la bataille, `declaredByLabel`.
- Produces :
  ```ts
  // units.ts
  export interface Unit { side: "UA" | "RU"; unit: string; kind: string; echelon: string; anchor: [number, number]; anchor_label: string; start: string; end: string | null; confidence: "confirmée" | "probable" | "signalée"; declared_by: string; source: { name: string; url: string }; origin: "saisie" | "osint"; note?: string }
  export function unitsAt(units: Unit[], t: string): Unit[];
  export function layoutUnits(units: Unit[], spacingKm?: number): { unit: Unit; position: [number, number] }[];  // grappe : même ancre → anneau de rayon spacingKm (défaut 1,2), ordre stable par unité
  export function unitIcon(u: Pick<Unit, "side" | "kind" | "echelon" | "confidence">): { id: string; url: string; width: 48; height: 48 };  // SVG data-URL : cadre rectangle UA bleu / losange RU rouge, signe d'échelon (II, III, X, XX, XXX), lettre de type ; trait pointillé si « signalée »
  // lenses/battle.ts
  export function battleFrame(bf: BattleFrames | null, battleId: string, t: string): BattleFrames["frames"][number] | null;  // null si bf.id ≠ battleId
  export function localityStatusAt(l: Locality, t: string): Status | null;
  export function chronology(b: Battle, fires: FiresFile | null, t: string): { date: string; kind: "localité" | "osint" | "feu"; text: string; declared_by: string; url?: string }[];  // ≤ t, du plus récent au plus ancien
  export function claimsVsMap(b: Battle): { date: string; claim: string; declared_by: string; locality: string; status_on_map: Status | null; url: string }[];
  export const battleLens: Lens;
  ```
  - Entrée : `store.battle` non nul (depuis la lentille Front ou l'URL) → `flyTo({center, zoom ≈ 10.5, pitch: 60}, {terrain: 1.6, duration: 2500})`,
    chargement de `b/<id>.json` ; sortie (bouton « ← théâtre » ou `Échap`) → retour à la caméra précédente et
    `battle: null`.
  - Couches : image à `t` (occupé extrudé 600 m, contesté hachuré) avec fondu de 300 ms à chaque changement d'image ;
    localités clés colorées par `localityStatusAt` avec libellé de statut ; unités `IconLayer` via `layoutUnits(unitsAt(...))` ;
    clic sur une unité → fiche (désignation, type, échelon, période, confiance, déclarant, lien source). Mention
    permanente : « Positions indicatives par secteur, pas de positions précises. Unités russes : surtout de sources
    ukrainiennes. »
  - Panneau : courbe uPlot occupé/contesté (`series`) avec curseur à `t` ; rythme (`tempoLabel(tempo_4w)`) ;
    chronologie ; encadré « revendiqué / mesuré » (`claimsVsMap` : item OSINT qui annonce une prise ou une libération
    d'une localité clé — motifs `взял|занял|освобод|захопил|звільн|captur|liberat|took` — face au statut de la
    localité sur la carte à la date de l'item) ; liste des forces par camp.
  - Lecture : si `t < since` à l'entrée, la frise se place à `since` ; lecture rejoue depuis là.

- [ ] **Step 1: Tests**
  ```ts
  it("unitsAt garde les unités en cours et respecte end", ...);        // end null → visible ; t > end → masquée ; t < start → masquée
  it("layoutUnits disperse les unités d'une même ancre", ...);         // 3 unités même ancre → 3 positions distinctes à ≈1,2 km de l'ancre
  it("unitIcon distingue camp et confiance sans la couleur seule", ...); // url RU contient un losange (polygon) ; « signalée » → stroke-dasharray
  it("battleFrame refuse l'image d'une autre bataille", ...);         // bf.id "pokrovsk", battleId "kostiantynivka" → null
  it("localityStatusAt suit l'historique", ...);                       // Kostiantynivka : 2026-11-28 → ukrainienne ; 2026-11-29 → contestée ; avant la 1re date → null
  it("chronology mêle localités, OSINT et feux de la zone, triés", ...); // feu hors 2× rayon exclu
  it("claimsVsMap confronte l'annonce au statut carte", ...);          // « ВС РФ освободили Ильиновку » 2026-10-01 → status_on_map de Ilinivka à cette date
  ```
- [ ] **Step 2–4:** échec → implémentation → PASS ; capture Playwright du mode bataille Kostiantynivka à
  `t=2026-11-30` (3D) relue avant commit.
- [ ] **Step 5: Commit** « Jumeau : mode bataille (front animé, localités, forces, chronologie) ».

### Task 8: Repli 2D et accessibilité clavier

**Files:** Modify `web/src/twin/scene.ts`, `web/src/twin/shell.ts`, `web/src/style.css` ; Test `web/src/twin/scene.test.ts`

**Interfaces:** Consumes `sceneMode`, `Scene`. Produces : en 2D, `projection: "mercator"`, pas de `setTerrain`,
extrusions à 0, pitch maximal 0 ; bandeau discret « Mode 2D (WebGL2 indisponible) ». Paramètre `?mode=2d` reconnu
pour les tests.

- [ ] **Step 1: Tests** — en 2D, `flyTo({pitch: 60}, {terrain: 1.6})` n'appelle pas `setTerrain` et force `pitch: 0`
  (carte simulée) ; les couches de la lentille Front et de la bataille ont `extruded: false` en 2D.
- [ ] **Step 2–4:** échec → implémentation → PASS. Focus visible sur lentilles, frise, panneau ; `Échap` quitte la bataille.
- [ ] **Step 5: Commit** « Jumeau : repli 2D sans WebGL2 ».

### Task 9: Parcours de bout en bout, budgets et CI

**Files:**
- Create `web/e2e/twin.spec.ts`, `web/scripts/budget.mjs`, fixtures `web/e2e/data/front/frames/{index.json,w/2026-11-29.json,w/2026-12-06.json,b/kostiantynivka.json}`, `web/e2e/data/battles/forces.json`
- Modify `.github/workflows/ci.yml` (job `web` : `npx playwright install --with-deps chromium`, `npm run e2e -- --trace off`, `node scripts/budget.mjs`), `web/package.json` (script `budget`), e2e existants (l'accueil classique a changé d'adresse)

**Interfaces:** Consumes tout le jalon. `budget.mjs` : lit `dist/assets/*.js`, somme gzip des fragments chargés par
l'entrée de la scène, échoue au-delà de 800 Ko ; l'e2e mesure les octets `data/` reçus par lentille (≤ 1,5 Mo Front,
≤ +1 Mo bataille, sur les données réelles via `DATA_DIR=../data` dans un test étiqueté `@budget`) et
`performance.getEntriesByName("twin:first-frame")` ≤ 6 000 ms.

- [ ] **Step 1: Tests e2e**
  - `/` → scène visible, lentille Front active, aucune erreur console.
  - clic sur « Kostiantynivka » dans le panneau → URL contient `battle=kostiantynivka`, fiche d'unité ouvrable,
    chronologie non vide.
  - lecture de la frise 2 s → la date affichée avance, l'URL suit ; `Échap` → retour au théâtre.
  - URL partagée `#lens=front&t=2026-11-30&battle=kostiantynivka` rechargée → même état.
  - URL invalide `#lens=zzz&t=abc&battle=nope` → lentille Front, date max, pas de bataille, aucune erreur console.
  - `?mode=2d` → bandeau « Mode 2D », carte affichée.
  - `#/pertes` → vue classique inchangée ; lien « vues classiques » présent.
  - `@budget` : octets de données et première image dans les budgets.
- [ ] **Step 2:** `npm run e2e -- --trace off` → les nouveaux tests échouent avant correction des écarts, puis passent ;
  les 7 tests existants passent (adapter ceux qui visaient l'ancien accueil).
- [ ] **Step 3:** `npm test`, `npm run build`, `node scripts/budget.mjs`, `pytest -q`, `ruff check pipeline`,
  `python -m pipeline.validate data` → tout vert.
- [ ] **Step 4: Commit** « Jumeau : parcours e2e, budgets de performance et Playwright en CI ».

### Task 10: Documentation et livraison du jalon

**Files:** Modify `README.md` (nouvelle navigation, sources du relief, `forces.yaml` et ses règles de saisie),
`docs/superpowers/specs/2026-12-05-jumeau-numerique-3d-design.md` (section 7 : « jalon 1 livré le … », écarts éventuels).

- [ ] **Step 1:** Mettre à jour les deux documents ; rappeler les mesures (poids des images, budgets mesurés en CI).
- [ ] **Step 2:** Commit « Jumeau : jalon 1 documenté » puis `git push -u origin claude/peaceful-wright-48lc8x`.
- [ ] **Step 3:** Montrer à l'utilisateur deux captures (théâtre, bataille), l'adresse GitHub Pages, et lui demander
  une mesure de fluidité sur son portable et son téléphone (cible 60 / 30 i/s) avant le jalon 2.

---

**Hors jalon 1 (prochains plans) :** lentille Ensemble et bandeau d'indicateurs (`summary.json`), recherche de lieu ;
Frappes et zones de lancement ; Énergie et Aide (aide par donateur et par mois) ; Hybride, Pertes, Diplomatie, couche
OSINT ; suppression des anciennes pages ; forces des sept autres batailles.
