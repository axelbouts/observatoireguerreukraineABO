# Jumeau 3D — refonte « vue satellite immersive » (jalon 1-bis)

Date : 2026-12-05. Remplace le rendu deck.gl du jalon 1 (voir `2026-12-05-jumeau-numerique-3d-design.md`, §8).
Les données changent peu : précision de la vue d'ensemble, ligne de front calculée, avancées/reprises en mode bataille (§5.5).

## 1. Intention

Le jalon 1 fonctionne mais le rendu est jugé « très médiocre » : contours en escalier, pas de relief visible,
aplat rouge qui écrase tout, fond de carte générique bilingue, panneau latéral en mur de texte.
L'utilisateur veut une **vue satellite immersive, de haute qualité, avec les informations incrustées sur la carte**.
Le but de fond reste : vision d'ensemble d'abord, puis zoom sur une bataille pour comprendre ce qui se passe
réellement, au-delà de ce que disent les médias.

## 2. Objectifs, non-objectifs, anti-objectifs

**Objectifs**
- Fond satellite partout, relief 3D réel, ciel et atmosphère : impression de survoler le terrain.
- Front lisible par-dessus l'image sans la masquer : la **ligne de front** est l'élément le plus saillant.
- Informations incrustées dans la carte (cartouches ancrés au terrain), plus de panneau latéral en texte continu.
- Vue d'ensemble → bataille en un clic, avec vol de caméra.
- Moteur unique MapLibre : suppression de deck.gl et du raccord `shimTransform`.

**Non-objectifs**
- Imagerie récente (payante : Planet, Maxar). Pas de globe à la Google Earth (CesiumJS écarté : +3 Mo, clé ion).
- Nouvelles données, nouvelles lentilles (frappes, énergie… restent aux jalons 3+).

**Anti-objectifs** (échec même si « ça marche »)
- Présenter l'image satellite comme actuelle : la date de l'imagerie doit toujours être affichée.
- Un aplat coloré qui cache l'image ; des étiquettes qui se chevauchent ; un écran surchargé de texte.
- Un chiffre sans le camp qui l'a déclaré (règle inchangée du projet).

## 3. Contraintes

- Site statique GitHub Pages, pas de clé d'API, pas de serveur.
- Budgets inchangés : JS de la scène ≤ 800 Ko gzip, données lentille Front ≤ 1,5 Mo, mode bataille ≤ +1 Mo,
  première image ≤ 6 s en CI. Les tuiles satellite ne comptent pas dans le budget données (servies par des tiers)
  mais la CI ne doit pas en dépendre (voir §6).
- Licences : Sentinel-2 cloudless (EOX) en CC BY-NC-SA 4.0, Esri World Imagery en usage non commercial ;
  attributions obligatoires et visibles. Site personnel non commercial : compatible.
- CSP de `web/index.html` : ajouter `tiles.maps.eox.at` et `server.arcgisonline.com` (img-src, connect-src).
- Repli sans WebGL2 et mode 2D (`sceneMode`) conservés.

## 4. Approches considérées

