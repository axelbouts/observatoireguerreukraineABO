# Observatoire de la guerre en Ukraine

Outil personnel de suivi quotidien de la guerre russo-ukrainienne. Site statique alimenté
chaque jour par un pipeline de collecte en sources ouvertes.

Modules : carte hebdomadaire du front (+ panneau « forces et activité » par secteur, couche OSINT) · frappes ·
fil OSINT · pertes · géopolitique · drones (voir `docs/superpowers/specs/2026-12-05-observatoire-ukraine-design.md`).

## Principes

- Chaque chiffre affiche sa source et qui le déclare (« selon l'Ukraine », « selon la Russie », « source indépendante »).
- Chaque module affiche la date de sa dernière collecte ; au-delà de 48 h il est signalé obsolète.
- Le navigateur ne charge que les fichiers du site (plus les tuiles du fond de carte) : aucun contenu tiers exécuté.

## Sources

| Donnée | Source | Déclarant |
|---|---|---|
| Territoire occupé, zone grise, reprises | DeepStateMap (API publique d'historique) | indépendant |
| Revendications russes, zones d'infiltration | ISW / CTP (couches ArcGIS) | indépendant |
| Missiles et drones lancés / interceptés | Armée de l'air ukrainienne, canal Telegram public @kpszsu | Ukraine |
| Drones ukrainiens « abattus » au-dessus de la Russie | Ministère russe de la Défense, Telegram @mod_russia | Russie |
| Pertes russes (personnel, matériel) | État-major ukrainien via russianwarship.rip | Ukraine |
| Matériel détruit documenté (RU et UA) | Oryx | indépendant |
| Militaires russes tués identifiés | Mediazona / BBC russe | indépendant |
| Militaires ukrainiens tués, disparus, prisonniers identifiés | UALosses | indépendant |
| Victimes civiles, déclarations officielles | saisie manuelle `data/losses/statements.yaml` (HRMMU/ONU…) | selon la source |
| Production de drones annoncée | saisie manuelle `data/drones/production.yaml` | selon la source |
| Fil OSINT | RSS Kyiv Independent, Ukrainska Pravda, Meduza, Bellingcat ; Telegram DeepState, Rybar | camp de la source |
| Déclarations des États | GOV.UK, Conseil de l'UE, MID russe (flux officiels) ; GDELT ; fil OSINT ; frise `data/geopolitics/highlights.yaml` | officiel ou presse |
| Unités par secteur | relevé automatique dans le fil OSINT + saisie `data/forces/units.yaml` | estimation |
| Régions visées (alertes en temps réel) | Armée de l'air ukrainienne, @kpszsu ; contours des oblasts : OpenStreetMap (ODbL) | Ukraine |
| Grandes batailles | zones et localités clés `data/battles/battles.yaml` × carte DeepStateMap | indépendant |
| Localités changeant de mains | OpenStreetMap (Overpass, cache 90 j `data/geo/settlements.json`) × DeepStateMap | indépendant |
| Feux détectés par satellite | NASA FIRMS, VIIRS 48 h (fichiers publics sans clé) | indépendant |
| Guerre hybride en Europe | The Record, EUvsDisinfo, Notes from Poland, ERR ; fils OSINT et géopolitique ; saisie `data/hybrid/incidents.yaml` | camp de la source |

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
