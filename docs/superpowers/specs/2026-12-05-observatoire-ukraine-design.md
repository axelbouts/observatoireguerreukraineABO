# Observatoire de la guerre en Ukraine — Design

Date : 2026-12-05 · Statut : en attente de validation

## 1. Intention

Outil **personnel** pour suivre et comprendre la guerre russo-ukrainienne au quotidien :
où en est le front, ce qui frappe où, ce que coûte la guerre en vies et en matériel,
ce que disent les États, et comment les drones transforment le combat.

Mise à jour **quotidienne automatique**. Usage mono-utilisateur : on privilégie la
densité d'information à la pédagogie grand public.

## 2. Objectifs / non-objectifs / anti-objectifs

**Objectifs**
1. Carte du front avec historique hebdomadaire (contrôle, avancées, frappes).
2. Fil OSINT issu de sources ouvertes, filtré et sécurisé.
3. Suivi des pertes humaines (tués, blessés) et matérielles des deux camps.
4. Observatoire géopolitique des déclarations des États.
5. Forces engagées et frappes **par secteur** sur la carte, drones compris.
6. Page dédiée aux drones (technologies, volumes, doctrine, évolution).

**Non-objectifs**
- Pas de comptes utilisateurs, pas de backend, pas de base de données serveur.
- Pas de « vérité arbitrée » : on affiche les chiffres avec leur source.
- Pas de temps réel à la minute (quotidien suffit).

