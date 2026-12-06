# Jumeau numérique 3D de la guerre en Ukraine — conception

Date : 2026-12-05 · Statut : validée

## 1. Intention

L'observatoire collecte déjà beaucoup de données : front quotidien, batailles, localités, frappes, alertes par
région, feux satellite, énergie, aide, pertes, OSINT, déclarations, guerre hybride. Mais il les présente en pages
de tableaux. L'utilisateur trouve cette interface ni fluide ni moderne.

Il veut deux choses, dans cet ordre (ses mots) :

1. **D'abord une vision d'ensemble**, avec toutes les informations.
2. **Puis zoomer** sur une thématique ou une bataille, « pour comprendre ce qu'il se passe dans la réalité, plus que
   ce que j'entends dans les médias ».

Pour les grandes batailles, il veut une cartographie qui montre **leur déroulement** et **les forces en jeu**.

Il a choisi la direction **B, « jumeau 3D immersif »** : globe, relief 3D, animations (arcs, colonnes, front
animé), plutôt qu'une carte 2D sobre (A) ou un tableau de bord en tuiles (C).

Principe directeur, déduit de « plus que les médias » : chaque vue met côte à côte **ce qui est revendiqué**
(par un camp) et **ce qui est mesuré** de façon indépendante. Par exemple :

- une raffinerie annoncée touchée par l'état-major ukrainien, face à un feu détecté ou non par le satellite ;
- un village annoncé pris, face à la carte du front ;
- des drones « abattus » selon Moscou, face aux drones lancés selon Kyiv.

Le déclarant reste affiché partout, comme aujourd'hui.

## 2. Objectifs, non-objectifs, anti-objectifs

**Objectifs**
- Une scène 3D unique et persistante (globe puis théâtre ukrainien) qui porte toutes les thématiques.
- Une **frise temporelle globale** (24/02/2022 → aujourd'hui), avec lecture animée, qui pilote toutes les couches
  et tous les graphiques.
- Des **lentilles** thématiques qui changent les couches de la scène et le contenu du panneau, sans changer de page.
- Un **mode bataille** :
  - la caméra vole vers la zone, en relief ;
  - le front est animé semaine par semaine ;
  - les localités clés changent de couleur ;
  - les forces en présence sont visibles et datées ;
  - une chronologie est synchronisée avec la frise.
- Une navigation fluide : transitions de caméra, aucun rechargement de page, état partageable dans l'URL.

**Non-objectifs**
- Pas de simulation ni de prévision. On montre ce qui est documenté.
- Pas de positions d'unités précises : seulement des estimations par zone, sourcées et datées.
- Pas de compte, pas de serveur. Le site reste statique sur GitHub Pages, données produites par le pipeline quotidien.

**Anti-objectifs** (un échec, même si « ça marche »)
- L'effet « waouh » au détriment de la lecture : un chiffre doit rester lisible et comparable en un coup d'œil.
- Un chiffre sans déclarant, ou une estimation présentée comme un fait.
- Un site lent ou qui chauffe le téléphone. Cibles :
  - première image en moins de 3 s en 4G ;
  - fluide (≈ 60 i/s) sur un portable récent ;
  - utilisable (≥ 30 i/s) sur un téléphone milieu de gamme ;
  - repli 2D sans WebGL2.
- Perdre des fonctions existantes : filtres OSINT, sources affichées, alertes de fraîcheur, graphiques de pertes.

## 3. Contraintes

- **Site statique** : tout le calcul lourd se fait dans le pipeline Python ; le navigateur ne lit que des fichiers
  préparés.
- **Volume** : `data/front/daily` pèse 38 Mo (286 instantanés). Le front animé exige des **images pré-calculées et
  simplifiées** :
  - par semaine pour la vue d'ensemble ;
  - découpées par zone de bataille pour le mode bataille ;
  - chargées à la demande.
- **Fonds et relief sans clé**, vérifiés accessibles :
  - fond sombre OpenFreeMap (déjà utilisé) ;
  - relief AWS Terrain Tiles au format Terrarium (`elevation-tiles-prod`, données ouvertes).
- **Bibliothèques** :
  - MapLibre GL 6.21 (déjà utilisé ; projection globe et relief natifs) ;
  - deck.gl 9.4 (couches 3D et animées, superposées à MapLibre) ;
  - uPlot (graphiques, déjà utilisé).
  - Pas de framework d'interface : on garde Vite + TypeScript, comme aujourd'hui.
- **Sources** : plusieurs ne sont pas joignables depuis l'environnement de développement (FIRMS, Overpass, presse
  européenne) et sont vérifiées en CI. L'interface doit gérer proprement les fichiers absents ou vides.
