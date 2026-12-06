# Observatoire de la guerre en Ukraine

Outil personnel de suivi quotidien de la guerre russo-ukrainienne. Site statique alimenté
chaque jour par un pipeline de collecte en sources ouvertes.

**Accueil : jumeau numérique 3D** (globe → théâtre → bataille, voir
`docs/superpowers/specs/2026-12-05-jumeau-numerique-3d-design.md`). Une frise temporelle (24/02/2022 → aujourd'hui,
lecture animée) pilote la scène ; l'adresse porte toute la vue (`#lens=front&t=2026-11-30&battle=kostiantynivka`)
et se partage telle quelle. Jalon 1 : lentille **Front** et **mode bataille** (front animé semaine par semaine,
localités clés, forces en présence, chronologie, encadré « revendiqué / mesuré »). Sans WebGL2 : repli 2D
(`?mode=2d` pour le forcer).

Les **vues classiques** restent accessibles (lien « vues classiques », adresses `#/page`) jusqu'à ce que leur contenu
soit repris dans les lentilles : synthèse, carte, batailles, frappes, OSINT, pertes, géopolitique, guerre hybride,
drones.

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
| Unités citées par secteur | relevé automatique dans le fil OSINT | estimation |
| Forces en présence par bataille | saisie sourcée `data/battles/forces.yaml` + relevé OSINT (« signalée ») | camp de la source |
| Relief 3D | AWS Terrain Tiles (Terrarium, données ouvertes, sans clé) | — |
| Image satellite (scène 3D) | EOX Sentinel-2 cloudless 2024 (CC BY-NC-SA 4.0) ; au zoom fin, Esri World Imagery (prises 2019-2023) ; frontières et noms : OpenFreeMap / OpenStreetMap (ODbL) — pas une vue actuelle | — |
| Régions visées (alertes en temps réel) | Armée de l'air ukrainienne, @kpszsu ; contours des oblasts : OpenStreetMap (ODbL) | Ukraine |
| Grandes batailles | zones et localités clés `data/battles/battles.yaml` × carte DeepStateMap | indépendant |
| Localités changeant de mains | OpenStreetMap (Overpass, cache 90 j `data/geo/settlements.json`) × DeepStateMap | indépendant |
| Feux détectés par satellite | NASA FIRMS, VIIRS 48 h (fichiers publics sans clé) | indépendant |
| Directions d'attaque (couche `attaques`) | flèches DeepStateMap `{icon=arrow_N}`, cap = N × 22,5° (sens horaire, arrow_16 = nord), `data/front/attack_directions/` | indépendant |
| Frappes sur la logistique (couche `logistique`) | frappes déjà publiées, des deux camps : revendications quotidiennes du ministère russe de la Défense (@mod_russia) et de l'état-major ukrainien (@GeneralStaffZSU), sites pétroliers revendiqués, fil OSINT ; classées par mots-clés (voir ci-dessous) ; `data/strikes/logistics.json` | camp de la source |
| Guerre hybride en Europe | The Record, EUvsDisinfo, Notes from Poland, ERR, LRT English, Yle News ; fils OSINT et géopolitique ; saisie `data/hybrid/incidents.yaml` | camp de la source |
| Brouillage GNSS (GPS) mesuré en Europe | [GPSJam.org](https://gpsjam.org) (John Wiseman), à partir des données [ADS-B Exchange](https://www.adsbexchange.com) | indépendant |
| Combats par direction (tiroir) | bilans quotidiens de l'état-major ukrainien, Telegram @GeneralStaffZSU, `data/front/gs_engagements.json` | Ukraine |
| Brigades ukrainiennes par direction (tiroir) | état-major ukrainien et items ukrainiens du fil OSINT, délai ≥ 7 jours, sans position, `data/forces/ua_sectors.json` | Ukraine |
| Formations ukrainiennes « frappées » (tiroir) | bilan quotidien du MoD russe (@mod_russia), décomptes par groupement seulement, `data/forces/ru_mod_claims_ua.json` | Russie |
| Prises revendiquées vs carte (tiroir, couche `claims`) | messages « освободили … » du MoD russe (@mod_russia) depuis le 01/01/2025 × DeepStateMap ; noms russes des localités : OpenStreetMap `name:ru` (tuiles OpenFreeMap, cache 90 j `data/geo/places_front.json`) ; `data/front/ru_capture_claims.json` | Russie (revendication) / indépendant (carte) |
| Fortifications russes | DeepStateMap (tuiles typées à jour, vectorisées au zoom 12 ; secours : `simple_trenches.geojson` de 2024) | indépendant |

### Couche « Frappes sur la logistique »

La logistique des deux camps vue par ses effets (`pipeline/collectors/logistics.py`, `web/src/twin/lenses/logistics.ts`).

- **Sources** : revendications quotidiennes du ministère russe de la Défense (frappes russes sur la logistique
  ukrainienne, toujours affichées comme « revendication du ministère russe de la Défense, non vérifiée ») et de
  l'état-major ukrainien (frappes hors pétrole : munitions, aérodromes, ponts, rail, entrepôts, ports), lues dans les
  canaux Telegram publics depuis le 1er janvier 2025 ; frappes ukrainiennes sur le pétrole russe
  (`data/energy/ru_oil.json`, sans double compte) ; fil OSINT. Chaque événement porte `declared_by`, `side` (camp qui
  frappe), `claim` et l'URL du message source.
- **Sécurité** : seulement des frappes déjà publiées par une source attribuée. Position : centre de la ville citée par
  la source, sinon centre de l'oblast (ou de la région russe) citée — jamais plus fin, aucun détail ajouté, aucun dépôt
  actif déduit. Une phrase sans ville ni région (« dans 151 districts ») n'est pas cartographiée.
- **Règles de classement** (UA / RU / EN), premier type trouvé : raffinerie ; terminal ou station de pompage ; dépôt de
  carburant (`нафтобаз`, `склад горючего`, `резервуары с ГСМ`, `ПММ`) ; dépôt de munitions (`склад … боеприпасов`,
  `склад боєприпасів`, `арсенал` — pas les « барражирующие боеприпасы » ni la « доставка боеприпасов ») ; aérodrome ;
  pont (`мост`, `міст`, `переправа`, `шляхопровід`) ; ferroviaire (`железнодорож`, `залізнич` en minuscules — le
  village « Залізничне » n'en est pas —, `локомотив`, `эшелон`, `тяговая подстанция`) ; entrepôt ou centre logistique ;
  port (`порт`, `портовая инфраструктура`) ; infrastructure de transport ou logistique sans précision. Ne sont **pas** de
  la logistique : `пункт временной дислокации` (cantonnements), postes de commandement, ateliers de drones, énergie sans
  lien logistique déclaré. Pour une revendication, chaque lieu prend la cible citée juste avant lui (« склад ПММ у
  Мелітополі, а також склади МТЗ у … Курської області ») ; la proposition de finalité (« используемые для… », « який
  противник використовує для… ») est retirée ; navires en mer, bilans hebdomadaires, bilans d'une frappe antérieure et
  attaques adverses rapportées sont écartés.
- **Carte** : couleur = type de cible ; rond = frappe ukrainienne, carré = frappe russe ; taille = récence (30 jours
  avant la date de la frise) ; liseré blanc = feu FIRMS à ≤ 3 km et ± 2 jours (« feu confirmé par satellite »,
  jamais pour un point placé au centre d'une oblast). Le tiroir donne le tableau camp × type sur 30 jours.
- **Limites** : les volumes reflètent ce que chaque camp publie, pas l'intensité réelle. Le ministère russe cite
  surtout les ports d'Odessa et des régions entières ; l'état-major ukrainien cite des villages des zones occupées
  (placés au centre de l'oblast). Le classement par mots-clés peut se tromper de cible dans une phrase à plusieurs
  objets.

## Architecture

```
pipeline/        collecteurs Python (python -m pipeline.run), liste blanche : pipeline/sources.yaml
data/            JSON produits et commités chaque jour (l'historique = git)
web/             site Vite + TypeScript + MapLibre + uPlot (src/twin : scène 3D)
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

## Forces en présence (`data/battles/forces.yaml`)

Une entrée par unité et par présence : bataille, camp, désignation, type, échelon, **point d'ancrage indicatif**
(un secteur, jamais une position précise), dates de début et de fin, déclarant, lien vers la source lue, confiance :

- **confirmée** : plusieurs sources indépendantes (idéalement des deux camps) ou l'unité elle-même ;
- **probable** : une source sérieuse (état-major, DeepState, ministère) ;
- **signalée** : mention isolée ou relevé automatique (symbole en pointillés).

Le pipeline refuse une entrée incomplète, une ancre hors de la zone de la bataille ou une fin avant le début.
Les localités de `battles.yaml` acceptent des `aliases` (UA, RU, translittérations) pour le relevé OSINT.

## Guerre hybride en Europe (`data/hybrid/incidents.json`, version 2)

L'unité de compte est l'**incident**, pas l'article : un sabotage rapporté par cinq médias compte pour un, avec
« 5 sources » dépliables (nom, lien, date, déclarant de chaque source). Les totaux par pays et par catégorie
comptent des incidents. Règles complètes et tables de motifs : docstring de `pipeline/collectors/hybrid.py`.

**Sélection d'un article** (flux spécialisés The Record, EUvsDisinfo, Notes from Poland ; flux anglais des
audiovisuels publics estonien ERR, lituanien LRT et finlandais Yle ; fils OSINT et géopolitique déjà collectés) : il
faut à la fois une catégorie (sabotage, drones, GNSS, câbles, cyber, désinformation, espionnage, flotte fantôme,
frontière), un pays européen ciblé (hors Ukraine et Russie ; si la catégorie n'est que dans le résumé, le pays nommé
près d'elle : la réaction lituanienne à un sabotage en Estonie n'est pas un incident en Lituanie), un **signal d'événement**
(arrêté, inculpé, détecté, abattu, endommagé, coupé, suspendu, explosion, piraté, brouillé… en anglais, français,
ukrainien et russe) et **aucun marqueur de commentaire** dans le titre (opinion, analyse, podcast, interview, débat,
« appelle à », « exige », conditionnel, « pourquoi », « comment », tribune signée…). Un débat parlementaire sur la
flotte fantôme n'est donc plus un incident.

**Regroupement** : deux articles décrivent le même incident s'ils sont à 3 jours ou moins d'écart, partagent une
catégorie et un pays, et ont des titres proches (Jaccard ≥ 0,25 sur les mots normalisés, ou un nom propre distinctif
commun : Kaliningrad, Macron…). Le titre vient de la source la plus prioritaire (saisie manuelle > flux spécialisé >
fil général) ; l'identifiant et la date sont ceux de l'article le plus ancien. Chaque jour, les articles déjà publiés
sont reclassés avec les nouveaux et tout est regroupé à nouveau : le résultat est déterministe et sans doublon.

**Attribution**, trois niveaux, avec le nom et le déclarant de la source qui la porte :

- **attribuée officiellement** : un gouvernement, une police, un parquet ou un service de renseignement est rapporté
  comme accusant la Russie ou la Biélorussie (ou faits commis « pour le compte » des services russes, GRU/FSB/SVR
  nommés). C'est une accusation officielle rapportée par la presse, pas une preuve publique ;
- **soupçonnée** : la Russie est citée dans un contexte de soupçon (« suspecté », « probablement », « lié à »,
  « prorusse ») ;
- **non attribuée** : tout le reste, y compris quand l'article mentionne seulement la Russie.

Les saisies manuelles (`data/hybrid/incidents.yaml`) gardent leur propre attribution et priment sur l'automatique.

**Limites** : repérage par expressions régulières, sans compréhension du texte ; le résumé RSS est court, donc
beaucoup d'incidents réels manquent (rappel faible) — par exemple un article titré « Comment la propagande russe… »
est écarté même s'il décrit un fait. Les articles en langues différentes ne se regroupent pas entre eux, et le lien
simple peut, rarement, enchaîner deux faits voisins. Le 5 décembre 2026, sur 186 articles (4 flux spécialisés + fils
OSINT et géopolitique), deux incidents ont été retenus, tous deux jugés corrects : un incident informatique à
l'Institut national de santé publique polonais (The Record) et le faux verbatim Macron–Burnham diffusé par les médias
pro-Kremlin (2 articles de Meduza, attribué officiellement par Paris et Londres). Avec LRT et Yle (306 articles), neuf
incidents, dont sept nouveaux venus de LRT : condamnation d'un officier du FSB et inculpation d'un espion en Lituanie,
cinq personnes arrêtées pour collaboration avec les médias d'État russes, incendies visant Starlink, fermeture de la
frontière estonienne après un projet de sabotage, drone entré dans l'espace aérien letton, démenti lituanien d'une
fausse attaque contre Kaliningrad. Yle (20 articles sur deux jours) n'a rien apporté ce jour-là. DR n'a pas de flux en
anglais, celui de PAP ne publie que des communiqués anciens et celui de The Local Denmark est servi par un autre hôte.

## Fortifications russes (`data/front/fortifications*.json`)

Couche « Fortifications russes » de la scène 3D (interrupteur dans la légende, `layers=fort` dans l'adresse ; fichier
chargé seulement quand elle est allumée). Couleurs typées de DeepStateMap partout : orange tranchées, jaune fossés
antichars, cyan dents de dragon, magenta caponnières, noir autres (bloc `defenceStructures` de son site).

- **Affichage** : uniquement les lignes vectorisées **et filtrées** par le pipeline (ci-dessous), à tous les zooms et
  dans tous les modes, en traits sur liseré sombre dont l'épaisseur croît jusqu'au zoom 14 ; couleur par type, ou par
  bande avec l'option « Profondeur depuis le front » (`layers=fort,fortd`). Les tuiles raster de DeepStateMap ne sont
  jamais affichées ni demandées par le navigateur (hôte retiré de la CSP) : elles ne peuvent pas être filtrées, et un
  contrôle de 60 tuiles z10 y a trouvé ≈ 5,6 % de l'encre hors de la règle de sécurité (zone frontalière de Soumy).
  Le tracé est celui du zoom 12 (≈ 13 m par pixel). Le fichier principal (≈ 0,8 Mo, ≈ 200 Ko gzip) ne porte qu'une vue
  d'ensemble simplifiée à ≈ 60 m, dessinée sous le zoom 9 ; à partir du zoom 9 (bataille comprise), les cellules de
  détail proches de la vue (`data/front/fortifications/<x>-<y>.json`, tuiles web Mercator du zoom 7, ≈ 2,3 Mo et
  ≈ 530 Ko gzip en tout, 11 cellules) sont chargées à la demande. Le découpage n'a lieu qu'au-delà de 400 Ko gzip ;
  sinon tout reste dans le fichier principal (`detail: null`). La légende date le tracé (« mis à jour le … »,
  en-tête `Last-Modified` le plus récent des tuiles lues).
- **Données** (`pipeline/collectors/fortifications.py`, après `front_frames`) : zone de lecture = territoire occupé
  (dernière image du théâtre, Crimée comprise) élargi de 30 km, plus la Russie à moins de 60 km de l'Ukraine
  (ceintures de Briansk, Koursk, Belgorod, Rostov ; à l'est du tripoint avec la Biélorussie, au nord de la mer Noire).
  Les tuiles entièrement en territoire tenu par l'Ukraine (où le filtre retirerait tout) ne sont pas lues. Deux passes,
  tuiles lues une à une (pause 0,2 s) : **index** au zoom 10 (≈ 450 tuiles, ≈ 145 encrées), puis seulement les tuiles
  filles du zoom 12 sous un quart de tuile z10 contenant de l'encre typée (marge de 8 px) : ≈ 1 000 tuiles ; au zoom 11
  si elles dépassaient 3 000, tracé du zoom 10 gardé si la passe fine échoue (plafond dur de 4 000 tuiles par passe,
  abandon au-delà de 2 % d'échecs). ≈ 1 480 requêtes, ≈ 16 min, une fois par semaine. Pixels opaques classés par la
  couleur la plus proche de la palette (filigrane gris/blanc semi-transparent ignoré), traits amincis à un pixel
  (Zhang-Suen), pixels voisins reliés en lignes, puis passage en lon/lat. Les tuiles sont relues au plus une fois par
  semaine (rythme de la source) ; entre-temps les lignes déjà filtrées (détail compris) sont reprises et reclassées
  avec le front du jour. Une requête conditionnelle par tuile (`If-Modified-Since`) supposerait de garder les tracés
  bruts entre deux collectes, donc des positions ukrainiennes : on ne le fait pas. Si les tuiles sont illisibles :
  sortie précédente, à défaut l'ancien vecteur non typé `simple_trenches.geojson` (mars 2024).
- **Classement** : découpe de chaque tracé selon sa distance à la ligne de contact (`frontline`), en mètres (LAEA
  Europe) : **première ligne** < 5 km, **deuxième ligne** 5–25 km, **arrière** > 25 km. Simplification ≈ 10 m,
  5 décimales (zoom 12 ; 20 m et 4 décimales si le tracé retombe au zoom 10). Km par type × bande, par secteur
  (`data/forces/sectors.geojson`) et au total ; `fortifications_history.json` garde un point par collecte (km par
  bande et par type, empreinte des tuiles, zoom : l'évolution affichée ne compare que des relevés du même zoom).
  Passage du zoom 10 au zoom 12 (6 décembre 2026) : 5 287 → 6 653 km (tranchées 2 499 → 3 072, fossés 1 644 → 1 947,
  dents de dragon 1 115 → 1 562, caponnières 22 → 58), dont ≈ 205 km dus à la ceinture russe, le reste à la résolution.
- **Règle de sécurité** (impérative, testée) : on ne cartographie jamais de positions ukrainiennes. Ne restent que les
  morceaux en territoire occupé (à 500 m près : imprécision des tracés) ou en Russie (au-delà de 3 km des contours,
  grossiers, de l'Ukraine). La règle s'applique à tout ce qui est affiché comme à tout ce qui est compté, vue
  d'ensemble et cellules de détail.
- **Limites** : c'est la cartographie de DeepStateMap, ni exhaustive ni vérifiée par nous. Les longueurs sont mesurées
  sur une image (symboles de quelques pixels, tirets reliés, tracés coupés aux bords des tuiles) : ordre de grandeur,
  comparable d'une semaine à l'autre plutôt qu'exact. L'index du zoom 10 peut omettre une petite position isolée
  absente du rendu z10 d'un quart de tuile vide. Pas de lignes en Russie au-delà de 60 km de l'Ukraine (ni plus de
  30 km de la zone occupée). La bande d'un tracé change avec la ligne de front.

## Indicateurs côté ukrainien (tiroir « Détails »)

Trois blocs, en vue d'ensemble et en mode bataille, sans aucun symbole sur la carte ; fenêtres arrêtées à la date de la
frise. Collecteurs `pipeline/collectors/ua_general_staff.py` (directions : `ua_directions.py`) et `ru_mod_claims.py`.

- **Combats par direction** (`front/gs_engagements.json`) : le bilan de 08:00 de l'état-major (« Оперативна інформація »)
  donne le total des « бойових зіткнень » de la veille et, par paragraphe, les attaques par direction (« зафіксовано 12
  атак », « Тридцять одну атаку », « штурмових дій не проводив » = 0). À défaut, le bilan de 22:00 du jour (`partial`).
  Les directions sont rattachées aux secteurs et batailles (table `DIRECTIONS`) ; une direction inconnue garde son nom.
  La somme des directions est inférieure au total publié. Graphique : total par jour et moyenne sur 7 jours.
- **Brigades ukrainiennes par direction** (`forces/ua_sectors.json`) : brigade de manœuvre nommée avec une direction
  dans la même phrase (ou la précédente, ou une ville éponyme de la direction) par l'état-major ou un item ukrainien du
  fil OSINT. Règles impératives, testées : jamais de position ni de localité enregistrée ; sources ukrainiennes déjà
  publiées seulement ; **aucune mention de moins de 7 jours** (le parcours du canal relit ces messages le lendemain
  au lieu de les stocker ; l'interface applique aussi le délai à la date de la frise). DCA et aviation exclues.
- **Revendications russes** (`forces/ru_mod_claims_ua.json`) : dans le bilan quotidien du MoD russe, nombre de
  formations ukrainiennes dites frappées par groupement (« Север », « Запад », « Южная », « Центр », « Восток »,
  « Днепр », correspondance avec nos secteurs dans le docstring du collecteur) et nombre de formations numérotées
  distinctes. Seul ce qui précède « в районах » est lu ; aucun nom de localité ni numéro d'unité n'est écrit.
  Revendication non vérifiée. **Limite** : depuis mars 2026, le MoD ne publie plus ce bilan détaillé sur Telegram
  (seulement le paragraphe des frappes ; la suite renvoie vers MAX, hors liste blanche) : la série s'arrête au
  dernier bilan publié, l'interface le signale.

## Revendications russes vs carte (`data/front/ru_capture_claims.json`)

Les localités dont le ministère russe de la Défense annonce la prise, confrontées à la carte DeepStateMap
(`pipeline/collectors/ru_capture_claims.py`, `web/src/twin/lenses/claims.ts`). Toujours affiché « déclaré par la
Russie (MoD) » et « carte : DeepStateMap ».

- **Collecte** : aperçu public `t.me/s/mod_russia`, parcours progressif (`crawl_channel`, état persistant, 80 pages au
  plus par collecte) jusqu'au 01/01/2025. Une page vide au-dessus de messages supprimés n'est plus prise pour le début
  du canal : des identifiants plus bas sont sondés avant de conclure.
- **Extraction** : phrases « освободили / освобожден / взяли под контроль / овладели … населенный пункт X » ; nom remis
  au nominatif, oblast (« ДНР », « Запорожской области ») et groupement cités. Récits historiques et messages sans
  acteur militaire écartés. Les annonces répétées d'une même localité à moins de 45 jours sont fusionnées (liens vers
  les messages conservés). Aucun nom d'unité n'est stocké (ni russe, ni ukrainienne).
- **Localisation** : nom russe OpenStreetMap (`name:ru`) des localités d'une bande de ±0,3° autour du front, sinon
  squelette consonantique et translittération comparés au nom ukrainien, plus une table d'anciens noms
  (Красноармейск → Покровськ…). Entre homonymes : oblast cité, distance à la limite occupée/contestée à la date de la
  revendication (≤ 30 km), groupement russe, « город ». Doute (deux candidats à moins de 8 km d'écart) ou aucun
  candidat : **« non localisée »**, jamais de choix au hasard. Région de Koursk ou de Belgorod : « hors Ukraine ».
- **Statut** (carte DeepStateMap, snapshot le plus proche) : occupée avant la revendication (carte en avance) ;
  confirmée (occupée sous 30 jours) ; confirmée tardivement ; contestée (zone grise) ; non confirmée ; en attente
  (revendication de moins de 30 jours). Délai = date de la carte − date de la revendication, signé (négatif : la carte
  était en avance). % confirmées = (occupée avant + confirmée) / localisées évaluées. Agrégats par mois, secteur et
  bataille.
- **Interface** : bloc « Revendications russes vs carte » du tiroir (vue d'ensemble et bataille : nombre, %
  confirmées, délai médian, dernières revendications avec statut et lien vers le message) ; couche facultative
  `layers=claims` (désactivée par défaut), points colorés par statut sur 90 jours avant la date de la frise.
- **Sécurité** : uniquement des localités revendiquées par la Russie, au centre OpenStreetMap de la localité ; aucune
  position ni unité ukrainienne.
- **Limites** : snapshots DeepStateMap hebdomadaires avant octobre 2026 (précision du délai dans `lag_precision_days`) ;
  statut calculé avec le recul d'aujourd'hui (la frise filtre par date sans recalculer le statut) ; homonymes et
  petites localités absentes des tuiles z11 ; depuis mars 2026 le MoD ne publie sur Telegram qu'une partie de ses
  annonces (le reste sur MAX, hors liste blanche).

## Brouillage GPS mesuré (`data/hybrid/gnss_*.json`)

Source : [GPSJam.org](https://gpsjam.org) (John Wiseman), qui agrège chaque jour les messages ADS-B reçus par
[ADS-B Exchange](https://www.adsbexchange.com). Pour chaque cellule H3 de résolution 4 (~1 770 km²), GPSJam publie le
nombre d'avions dont l'ADS-B indique une navigation satellite de bonne qualité et dégradée
(`https://gpsjam.org/data/<date>-h3_4.csv`, liste des jours dans `manifest.csv`).

- **Classement** (celui de GPSJam) sur la part d'avions dégradés : faible < 2 %, **moyen** 2-10 %, **fort** > 10 %.
  Les cellules vues par moins de 5 avions sont ignorées.
- **Zones** (polygones approximatifs dans `pipeline/collectors/gnss.py`, une cellule compte dans la zone qui contient son
  centre) : Baltique (Kaliningrad, pays baltes, sud de la Finlande, mer Baltique), Pologne, Mer Noire / Roumanie /
  Moldavie (avec le nord de la Bulgarie, la côte sud de l'Ukraine et la Crimée ; côte russe du Caucase exclue),
  Finlande–Laponie / Norvège nord, Méditerranée orientale (Chypre, Levant, en comparaison), et Europe (total) =
  emprise 25° O – 45° E, 34° N – 72° N (ouest de la Russie, Ukraine et Turquie compris).
- `gnss_daily.json` : par jour depuis le 24/02/2022 et par zone, cellules fortes, moyennes et part des fortes parmi les
  cellules observées. `gnss_latest.json` : contours des cellules moyennes et fortes du dernier jour (carte).
- **Rattrapage progressif** : au plus 150 jours manquants par collecte, du plus récent au plus ancien ; le dernier jour
  est relu à chaque fois ; les jours marqués « suspect » par GPSJam sont ignorés (et retirés s'ils le deviennent).

**Limites** : c'est l'effet mesuré (navigation dégradée signalée par les avions), pas une attribution ni une
localisation de l'émetteur, qui peut être à des centaines de kilomètres. Seules les zones survolées par des avions
équipés et captés par ADS-B Exchange sont mesurées : le nombre de cellules dépend aussi du trafic (saison, espaces
aériens fermés) et de la couverture des récepteurs. Une panne de récepteur ou de satellite peut produire des faux
positifs ponctuels.

## Budgets de performance (CI)

Code de la scène ≤ 800 Ko gzip (`npm run budget`) ; données de la lentille Front ≤ 1,5 Mo et mode bataille ≤ +1 Mo
compressés ; première image ≤ 6 s en WebGL logiciel (test Playwright `@budget`, sur les vraies données). La fluidité
(cible 60 i/s portable, 30 i/s téléphone) se mesure à la main.
