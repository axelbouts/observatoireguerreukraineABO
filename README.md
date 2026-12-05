# Observatoire de la guerre en Ukraine

Outil personnel de suivi quotidien de la guerre russo-ukrainienne. Site statique alimenté
chaque jour par un pipeline de collecte en sources ouvertes.

**Incrément 1 (en ligne)** : carte hebdomadaire du front par secteur · frappes aériennes.
**À venir** : pertes · drones · fil OSINT · géopolitique · forces par secteur
(voir `docs/superpowers/specs/2026-12-05-observatoire-ukraine-design.md`).

## Principes

- Chaque chiffre affiche sa source et qui le déclare (« selon l'Ukraine », « selon la Russie », « source indépendante »).
- Chaque module affiche la date de sa dernière collecte ; au-delà de 48 h il est signalé obsolète.
- Le navigateur ne charge que les fichiers du site (plus les tuiles du fond de carte) : aucun contenu tiers exécuté.

## Sources (incrément 1)

| Donnée | Source | Déclarant |
|---|---|---|
| Territoire occupé, zone grise, reprises | DeepStateMap (API publique d'historique) | indépendant |
| Revendications russes, zones d'infiltration | ISW / CTP (couches ArcGIS) | indépendant |
| Missiles et drones lancés / interceptés | Armée de l'air ukrainienne, canal Telegram public @kpszsu | Ukraine |

## Architecture

```
pipeline/        collecteurs Python (python -m pipeline.run), liste blanche : pipeline/sources.yaml
data/            JSON produits et commités chaque jour (l'historique = git)
web/             site Vite + TypeScript + MapLibre + uPlot
.github/workflows/  daily.yml (collecte 05:17 UTC) · deploy.yml (Pages) · ci.yml
```

## En local

```bash
python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'
```

```bash
.venv/bin/python -m pipeline.run --data-dir data
```

```bash
cd web && npm ci && npm run dev
```

Tests : `.venv/bin/pytest` · `cd web && npm test` · `cd web && npx playwright test --trace off`.

## Ajouter une source

1. Déclarer la source dans `pipeline/sources.yaml` (hôtes autorisés, déclarant).
2. Écrire un collecteur dans `pipeline/collectors/` (méthode `collect(ctx) -> list[Path]`) et son JSON Schema dans `pipeline/schemas/`.
3. L'enregistrer dans `REGISTRY` (`pipeline/run.py`) et la règle de validation dans `pipeline/validate.py`.

Les secteurs de la carte sont des polygones éditables dans `data/forces/sectors.geojson`.