- **Licences** : attribution OSM/ODbL, Kiel Institute, NASA FIRMS, DeepStateMap, ISW, affichée dans la scène.

## 4. Approches envisagées

| | Description | Pour | Contre |
|---|---|---|---|
| A | Carte 2D/2,5D comme socle, frise globale, 3D seulement en mode bataille | Léger, lisible, rapide à faire | Moins immersif |
| **B (choisie)** | Jumeau 3D : globe, relief, deck.gl (arcs, colonnes, extrusions, front animé) | Immersif, montre les flux (frappes, aide) et le terrain | Plus lourd, 2 à 3 fois plus long ; risque de l'effet « waouh » |
| C | Salle de crise en tuiles (grille de chiffres et mini-cartes) | Vision d'ensemble immédiate | Carte secondaire, pas d'exploration de bataille |

L'utilisateur a choisi B. Les anti-objectifs de la section 2 servent de garde-fous contre son principal risque.

## 5. Conception

### 5.1 Structure de l'écran

```
┌──────────────────────────────────────────────────────────────────────┐
│ ◉ Observatoire   Ensemble · Front · Frappes · Énergie · Aide · Hybride · Pertes · Diplomatie   🔍 │
│ [bandeau d'indicateurs du jour, cliquables]                         │
│                                                     ┌─────────────┐ │
│                                                     │ panneau     │ │
│              SCÈNE 3D PLEIN ÉCRAN                   │ contextuel  │ │
│      (globe → théâtre → bataille, relief, couches)  │ (translucide│ │
│                                                     │  repliable) │ │
│                                                     └─────────────┘ │
│ ▶ 1×  ══════════════════════════●═══════  24/02/2022 ─── 05/12/2026  │
│       (densité d'événements dessinée sous la frise)                 │
└──────────────────────────────────────────────────────────────────────┘
```

- **Barre haute** :
  - les lentilles ;
  - une recherche de lieu ou de bataille (répertoire OSM + batailles + oblasts) ;
  - l'état de fraîcheur des données, comme aujourd'hui.
- **Bandeau d'indicateurs** : 5 ou 6 chiffres du jour, chacun avec son déclarant. Cliquer sur un chiffre ouvre la
  lentille correspondante.
- **Scène** : toute la surface.
- **Panneau** : à droite sur grand écran, en volet du bas sur mobile. Il contient les graphiques, les listes et les
  encadrés « revendiqué / mesuré ».
- **Frise** :
  - pas d'un jour ;
  - boutons lecture/pause et vitesses (1 semaine/s, 1 mois/s) ;
  - sous la frise, un histogramme de densité (frappes et changements de localités) pour repérer les moments forts.
- **URL** : elle porte l'état complet (`#lens=front&t=2026-11-30&battle=kostiantynivka&cam=…`), pour partager une
  vue ou revenir à une vue.

### 5.2 Lentilles et couches

| Lentille | Scène | Panneau |
|---|---|---|
| **Ensemble** (accueil) | Globe qui se pose sur l'Ukraine. Territoire occupé en relief rouge sombre, alertes des dernières 24 h en lueur par région, points chauds (batailles) pulsant selon leur rythme | Synthèse « ce qui a changé » (contenu de l'accueil actuel), lien vers chaque lentille |
| **Front** | Territoire occupé et zone grise à la date de la frise, gains de la semaine en surbrillance, localités ayant changé de mains (marqueurs) | Rythme par secteur, liste des localités, liste des batailles (clic = mode bataille) |
| **Frappes** | Arcs animés des zones de lancement vers les régions visées (jour de la frise). Régions en colonnes 3D selon les alertes. Feux NASA en points incandescents | Séries lancés/interceptés, régions visées, feux, comparaison des déclarations RU/UA sur les drones |
| **Énergie** | Ukraine : régions privées de courant assombries, régions sous coupures programmées hachurées. Russie : sites pétroliers en colonnes (nombre de frappes revendiquées), anneau si un feu satellite confirme | Calendrier des coupures, frappes pétrolières (revendiqué / feu mesuré) |
| **Aide** | Globe tourné vers l'ouest : arcs des donateurs vers Kyiv, épaisseur = montant alloué jusqu'à la date de la frise | Classement des donateurs (militaire, financier, humanitaire, % du PIB), séries mensuelles, mode d'acquisition des armes, matériel lourd |
| **Hybride** | Europe : incidents en points pulsants par catégorie | Matrice pays × catégorie, liste filtrable |
| **Pertes** | Scène en retrait (assombrie) | Graphiques actuels, toutes sources séparées |
| **Drones** (onglet du panneau Frappes) | comme Frappes | Production annoncée et guide (page Drones actuelle) |
| **Diplomatie** | Capitales des acteurs en points, intensité = nombre de déclarations | Matrice acteur × thème, frise, liste (vue géopolitique actuelle) |