**Anti-objectifs (échec même si « ça marche »)**
- Un chiffre affiché sans sa source ni le camp qui le déclare.
- Une donnée périmée affichée comme fraîche (chaque module montre sa date de dernière mise à jour et un badge « obsolète » au-delà d'un seuil).
- Du contenu tiers exécuté dans la page (scripts, iframes, HTML brut).

## 3. Règles de sourçage

Chaque donnée porte : `source` (nom + URL), `declared_by` (`UA` | `RU` | `independent` | `other:<pays>`),
`date`, et pour l'OSINT un `confidence` (`confirmé` | `non confirmé`).
Une donnée déclarée par un camp est affichée « selon l'Ukraine » / « selon la Russie », sans plus.

## 4. Approches envisagées

| | Approche | Verdict |
|---|---|---|
| **A** | Site statique + pipeline de collecte quotidien (GitHub Actions) qui commit des JSON | **Retenue** : coût nul, pas de serveur, historique gratuit via git |
| B | Backend FastAPI + PostGIS sur VPS | Rejetée : surdimensionnée et à maintenir pour un seul utilisateur |
| C | App Streamlit locale | Rejetée : UI/carte limitées, ne tourne que lancée à la main |

Choix de l'utilisateur : **A**, livraison par incréments.

## 5. Architecture

```
/pipeline        Python 3.12 — collecteurs, normalisation, calculs géo
  collectors/    un module par source (fetch -> parse -> normalise)
  sources.yaml   liste blanche des sources (URL, type, camp, fiabilité)
  schemas/       JSON Schema de chaque jeu de données produit
  tests/         pytest + fixtures HTML/JSON enregistrées
/data            JSON produits, commités (historique = git)
  front/         snapshots GeoJSON quotidiens + diff hebdo
  strikes/  losses/  osint/  geopolitics/  forces/  drones/
  meta.json      date de dernière MAJ et statut par collecteur
/web             Vite + TypeScript, MapLibre GL, graphiques (uPlot ou ECharts)
/.github/workflows
  daily.yml      cron quotidien : collecte -> validation schéma -> commit
  deploy.yml     build du site statique
```

- **Pipeline en Python** (choix du builder) : écosystème géo (shapely, pyproj) pour calculer les surfaces gagnées/perdues.
- Chaque collecteur est **isolé** : son échec n'empêche pas les autres ; il est signalé dans `meta.json` et la dernière donnée valide est conservée.
- Validation par JSON Schema avant commit ; une donnée invalide est rejetée, pas publiée.
- Le front ne lit **que** `/data` (même origine), aucun appel réseau tiers à l'exécution, à part les tuiles du fond de carte.

## 6. Modules

### 6.1 Carte du front (hebdomadaire)
Couches, avec la terminologie ISW/usage militaire francisé :
- **Territoire sous contrôle russe** (occupé, y compris avant 2022 : Crimée, ORDLO).
- **Avancées russes évaluées** (assessed advances).
- **Revendications russes non vérifiées** (claimed).
- **Contre-offensives / reprises ukrainiennes**.
- **Zone grise / zone contestée**.
- **Ligne de contact**.

Sources : DeepStateMap (`/api/history/public` + GeoJSON par snapshot) en principal ; couches ArcGIS ISW/CTP en complément.
Le slider temporel est **hebdomadaire**, sur les snapshots quotidiens conservés. Pour chaque semaine : surface gagnée/perdue (km²) par camp, globale et par secteur.

### 6.2 Frappes
- Bilans quotidiens de l'armée de l'air ukrainienne : missiles et drones lancés et interceptés, par type. Source : jeu de données consolidé `piterfm/massive-missile-attacks-on-ukraine` (GitHub/Kaggle). Étiquette « selon l'Ukraine ».
- Frappes ukrainiennes en Russie : déclarations du MoD russe (drones « abattus », étiquette « selon la Russie ») et frappes revendiquées par l'Ukraine (État-major, SBU).
- Géolocalisation : ACLED (clé API gratuite non commerciale, stockée en secret GitHub) si disponible, sinon les événements OSINT géolocalisés (6.4).
- Affichage : couche heatmap/points sur la carte et séries temporelles.

### 6.3 Pertes
| Indicateur | Source | Étiquette |
|---|---|---|
| Pertes russes (personnel, matériel) | État-major UA via API `russianwarship.rip` | selon l'Ukraine |
| Russes tués identifiés nominativement | Mediazona / BBC russe (relevés périodiques) | indépendant |
| Ukrainiens tués identifiés | UALosses | indépendant |
| Déclarations officielles UA / RU sur leurs pertes ou celles de l'adversaire | saisie manuelle `data/losses/statements.yaml` | selon UA / RU |
| Matériel détruit documenté visuellement | Oryx (via scraper/dataset public) | indépendant |
| Victimes civiles | HCDH ONU (rapports mensuels) | indépendant |

Tués et blessés sont affichés séparément quand la source les distingue. Sinon on affiche « pertes (tués + blessés) » tel que publié. Chaque série a son graphique et la comparaison se fait côte à côte, jamais fusionnée.

### 6.4 Fil OSINT
- Sources en **liste blanche** dans `sources.yaml` : chaînes Telegram publiques (lecture via `t.me/s/<canal>`, sans API), flux RSS (ISW daily assessment, Kyiv Independent, Meduza, Ukrainska Pravda, Bellingcat, etc.), GeoConfirmed pour les géolocalisations.
- **Sécurisation** :
  - fetch côté pipeline uniquement, HTTPS obligatoire, timeout et taille max ;
  - extraction en texte brut (HTML supprimé) ; liens réécrits en URL absolues https validées ;
  - médias jamais embarqués : lien sortant + miniature éventuelle recopiée et redimensionnée côté pipeline, ou rien ;
  - CSP stricte sur le site (`default-src 'self'`, tuiles de carte autorisées explicitement) ;
  - dépendances épinglées, workflow GitHub Actions avec permissions minimales (`contents: write` seulement).
- Chaque item porte : source, camp/orientation de la source, date, lieu (si géolocalisé), `confirmé` si ≥ 2 sources indépendantes ou géolocalisation GeoConfirmed, sinon `non confirmé`.
- Dédoublonnage par URL et similarité de texte. Filtres : secteur, source, camp, type (frappe, combat, diplomatie…).
- Les items géolocalisés apparaissent sur la carte.

### 6.5 Géopolitique
- Flux RSS officiels : Kremlin, MID russe, Présidence et MAE ukrainiens, Maison-Blanche / Département d'État, Élysée / Quai d'Orsay, Chancellerie allemande, Downing Street, MAE chinois, Commission/Conseil UE, OTAN.
- Plus GDELT DOC API (gratuit) pour les déclarations reprises par la presse.
- Filtrage par mots-clés Ukraine/Russie (multilingue). Classement par pays et par thème : aide militaire, sanctions, négociations/cessez-le-feu, énergie, menaces/escalade.
- Vue chronologique par pays et frise des annonces majeures (curation manuelle possible dans `geopolitics/highlights.yaml`).

### 6.6 Forces par secteur
- Secteurs (axes opérationnels) définis dans un GeoJSON **éditable** `data/forces/sectors.geojson`, car le découpage évolue avec le front.
- Par secteur : unités identifiées (relevé des mentions dans les évaluations ISW et l'OSINT, saisie semi-manuelle `forces/units.yaml` avec source et date), frappes et activité drones agrégées depuis 6.2 et 6.4, surface gagnée/perdue (6.1).
- Module le plus fragile côté données : aucune source ouverte fiable d'ordre de bataille. Il affiche explicitement « estimation, couverture partielle ».

### 6.7 Drones
- **Volumes** : drones longue portée lancés par la Russie (Shahed/Geran, leurres Gerbera) et taux d'interception, depuis le jeu de données de l'armée de l'air ; drones abattus selon le MoD russe ; pertes de drones documentées par Oryx.
- **Production / objectifs annoncés** par chaque camp (saisie manuelle sourcée).
- **Contenu éditorial** (Markdown dans `data/drones/`) : typologie (FPV, FPV à fibre optique, munitions rôdeuses type Lancet, bombardiers lourds de nuit, drones de reconnaissance, drones longue portée, drones navals Magura/Sea Baby, drones intercepteurs, robots terrestres), guerre électronique et contre-mesures, doctrine (« kill zone », lignes de drones), chronologie des innovations.
- Graphiques : évolution mensuelle des lancements, part interceptée, part dans les frappes par secteur.

## 7. Interface

Site en français, thème sombre par défaut. Navigation : Carte · Fil OSINT · Pertes · Géopolitique · Drones.
« Forces par secteur » est un panneau latéral de la carte : un clic sur un secteur l'ouvre.
Bandeau global : date de dernière collecte, collecteurs en erreur.

## 8. Livraison par incréments

1. Socle : pipeline, `meta.json`, site vide, workflows + **carte du front et frappes**.
2. Pertes.
3. Drones.
4. Fil OSINT.
5. Géopolitique.
6. Forces par secteur.

Chaque incrément est utilisable seul.

## 9. Contraintes et risques

- **Pérennité des sources** (on est fin 2026, certaines peuvent avoir changé ou cessé) : chaque collecteur est vérifié à l'implémentation ; une source morte est désactivée dans `sources.yaml`, sans casser le reste.
- **Évolution du conflit** (cessez-le-feu éventuel) : le modèle de données ne présuppose pas des combats actifs.
- Scraping Telegram/Oryx fragile face aux changements de HTML : tests sur fixtures enregistrées et alerte dans `meta.json`.
- Taille du dépôt : snapshots GeoJSON simplifiés (tolérance ~50 m) ; au-delà d'un an, on ne garde qu'un snapshot par semaine.

## 10. Décisions laissées au builder (marquées « choix du builder »)

- Pipeline Python, front Vite/TS + MapLibre, librairie de graphiques.
- Fond de carte : tuiles OSM/OpenFreeMap.
- **Hébergement** : site déployable n'importe où. Par défaut GitHub Pages si le dépôt est public, sinon Cloudflare Pages ou `npm run preview` en local.
- Seuils d'obsolescence par module, heuristique de dédoublonnage OSINT.
