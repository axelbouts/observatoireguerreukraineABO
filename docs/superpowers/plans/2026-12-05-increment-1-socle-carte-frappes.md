# Incrément 1 — Socle, carte du front, frappes — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Pipeline quotidien qui collecte le front (DeepState + ISW) et les frappes (bilans armée de l'air UA), produit des JSON validés dans `/data`, et site statique (carte hebdomadaire + page frappes) déployé sur GitHub Pages.

**Architecture:** Collecteurs Python isolés (`pipeline/collectors/*`) appelés par `python -m pipeline.run`, chacun écrit sous `data/<module>/` et rapporte son statut dans `data/meta.json`. Un workflow cron commit les données puis déclenche le déploiement. Le front Vite/TS ne lit que `/data` copié dans `web/public/data` au build.

**Tech Stack:** Python 3.12, httpx, shapely 2, pyproj, jsonschema, PyYAML, pytest, ruff · Node 22, Vite, TypeScript, MapLibre GL, uPlot, Vitest, Playwright (smoke).

**Spec:** `docs/superpowers/specs/2026-12-05-observatoire-ukraine-design.md`

**Hors périmètre de cet incrément** (spec §6.2, reportés) :
- frappes ukrainiennes en Russie selon le MoD russe et l'État-major UA → incrément 5 (géopolitique et communiqués) ;
- frappes géolocalisées sur la carte (ACLED / OSINT) → incrément 4 (OSINT).

## Global Constraints

- Chaque enregistrement publié porte `source` `{name, url}`, `declared_by` ∈ `UA | RU | independent | other:<ISO2>`, `date` (ISO 8601).
- Libellés UI : « selon l'Ukraine » (`UA`), « selon la Russie » (`RU`), « source indépendante » (`independent`).
- Aucun appel réseau tiers depuis le navigateur, sauf les tuiles du fond de carte (OpenFreeMap). CSP : `default-src 'self'; img-src 'self' data: https://tiles.openfreemap.org; connect-src 'self' https://tiles.openfreemap.org; style-src 'self' 'unsafe-inline'; worker-src 'self' blob:`.
- Réseau côté pipeline : HTTPS uniquement, hôte présent dans `pipeline/sources.yaml`, timeout 30 s, taille max 50 Mo par réponse.
- L'échec d'un collecteur n'interrompt pas les autres. La dernière donnée valide est conservée et `meta.json` passe le collecteur en `error`.
- Snapshots du front simplifiés à une tolérance de ~50 m (0.0005°). Au-delà de 365 jours, on ne garde que le snapshot du lundi.
- Badge « obsolète » si `last_success` est plus vieux que 48 h (front, frappes).
- Interface en français, thème sombre par défaut.
- Workflow GitHub Actions : `permissions: contents: write` (collecte), `pages: write, id-token: write` (déploiement), actions épinglées par SHA.

## Review Focus

1. **Source muette ou format changé** (HTML/JSON différent) : le collecteur échoue proprement, `meta.json` le marque `error` avec le message, l'ancienne donnée reste. → test dans Task 1 (`test_failing_collector_isolated`) et Tasks 3, 5 (`test_parse_rejects_unexpected_shape`).
2. **Jour sans nouveau snapshot DeepState** (ou plusieurs dans la journée) : un seul fichier par jour, le dernier du jour gagne, et l'absence ne crée pas de semaine vide. → Task 3 (`test_one_snapshot_per_day_latest_wins`) et Task 4 (`test_week_uses_last_available_snapshot`).
3. **Géométries invalides** (auto-intersection après simplification, MultiPolygon vide) : réparées avec `make_valid` ou écartées, jamais de crash du calcul de surface. → Task 4 (`test_invalid_geometry_repaired`).
4. **Redirection vers un hôte hors liste blanche ou réponse énorme** : refusée. → Task 2 (`test_redirect_off_allowlist_rejected`, `test_oversized_response_rejected`).
5. **Aucune donnée encore collectée** (premier lancement, `/data` vide) : le site affiche « aucune donnée » au lieu d'une page cassée. → Task 7 (`renders empty state when meta missing`).