Les revendications russes non vérifiées et zones d'infiltration de l'ISW (page Carte actuelle) deviennent une
couche activable de la lentille Front. *Choix du concepteur : aucune fonction actuelle n'est perdue.*

Le fil OSINT est une **couche transversale** : on peut l'activer dans toute lentille. Ses lieux s'allument et un clic
ouvre l'item ; ses filtres actuels sont conservés dans le panneau.

### 5.3 Mode bataille

On y entre depuis la lentille Front, la recherche ou un point chaud de la vue d'ensemble.

1. La **caméra** vole vers la zone : inclinaison d'environ 60°, relief exagéré (×1,5 à ×2) pour lire hauteurs et
   vallées, noms des localités au sol.
2. Le **front s'anime** sur l'image de la frise. Les instantanés hebdomadaires sont découpés autour de la zone et
   l'on passe de l'un à l'autre en fondu. Le territoire occupé est légèrement extrudé, la zone grise hachurée.
3. Les **localités clés** passent de bleu à gris à rouge, à la date où leur statut change (données existantes de
   `battles.json` et `localities.json`).
4. Les **forces en présence** (voir 5.5) :
   - symboles militaires simplifiés : bleu pour l'Ukraine, rouge pour la Russie, échelon (brigade, régiment,
     division), type (mécanisé, assaut, aéroporté…) ;
   - placés dans le secteur de la bataille où l'unité est signalée, visibles sur leur période de présence ;
   - un clic donne la source, la date et le niveau de confiance ;
   - pas de position fine inventée : les unités d'un même secteur sont disposées en grappe lisible le long du front.
5. Le **panneau** contient :
   - la courbe de surface occupée et contestée (curseur synchronisé avec la frise) ;
   - le rythme ;
   - une **chronologie** : changements de localités, items OSINT localisés, pics d'alertes, feux ;
   - l'encadré « revendiqué / mesuré » de la bataille.
6. La **lecture** sur la frise rejoue la bataille depuis sa date de début.

### 5.4 Principe « revendiqué / mesuré »

Chaque lentille a un encadré qui confronte une revendication à une mesure indépendante, à partir de ce qui existe
déjà ou va exister :