- **A. MapLibre seul (retenue par l'utilisateur).** Satellite raster + relief + ciel/brume, couches natives
  (fill/line/symbol) drapées sur le relief, cartouches HTML via `maplibregl.Marker`. Léger, on garde la pile.
- **B. CesiumJS.** Plus beau à l'échelle du globe, mais +3 Mo, réécriture complète, relief de qualité sous clé ion.
- **C. Google Photorealistic 3D Tiles.** Clé payante, couverture quasi nulle en Ukraine. Écartée.

## 5. Conception

### 5.1 Fond de carte (style construit dans le code, plus d'URL de style distante)
- Source raster **Sentinel-2 cloudless 2024** (EOX, WMTS 3857, 256 px) jusqu'au zoom 12, puis **Esri World Imagery**
  à partir du zoom 12 (fondu entre 11,5 et 12,5 par `raster-opacity`).
- Réglages image : légère baisse de saturation et de luminosité (`raster-saturation` ≈ −0,25,
  `raster-brightness-max` ≈ 0,85) pour que les couches de données ressortent.
- Relief : source raster-dem Terrarium existante, actif dès l'ouverture en mode 3D (exagération 1,3 en
  vue d'ensemble, 1,6 en bataille). Pas d'ombrage (l'image satellite contient déjà les ombres).
- Ciel et atmosphère : spécification `sky` de MapLibre (horizon bleuté, brume vers l'horizon).
- Projection globe aux faibles zooms (vue d'ensemble), mercator au-delà (transition native de MapLibre).
- Étiquettes : source vectorielle OpenFreeMap (déjà autorisée) utilisée **uniquement** pour
  frontières (Ukraine soulignée, voisins atténués) et noms de villes (`name:fr`, à défaut `name:latin`),
  blanc à halo sombre, densité réduite. Plus de libellés en double alphabet.
- Badge permanent en bas à droite : « Image : Sentinel-2 2024 » ou « Image : Esri (2019-2023) » selon le zoom,
  et attributions.

### 5.2 Front (couches natives, drapées sur le relief)
- Territoire occupé : remplissage rouge **très transparent** (opacité ≈ 0,15), sans extrusion.
- **Ligne de front** = contour du territoire occupé : deux couches `line` superposées, une large floutée
  (lueur) et une fine vive ; c'est l'élément le plus visible de l'écran.
- Zone contestée : motif hachuré (`fill-pattern`) gris-ambre, contour pointillé.
- Avancées et reprises de la semaine : contour épais rouge vif / bleu, remplissage léger.
- Localités ayant changé de mains : couche `circle` + étiquette `symbol`, avec gestion des collisions.
- Précision de la vue d'ensemble : `OVERVIEW` passe de `(0.01, 3)` à `(0.002, 4)` (≈ 200 m) pour supprimer
  l'escalier en zoomant ; vérifier le budget données (actuellement 74 Ko).
- Fondu entre semaines en mode bataille : par `fill-opacity-transition` / `line-opacity-transition`
  (deux jeux de sources A/B alternés).

### 5.3 Incrustations (HTML ancré au terrain)
- **Vue d'ensemble** : un cartouche par grande bataille, ancré à son centre : nom, tendance 4 semaines
  (km²/sem., couleur selon le camp qui avance), clic = entrer dans la bataille. Les cartouches qui se
  chevauchent se replient en pastille.
- **Bataille** :
  - Cartouche principal ancré à la ville : statut actuel, km² gagnés/perdus depuis le début, depuis 4 semaines.
  - Localités clés : étiquette avec pastille de statut (contrôle ukrainien / contestée / occupée).
  - Unités : couche `symbol` MapLibre avec les icônes SVG existantes (`unitIcon`) enregistrées par `addImage`,
    collisions gérées avec les étiquettes ; survol = fiche unité (déclarant, source, confiance).
- Bandeau haut (flottant, translucide) : titre, date, 3 chiffres clés, sélecteur de lentille.
- Frise temporelle en bas, inchangée dans son fonctionnement, restylée en verre dépoli.
- **Tiroir « Détails »** à droite, fermé par défaut : chronologie, revendications vs carte, sources et
  note de sourçage. Le contenu actuel du panneau y est déplacé, sans le texte de légende qui devient une
  légende compacte en bas à gauche.

### 5.4 Code
- `scene.ts` : construit le style localement ; supprime `MapboxOverlay`, `shimTransform`, `ON_TOP`.
  Nouvelle interface de scène pour les lentilles : `setSource(id, geojson)`, `addLayers(specs)`,
  `removeLayers(ids)`, `addMarker(el, lngLat)`, `addImage(id, img)`. Les lentilles ne connaissent plus deck.gl.
- `lenses/front.ts`, `lenses/battle.ts` : produisent des données GeoJSON et des spécifications de couches
  MapLibre ; le panneau devient incrustations + tiroir.
- Dépendances `@deck.gl/*` retirées de `web/package.json`.

### 5.5 Décisions prises après relecture (mes arbitrages, à contrôler)
- **Ligne de front = ligne de contact seulement.** Le contour brut du territoire occupé longe aussi la frontière
  russe, les côtes et, en mode bataille, le cercle de découpe : la lueur les éclairerait à tort. Le collecteur
  `front_frames` calcule donc un champ `frontline` (MultiLineString) par image : contour de `occupied` moins
  la frontière extérieure de l'Ukraine (union de `data/geo/oblasts.geojson`, tampon ≈ 2 km) et, en bataille,
  moins le cercle de découpe. Schémas `front_frame` et `battle_frames` mis à jour.
- **Avancées/reprises en mode bataille** : calculées dans le pipeline (différence avec l'image précédente),
  champs `gained`/`lost` ajoutés aux images de bataille. Pas de bibliothèque géométrique côté navigateur.
- **Budget de précision** : le budget porte sur ce que charge la lentille à l'ouverture (index + une image,
  74 Ko gzip aujourd'hui ; les images suivantes sont chargées à la demande). Si `(0.002, 4)` fait dépasser
  60 Ko gzip par image, repli à `(0.005, 4)`.
- **Tiroir « Détails » aussi en vue d'ensemble** : rythme par secteur, localités ayant changé de mains,
  liste des batailles (accès clavier et lecteur d'écran, et rattrapage des cartouches repliés).
- **Badge d'imagerie** : nomme la ou les sources effectivement visibles ; dès que le zoom au centre dépasse 11,5
  avec la caméra inclinée, il affiche les deux (« Esri 2019-2023 au premier plan · Sentinel-2 2024 à l'horizon »).

## 6. Tests et vérification
- Tests unitaires : fonctions pures conservées (frames, chronologie, revendications) ; nouvelles fonctions
  de construction de style et de couches testées sur leur sortie (ids, sources, filtres, ordre).
- E2E : les hôtes de tuiles satellite et OpenFreeMap sont interceptés par Playwright et servis par des tuiles
  locales de test, pour que la CI ne dépende d'aucun tiers. Test du badge de date d'imagerie et des attributions.
- Budget JS (doit baisser, deck.gl retiré) et budget première image vérifiés.
- Captures 2x vue d'ensemble et bataille (Kostiantynivka) montrées à l'utilisateur avant de conclure.

## 7. Laissé au constructeur
- Valeurs exactes de couleurs, opacités, largeurs, flou de la lueur, réglages du ciel.
- Algorithme de repli des cartouches qui se chevauchent.
- Organisation des tuiles de test E2E.