---

### Task 0: Accès réseau et fixtures réelles

Le réseau de la session de dev bloque `deepstatemap.live`, `raw.githubusercontent.com`, `services-eu1.arcgis.com`, `kaggle.com`. Cette tâche ne produit que des fixtures et la confirmation des URL.

**Files:**
- Create: `pipeline/tests/fixtures/deepstate_history.json`, `pipeline/tests/fixtures/deepstate_snapshot.geojson` (tronqué à ~20 features), `pipeline/tests/fixtures/isw_layer.geojson`, `pipeline/tests/fixtures/airforce_daily.csv` (~50 lignes)
- Create: `pipeline/sources.yaml`

- [ ] **Step 1:** Demander l'ouverture des hôtes ci-dessus (outil d'environnement). Si refusé, l'utilisateur dépose les fichiers à la main.
- [ ] **Step 2:** Récupérer `https://deepstatemap.live/api/history/public` et un `.../api/history/{id}/geojson`, puis noter dans `sources.yaml` les noms de propriétés qui distinguent occupé / zone grise / libéré.
- [ ] **Step 3:** Trouver l'URL des couches ISW/CTP « Assessed Russian Advances » et « Claimed Russian Territory » (FeatureServer ArcGIS, `query?where=1=1&f=geojson`) et l'enregistrer dans `sources.yaml`. Si introuvable, mettre `enabled: false` et le signaler.
- [ ] **Step 4:** Localiser le CSV quotidien « massive missile attacks on Ukraine » (Petro Ivaniuk, colonnes attendues `time_start, model, launch_place, target, launched, destroyed`), l'enregistrer dans `sources.yaml` et noter les colonnes réelles.
- [ ] **Step 5:** Commit `chore: fixtures réelles et liste blanche des sources`.

Format de `sources.yaml` (une entrée par source) :
```yaml
deepstate:
  enabled: true
  kind: front
  declared_by: independent
  name: DeepStateMap
  urls: {history: https://deepstatemap.live/api/history/public, snapshot: "https://deepstatemap.live/api/history/{id}/geojson"}
  hosts: [deepstatemap.live]
```

---

### Task 1: Socle pipeline — modèle, registre, meta.json

**Files:**
- Create: `pyproject.toml` (package `pipeline`, deps listées dans Tech Stack, ruff, pytest)
- Create: `pipeline/__init__.py`, `pipeline/core.py`, `pipeline/run.py`
- Test: `pipeline/tests/test_core.py`