| Revendication | Mesure indépendante |
|---|---|
| Frappes pétrolières revendiquées par l'état-major ukrainien (`energy/ru_oil.json`) | Feu NASA à moins de 25 km dans les 48 h |
| Drones « abattus » selon le ministère russe (`strikes/ru_mod_drones.json`) | Drones lancés et interceptés selon l'armée de l'air ukrainienne (camps opposés, rien n'est fusionné) |
| Pertes déclarées (état-major ukrainien) | Morts identifiés nominativement (Mediazona, UALosses) |
| Avancée annoncée sur une localité (presse, OSINT) | Statut de la localité sur la carte du front à la même date |

### 5.5 Données nouvelles ou transformées (pipeline)

1. **Images du front pour l'animation**
   - Vue d'ensemble : une image par semaine, géométrie simplifiée, quantifiée et compacte, un fichier par semaine.
     Cible : quelques dizaines de Ko par semaine.
   - Mode bataille : une image par semaine découpée à 2× le rayon de la zone, un fichier par bataille.
   - Un index des images.
2. **Zones de lancement des frappes.** Extraites des bilans de l'armée de l'air (« з Брянської та Курської обл. »,
   « з акваторії Чорного моря », « з повітряного простору Вологодської обл. »…). Un champ s'ajoute aux bilans, et un
   répertoire des zones de lancement associe chaque zone à un point de départ approximatif (centre de région,
   point en mer). Historique : relecture du canal (environ 1 h en tâche de fond).
3. **Forces par bataille** : `data/battles/forces.yaml`, saisie datée et sourcée.
   - Champs : bataille, camp, désignation, type, échelon, **point d'ancrage indicatif** lon/lat dans la zone
     (« nord de Kostiantynivka »), date de début, date de fin (ou en cours), URL de la source, confiance
     (confirmée / probable / signalée).
   - *Choix du concepteur : un point d'ancrage plutôt que des sous-secteurs dessinés, pour ne pas avoir à tracer
     et maintenir des formes.*
   - Ce fichier **remplace** `data/forces/units.yaml` (vide aujourd'hui), et le collecteur `forces.py` est adapté.
   - Fusion à l'affichage avec les unités relevées automatiquement dans le fil OSINT, marquées « signalée ».
   - **Qui remplit ce fichier et à partir de quoi : question ouverte (section 7).**
4. **Aide par donateur et par mois** : extraction supplémentaire de `data_explorer.csv` (déjà téléchargé) pour que
   l'épaisseur des arcs suive la frise (cumul alloué à la date). *Choix du concepteur.*
5. **Chiffres du bandeau d'indicateurs** : petit fichier `summary.json` pré-calculé, pour que la première image
   n'attende pas tous les fichiers.
6. Existant à afficher, déjà collecté : énergie (`energy/*.json`), aide (`aid/kiel.json`), alertes, feux, hybride,
   localités, batailles.

### 5.6 Organisation du code web

- On garde Vite + TypeScript, sans framework. Un **état central** minimal (lentille, date, bataille, couches
  actives, caméra), observable et synchronisé avec l'URL.
- La **scène** (MapLibre globe, relief, deck.gl superposé) est créée une seule fois. Les lentilles fournissent des
  couches deck.gl et des contenus de panneau ; changer de lentille ne recrée pas la scène.
- Le code actuel des vues est réutilisé dans le panneau : agrégations, graphiques, filtres OSINT, rendu sûr du texte.
- Chargement à la demande par lentille et par bataille.
- Repli 2D (projection plane, sans relief ni extrusion) si WebGL2 est absent ou si le rendu est trop lent.

### 5.7 Tests et vérification

- Fonctions pures (état, URL, agrégations, préparation des couches) : tests unitaires vitest.
- Parcours de bout en bout Playwright, sur les données de test :
  - accueil → lentille → bataille → lecture de la frise ;
  - partage d'URL ;
  - absence d'erreur console ;
  - repli 2D.
- Performance : la CI (sans carte graphique, WebGL logiciel) bloque sur le **temps de première image**, le **poids
  du code** et le **poids des données** chargées par lentille ; les images par seconde se mesurent à la main sur un
  portable et un téléphone réels à chaque jalon. Les tests Playwright, absents de la CI aujourd'hui, y sont ajoutés.
  *Choix du concepteur.*
- Pipeline : tests des nouveaux calculs (images du front, zones de lancement, forces), validation par schéma.

### 5.8 Coexistence avec le site actuel

Dès le jalon 1, la scène devient la page d'accueil. Les anciennes pages restent accessibles à leurs adresses
(`#/frappes`, `#/pertes`…) via un lien « vues classiques », jusqu'à l'étape 6 où elles disparaissent une fois
leur contenu repris dans les lentilles. Le routeur distingue les deux formes d'adresse (`#/page` ancien,
`#lens=…` nouveau). *Choix du concepteur.*

Périodes sans données (front avant le 03/04/2022, alertes par région avant le 05/09/2026, fichiers non encore
produits en CI) : la frise les grise et la couche affiche « pas de données à cette date ».

## 6. Ce qui est laissé au constructeur

- Palette, typographie, détails des animations et des transitions, dans l'esprit sombre actuel, accessible
  (contrastes, pas d'information portée par la seule couleur).
- Découpage exact des fichiers et des modules, format compact des images du front.
- Simplification des géométries, tant que les seuils de performance et la lisibilité au zoom de bataille tiennent.
- Ordre de construction (proposé ci-dessous, ajustable).

Ordre proposé :

1. Scène, état et frise, avec la lentille Front et le **mode bataille sur Kostiantynivka** : premier jalon montré à
   l'utilisateur.
2. Ensemble et bandeau.
3. Frappes (avec les zones de lancement).
4. Énergie et Aide.
5. Hybride, Pertes, Diplomatie, couche OSINT.
6. Suppression des anciennes pages, mise à jour des tests et du README.

## 7. Décisions de l'utilisateur

- **Forces en présence (option 1, choisie le 05/12/2026)** : le constructeur alimente `forces.yaml` lui-même,
  bataille par bataille, en commençant par Kostiantynivka (jalon 1). Sources joignables : DeepState, canaux
  Telegram des brigades ukrainiennes et de l'état-major, ministère russe de la Défense, presse. Chaque unité est
  datée, sourcée par un lien et qualifiée (confirmée : plusieurs sources indépendantes ou l'unité elle-même ;
  probable : une source sérieuse ; signalée : mention isolée ou relevé automatique). Les unités russes viennent
  surtout de sources ukrainiennes : l'interface l'indique. L'utilisateur corrige au besoin.
- Statut : conception validée le 05/12/2026.

## 8. Jalon 1 — livré le 05/12/2026

Plan : `docs/superpowers/plans/2026-12-05-jumeau-3d-jalon-1.md`. Livré : scène (globe, relief), état dans l'URL,
frise, lentille Front, mode bataille sur Kostiantynivka (13 unités saisies, 7 UA / 6 RU), repli 2D, parcours e2e et
budgets en CI. Mesures (données réelles, WebGL logiciel) : lentille Front 74 Ko compressés, bataille +46 Ko,
première image 1,8 s, code de la scène 551 Ko gzip.

Écarts assumés :
- deck.gl 9.4 ne gère pas encore MapLibre 6 : petite adaptation (`shimTransform`) à retirer à la prochaine version.
- En mode bataille, les couches sont dessinées par-dessus le relief, sans extrusion (le relief les masquait).
- Zone grise en gris translucide plutôt qu'hachurée ; courbe de la bataille en SVG plutôt qu'uPlot.
- Hors bataille, le relief est désactivé (invisible à cette échelle, coûteux en tuiles).
- Forces sourcées uniquement par Telegram (état-major UA, DeepState, ministère russe) : la presse n'était pas
  joignable depuis l'environnement de construction. Les unités russes viennent ici de sources russes ; l'interface
  affiche le décompte réel par déclarant.

## 9. Jalon 1-bis (vue satellite) — livré le 05/12/2026

Conception : `docs/superpowers/specs/2026-12-05-vue-satellite-design.md` ; plan :
`docs/superpowers/plans/2026-12-05-vue-satellite.md`. deck.gl est retiré : tout est en MapLibre 6.21 natif
(imagerie Sentinel-2 2024 puis Esri au zoom fin, relief Terrarium, ciel, globe ; ligne de contact, gains et pertes
calculés par le pipeline ; cartouches de bataille repliables en pastilles, cartouche d'indicateurs, unités en
symboles, barre haute, frise vitrée, tiroir « Détails », légende compacte, badge d'imagerie). Mesures (données
réelles, WebGL logiciel) : code de la scène 313 Ko gzip (551 avant), lentille Front 90 Ko, bataille +60 Ko,
première image 2,2 s.

Écarts assumés :
- Relief activé juste après le chargement plutôt que dans le style (sinon première image > 20 s en rendu
  logiciel) ; exagération 2,2 en bataille au lieu de 1,6 (le relief du Donbass restait imperceptible).
- Badge : le fondu Sentinel-2 → Esri couvre toute l'image, il nomme donc une seule source selon le zoom au centre
  (pas de « premier plan / horizon »).
- Ligne de contact : heuristiques pipeline (écart de 0,03° à la frontière, morceaux < 28 km collés à la frontière
  écartés sauf s'ils s'en éloignent de plus de 0,16°) pour supprimer les artefacts littoraux.
- Points de localités de la vue d'ensemble vides tant que `localities.json` n'est pas produit par le pipeline (corrigé, §9.1).

### 9.1 Corrections visuelles après relecture (06/12/2026)
- Territoire occupé : teinte rouge sombre à 5-6 %% d'opacité ; dégradé côté occupé par une bande de ligne large,
  floue et décalée à gauche (le pipeline oriente la ligne de contact, territoire occupé toujours à gauche).
- Ombrage du relief (`hillshade`, lumière rasante nord-ouest 25°, ombres sombres, reflets faibles), source raster-dem
  distincte, ajouté après la première image ; plus marqué au zoom de bataille.
- Cartouches de la vue d'ensemble décalés au nord-ouest (puis ouest, nord, nord-est ; jamais au sud, côté occupé),
  reliés au point par un trait ; ils évitent la ligne de front projetée, les autres points et traits ; 4 au plus
  déployés, les autres en pastille.
- Mode bataille : vignette (anneaux sombres de 0,55 R au cercle de découpe, voile uniforme au-delà) plutôt qu'une
  limitation de caméra : le bord des données s'estompe même en dézoomant. Cartouche de chiffres en position fixe,
  à droite sous le bandeau.
- Étiquettes : à l'étranger, seules six capitales voisines (sans Moscou) en vue lointaine ; noms de pays limités
  aux voisins ; villages et `name:fr` douteux (homonymies, formes russes) remplacés par `name:latin`.
  « Niou-Iork » était Niu-York, bourg de l'oblast de Donetsk (près de Toretsk), désormais écrit ainsi.
- Localités : Overpass n'est pas joignable depuis l'environnement de collecte, le répertoire n'avait jamais été
  créé ; repli sur la couche `place` des tuiles OpenFreeMap (mêmes données OSM). `front/localities.json` existe.