**Interfaces:**
- Produces:
  - `SourceRef = TypedDict{name: str, url: str}`
  - `class Collector(Protocol): name: str; def collect(self, ctx: Context) -> list[Path]` (retourne les fichiers écrits)
  - `@dataclass Context: data_dir: Path; today: date; sources: dict; fetch: Callable[[str], bytes]`
  - `run_all(collectors: list[Collector], ctx: Context) -> dict` : écrit `data/meta.json` sous la forme `{generated_at, collectors: {name: {status: "ok"|"error", last_success: iso|None, last_attempt: iso, error: str|None, files: [str]}}}`, en conservant `last_success` des runs précédents
  - `load_sources(path: Path) -> dict` (n'expose que `enabled: true`)
  - CLI : `python -m pipeline.run [--only NAME] [--data-dir data]`

- [ ] **Step 1:** Tests `test_run_all_writes_meta_ok`, `test_failing_collector_isolated` (un collecteur lève une exception, l'autre réussit : statuts `error` et `ok`, message présent, `last_success` précédent conservé pour celui en erreur), `test_load_sources_skips_disabled`.
- [ ] **Step 2:** `pytest pipeline/tests/test_core.py`, puis vérifier l'échec attendu (ImportError).
- [ ] **Step 3:** Implémenter `core.py` et `run.py`.
- [ ] **Step 4:** `pytest pipeline/tests/test_core.py`, puis vérifier que tout passe. Lancer `ruff check pipeline` sans erreur.
- [ ] **Step 5:** Commit `feat(pipeline): socle collecteurs et meta.json`.

---

### Task 2: Fetch sécurisé

**Files:**
- Create: `pipeline/net.py`
- Test: `pipeline/tests/test_net.py` (httpx `MockTransport`)

**Interfaces:**
- Produces: `make_fetch(allowed_hosts: set[str], timeout: float = 30, max_bytes: int = 50_000_000, transport=None) -> Callable[[str], bytes]`. Lève `FetchError` pour : schéma non-https, hôte hors liste (y compris après redirection, suivie manuellement, max 5), statut ≥ 400, dépassement de taille (lecture en streaming).
- `allowed_hosts_from(sources: dict) -> set[str]`

- [ ] **Step 1:** Tests `test_http_scheme_rejected`, `test_host_not_allowlisted_rejected`, `test_redirect_off_allowlist_rejected`, `test_oversized_response_rejected` (max_bytes=10, corps de 11 octets), `test_ok_returns_bytes`.
- [ ] **Step 2:** Lancer les tests et vérifier l'échec.
- [ ] **Step 3:** Implémenter avec `httpx.Client(follow_redirects=False)` et `client.stream`. User-Agent générique `observatoire-ukraine/0.1`.
- [ ] **Step 4:** Lancer les tests et vérifier qu'ils passent.
- [ ] **Step 5:** Brancher `make_fetch(allowed_hosts_from(sources))` dans `Context` (run.py). Commit `feat(pipeline): fetch https sécurisé avec liste blanche`.

---

### Task 3: Collecteurs du front (DeepState + ISW)

**Files:**
- Create: `pipeline/collectors/front_deepstate.py`, `pipeline/collectors/front_isw.py`, `pipeline/geo/normalize.py`
- Create: `pipeline/schemas/front_snapshot.schema.json`
- Test: `pipeline/tests/test_front.py`

**Interfaces:**
- Consumes: `Context`, `Collector` (Task 1), fixtures (Task 0).
- Produces:
  - Fichier `data/front/daily/YYYY-MM-DD.geojson` : FeatureCollection. Chaque feature a `properties = {layer, source: SourceRef, declared_by, date}` avec `layer` ∈ `occupied | contested | ua_counteroffensive | assessed_advance | claimed`. `occupied`, `contested` et `ua_counteroffensive` viennent de DeepState, `assessed_advance` et `claimed` de l'ISW, fusionnés dans le même fichier du jour.
  - `data/front/index.json` : `{days: ["YYYY-MM-DD", ...]}` trié.
  - `normalize.simplify(geom, tol=0.0005) -> BaseGeometry` (avec `make_valid`), `normalize.classify_deepstate(props: dict) -> str | None` (mapping noté en Task 0 ; `None` = feature ignorée, par exemple les marqueurs de point).
  - La ligne de contact n'est pas stockée. Le front la dérive comme frontière de `occupied ∪ contested` (Task 8).
- Rétention : `prune_daily(dir, today)` supprime les fichiers de plus de 365 jours sauf ceux d'un lundi.

- [ ] **Step 1:** Tests `test_classify_deepstate_from_fixture` (chaque feature de la fixture est classée ou ignorée, et au moins un `occupied` est trouvé), `test_one_snapshot_per_day_latest_wins` (2 snapshots même jour dans l'historique : seul le plus récent est téléchargé), `test_isw_merged_into_same_day_file`, `test_output_validates_schema`, `test_parse_rejects_unexpected_shape` (JSON sans `features` → exception, aucun fichier écrit), `test_prune_keeps_mondays_after_365_days`.
- [ ] **Step 2:** Lancer les tests et vérifier l'échec.
- [ ] **Step 3:** Implémenter. Au premier lancement, rattrapage de l'historique : un snapshot par semaine (lundi) depuis le 2022-02-24, puis quotidien sur les 60 derniers jours. Écriture atomique (fichier temporaire puis `rename`).
- [ ] **Step 4:** Lancer les tests et vérifier qu'ils passent.
- [ ] **Step 5:** Commit `feat(pipeline): collecte quotidienne du front`.

---

### Task 4: Bilan hebdomadaire par secteur

**Files:**
- Create: `pipeline/geo/weekly.py`, `data/forces/sectors.geojson` (secteurs initiaux, propriété `name`, tracés à la main d'après le front actuel)
- Create: `pipeline/schemas/front_weekly.schema.json`
- Test: `pipeline/tests/test_weekly.py`

**Interfaces:**
- Consumes: `data/front/daily/*.geojson` (Task 3).
- Produces: `compute_weekly(daily_dir: Path, sectors_path: Path) -> dict`, écrit `data/front/weekly.json` :
  `{weeks: [{week: "YYYY-Www", snapshot: "YYYY-MM-DD", occupied_km2, delta_km2: {ru_gain, ua_gain}, sectors: {<name>: {occupied_km2, ru_gain, ua_gain}}}]}`.
  `snapshot` = dernier fichier daily disponible dans la semaine ISO. `ru_gain` = surface(occupied_t ∖ occupied_t-1), `ua_gain` = surface(occupied_t-1 ∖ occupied_t). Surfaces en km² via projection EPSG:6381 (UTM Ukraine) ou équivalente aire égale (pyproj).

- [ ] **Step 1:** Tests sur polygones synthétiques : `test_ru_gain_and_ua_gain` (carré 10×10 km → carré décalé, valeurs attendues à 1 % près), `test_sector_split` (gain réparti entre 2 secteurs adjacents), `test_week_uses_last_available_snapshot` (semaine sans fichier daily absente du résultat, la suivante compare au dernier snapshot connu), `test_invalid_geometry_repaired` (papillon auto-intersecté : pas d'exception).
- [ ] **Step 2:** Lancer les tests et vérifier l'échec.
- [ ] **Step 3:** Implémenter. Ajouter `WeeklyFront` dans la liste des collecteurs de `run.py` après les collecteurs du front (il ne fetch rien).
- [ ] **Step 4:** Lancer les tests et vérifier qu'ils passent.
- [ ] **Step 5:** Commit `feat(pipeline): bilan hebdomadaire gains/pertes par secteur`.

---

### Task 5: Collecteur des frappes (armée de l'air UA)

**Files:**
- Create: `pipeline/collectors/strikes_airforce.py`, `pipeline/schemas/strikes.schema.json`
- Test: `pipeline/tests/test_strikes.py`

**Interfaces:**
- Produces: `data/strikes/daily.json` :
  `{source: SourceRef, declared_by: "UA", updated: iso, days: [{date, launched: {missiles, drones}, destroyed: {missiles, drones}, by_model: {<model>: {launched, destroyed, category: "missile"|"drone"}}}]}`.
  `category` vient de `MODEL_CATEGORY: dict[str, str]` (Shahed-136/131, Geran-2, Gerbera, « drone » inconnu → `drone` ; Kh-101, Kalibr, Iskander-M/K, Kh-22, Kinzhal, S-300 → `missile` ; modèle inconnu → `missile` si le nom contient « Kh- », sinon `drone`, avec log).
  Une ligne multi-jours (`time_start` ≠ `time_end`) est comptée au jour de `time_start`.

- [ ] **Step 1:** Tests `test_aggregates_fixture_by_day`, `test_model_category_mapping`, `test_parse_rejects_unexpected_shape` (colonne `launched` absente → exception), `test_output_validates_schema`.
- [ ] **Step 2:** Lancer les tests et vérifier l'échec.
- [ ] **Step 3:** Implémenter avec le module `csv` (pas de pandas).
- [ ] **Step 4:** Lancer les tests et vérifier qu'ils passent. Lancer `python -m pipeline.run` en local avec les fixtures servies par un fetch factice (option `--offline-fixtures`), qui doit produire `data/meta.json` tout en `ok`.
- [ ] **Step 5:** Commit `feat(pipeline): frappes quotidiennes selon l'armée de l'air UA`.

---

### Task 6: Workflow de collecte quotidienne

**Files:**
- Create: `.github/workflows/daily.yml`, `.github/workflows/ci.yml`

- [ ] **Step 1:** `ci.yml` : sur push/PR, `pytest` + `ruff` + `npm ci && npm run build && npm test` dans `web/`.
- [ ] **Step 2:** `daily.yml` : cron `17 5 * * *` (UTC) + `workflow_dispatch`, puis `python -m pipeline.run`. Valider ensuite tous les JSON par leur schéma (`python -m pipeline.validate data`), puis commit `data: collecte YYYY-MM-DD` par `github-actions[bot]` si diff, puis push. Le workflow échoue si la validation échoue, mais pas si un collecteur est en `error` : c'est l'état visible dans `meta.json`.
- [ ] **Step 3:** Ajouter `pipeline/validate.py` : `validate_dir(data_dir) -> list[str]` (erreurs). Test `test_validate_detects_bad_file`.
- [ ] **Step 4:** `actionlint` sur les deux workflows (s'il est disponible), puis `pytest`.
- [ ] **Step 5:** Commit `ci: collecte quotidienne et intégration continue`.

---

### Task 7: Socle web — navigation, bandeau de fraîcheur, CSP

**Files:**
- Create: `web/package.json`, `web/vite.config.ts` (copie `../data` vers `public/data` au build, `base: "/observatoireguerreukraineABO/"`), `web/index.html` (meta CSP), `web/src/main.ts`, `web/src/router.ts` (hash routing : `#/carte`, `#/frappes`, routes futures grisées : OSINT, Pertes, Géopolitique, Drones), `web/src/data.ts`, `web/src/freshness.ts`, `web/src/labels.ts`, `web/src/style.css`
- Test: `web/src/freshness.test.ts`, `web/src/labels.test.ts`, `web/src/main.test.ts`

**Interfaces:**
- Produces:
  - `loadJSON<T>(path: string): Promise<T | null>` (`null` si 404)
  - `freshness(lastSuccess: string | null, now: Date, maxAgeHours = 48): "fresh" | "stale" | "never"`
  - `declaredByLabel(d: string): string` → « selon l'Ukraine » / « selon la Russie » / « source indépendante » / « selon <pays> »
  - Bandeau global : date de dernière collecte + liste des collecteurs `error` ou `stale`.

- [ ] **Step 1:** Tests Vitest : `freshness` (frais à 47 h, obsolète à 49 h, `never` si null), `declaredByLabel` pour les 4 cas, `renders empty state when meta missing` (jsdom, `loadJSON` renvoie null, le texte « Aucune donnée collectée pour l'instant » est présent).
- [ ] **Step 2:** `npm test` et vérifier l'échec.
- [ ] **Step 3:** Implémenter.
- [ ] **Step 4:** `npm test && npm run build` et vérifier que tout passe.
- [ ] **Step 5:** Commit `feat(web): socle, navigation et fraîcheur des données`.

---

### Task 8: Page carte — slider hebdomadaire et secteurs

**Files:**
- Create: `web/src/map/mapView.ts`, `web/src/map/layers.ts`, `web/src/map/weekSlider.ts`, `web/src/map/sectorPanel.ts`
- Test: `web/src/map/weekSlider.test.ts`, `web/src/map/layers.test.ts`, `web/e2e/map.spec.ts`

**Interfaces:**
- Consumes: `data/front/index.json`, `data/front/daily/<snapshot>.geojson`, `data/front/weekly.json`, `data/forces/sectors.geojson`.
- Produces:
  - `LAYER_STYLE: Record<Layer, {fill: string, label: string}>` avec ces libellés exacts : `occupied` « Territoire sous contrôle russe », `contested` « Zone grise / contestée », `ua_counteroffensive` « Reprises ukrainiennes », `assessed_advance` « Avancées russes évaluées (ISW) », `claimed` « Revendications russes non vérifiées (ISW) », plus `contact_line` « Ligne de contact » (contour dérivé).
  - `weekIndex(weekly): {week, snapshot}[]` et `nearestWeek(weeks, isoWeek)`.
  - Comportement :
    - le slider en bas parcourt les semaines, à la dernière par défaut ;
    - au changement de semaine, chargement du snapshot et affichage de « +X km² Russie / +Y km² Ukraine cette semaine » ;
    - un clic sur un secteur ouvre le panneau latéral avec occupé (km²), gains de la semaine et mini-courbe des gains sur 12 semaines ;
    - légende avec cases à cocher par couche ;
    - source et `declared_by` affichés en pied de légende.

- [ ] **Step 1:** Tests Vitest : `weekIndex` trié et `nearestWeek` sur une semaine manquante, chaque `Layer` a un libellé. Smoke Playwright `map.spec.ts` : avec des données de test servies, la page `#/carte` affiche la légende, le slider et le bilan, sans erreur console.
- [ ] **Step 2:** Lancer les tests et vérifier l'échec.
- [ ] **Step 3:** Implémenter avec MapLibre et le style OpenFreeMap « dark ». La ligne de contact est le contour de l'union `occupied ∪ contested`, calculée côté pipeline si elle est trop lourde côté client (au choix du builder, à documenter).
- [ ] **Step 4:** `npm test && npx playwright test --trace off` et vérifier que tout passe. Faire une capture d'écran pour validation visuelle.
- [ ] **Step 5:** Commit `feat(web): carte hebdomadaire du front par secteur`.

---

### Task 9: Page frappes

**Files:**
- Create: `web/src/strikes/strikesView.ts`, `web/src/strikes/aggregate.ts`
- Test: `web/src/strikes/aggregate.test.ts`

**Interfaces:**
- Consumes: `data/strikes/daily.json` (Task 5).
- Produces:
  - `aggregate(days, period: "day"|"week"|"month") -> {period, launched_missiles, launched_drones, destroyed_missiles, destroyed_drones, intercept_rate}[]`
  - `topModels(days, n)`
  - Vue : courbes uPlot lancés et interceptés (missiles et drones séparés), taux d'interception, top modèles. En-tête « Selon l'armée de l'air ukrainienne », avec lien vers la source.

- [ ] **Step 1:** Tests : `aggregate` par semaine ISO et par mois, `intercept_rate` = destroyed/launched et `null` si launched = 0, `topModels` trié.
- [ ] **Step 2:** Lancer les tests et vérifier l'échec.
- [ ] **Step 3:** Implémenter.
- [ ] **Step 4:** `npm test && npm run build` et vérifier que tout passe.
- [ ] **Step 5:** Commit `feat(web): page frappes`.

---

### Task 10: Déploiement GitHub Pages

**Files:**
- Create: `.github/workflows/deploy.yml`, `README.md` (ce que fait le site, comment lancer en local, comment ajouter une source)

- [ ] **Step 1:** `deploy.yml` : déclenché par `workflow_run` de `daily.yml` (réussi), push sur `main` et `workflow_dispatch`. Il build `web/` puis lance `actions/upload-pages-artifact` et `actions/deploy-pages`.
- [ ] **Step 2:** Vérifier en local : `npm run build && npm run preview`. La carte et les frappes s'affichent avec les données de fixtures.
- [ ] **Step 3:** Commit `ci: déploiement GitHub Pages`. Indiquer à l'utilisateur d'activer Pages (Settings → Pages → Source : GitHub Actions) et de lancer `daily.yml` manuellement une première fois.
