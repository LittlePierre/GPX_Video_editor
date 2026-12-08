# Plan de réalisation et de tests

## 1. Résultat attendu

Application de bureau locale permettant de charger une vidéo MP4 et une trace GPX, de naviguer dans les deux vues, de conserver plusieurs plages temporelles, d'associer chaque plage vidéo à une plage GPX, puis d'exporter une vidéo MP4, un GPX recalé et éventuellement un XML de contrôle Incyclist.

Le premier livrable doit :

- rester non destructif pour les fichiers source ;
- présenter les erreurs et les incompatibilités sans masquer les données douteuses ;
- permettre au moins deux plages conservées avec association, réordonnancement et export ;
- produire des sorties vérifiables automatiquement ;
- fonctionner hors connexion pour la carte : affichage local de la trace sans fond de carte obligatoire.

## 2. Constats sur les échantillons

Les données locales ont été inspectées sans modification :

- La vidéo `FR_Le_petit_Menglonnais.mp4` fait 1783 secondes, avec une résolution 1280 x 720, 30 images/s, 53490 images et le codec AV1.
- Le GPX associé contient 1783 points dans un seul segment, avec 1783 horodatages strictement croissants sur 1782 secondes.
- Le GPX contient une altitude, une vitesse `gte:gps`, une fréquence cardiaque et une cadence Garmin.
- `Afternoon_Ride.gpx` contient 4133 points dans un seul segment, avec des horodatages strictement croissants sur 6245 secondes.
- Ce GPX contient notamment une puissance, une fréquence cardiaque et une cadence, sans format d'extension strictement identique au premier exemple.
- Le XML Incyclist d'exemple confirme les champs `video-file-path`, `gpx-file-path`, `framerate`, `start-frame` et `end-frame`.
- FFmpeg, ffprobe, Python 3.12 et lxml sont disponibles dans l'environnement actuel. PySide6, gpxpy, pytest, PyQt6 et Folium ne sont pas encore installés.

Ces mesures sont des données de validation locales, pas des limites imposées à tous les fichiers.
Après l'initialisation (Étape 0), l'environnement `.venv` utilise Python 3.12.3, PySide6-Essentials 6.12.1, lxml 6.2.1, pytest 8.4.2, Ruff 0.17.6 et build 1.6.1. PySide6-Addons 6.12.1 a été ajouté à l'étape 4 pour Qt Multimedia. FFmpeg et ffprobe sont en version 6.1.1.

## 3. Décision technique proposée

Choix retenu pour le MVP :

- **Application :** Python 3.12 + PySide6 / Qt.
- **Vidéo :** ffprobe pour l'analyse et FFmpeg pour les coupes/export.
- **GPX/XML :** lxml pour la lecture, les namespaces, les extensions et l'écriture contrôlée.
- **Carte :** tracé local dans une `QGraphicsView` ou équivalent Qt, sans téléchargement de tuiles.
- **Tests :** pytest pour les tests unitaires et d'intégration ; Qt offscreen pour les tests d'interface légers.
- **Format de projet :** JSON versionné.
- **Construction :** outils standardisés dans le dépôt, par exemple `python -m pytest`, `python -m build` ou un packaging ciblé seulement après validation du choix d'installateur.

Justifications :

- PySide6 facilite une interface de bureau avec lecteur, carte locale et dialogues natifs.
- FFmpeg/ffprobe sont déjà utilisés localement et offrent une précision supérieure à un découpage géré uniquement par la couche UI.
- lxml gère correctement les namespaces XML et les éléments inconnus.
- Le traçage local évite une dépendance réseau au démarrage.

Les dépendances Python et leurs versions sont inscrites dans `pyproject.toml`. PySide6-Essentials et PySide6-Addons sont utilisés pour les widgets et Qt Multimedia ; Qt WebEngine n'est pas nécessaire.

## 4. Architecture cible

Découper le logiciel en modules indépendants :

```text
src/
  app.py                 # démarrage de l'application
  models/
    project.py           # modèle de projet
    media.py             # métadonnées vidéo
    track.py             # structure GPX normalisée
  services/
    media_probe.py       # appel et parsing ffprobe
    video_export.py      # construction et exécution FFmpeg
    gpx_io.py            # lecture/écriture GPX namespace-aware
    incyclist_xml.py     # génération du XML
    project_io.py        # ouverture/sauvegarde JSON
  editor/
    main_window.py
    video_view.py
    map_view.py
    range_editor.py
  core/
    ranges.py            # plages et validation
    synchronization.py   # correspondance linéaire
    history.py           # annulation/rétablissement
tests/
  fixtures/              # petits fichiers synthétiques uniquement
  unit/
  integration/
  manual/
```

Ajouter des interfaces métier simples sous forme de fonctions/classes sans dépendance directe à Qt. Les services FFmpeg doivent recevoir des chemins et paramètres typés, retourner des résultats structurés et ne jamais modifier les fichiers source.

## 5. Format du projet sauvegardé

Proposer un JSON versionné, par exemple `project_name.gpv.json` :

```json
{
  "format_version": 1,
  "video": {"path": "/chemin/video.mp4"},
  "gpx": {"path": "/chemin/trace.gpx"},
  "ranges": [
    {
      "id": "uuid",
      "video": {"start": 10.0, "end": 25.5},
      "gpx": {"start": "2025-08-16T11:35:02Z", "end": "2025-08-16T11:35:17Z"},
      "order": 0
    }
  ],
  "export": {"incline_xml": false},
  "unsaved_changes": false
}
```

Règles :

- conserver les chemins résolus ; enregistrer aussi un chemin relatif au projet quand possible ;
- garantir des identifiants uniques ;
- valider toutes les valeurs à l'ouverture ;
- signaler explicitement une source déplacée, manquante ou incompatible ;
- ne jamais importer automatiquement un fichier à l'insu de l'utilisateur.

## 6. Règles de conversion temporelles

1. La position vidéo est représentée en secondes depuis le début du fichier.
2. Chaque position GPX est représentée en UTC après parsing explicite des horodatages.
3. Dans une plage associée, les bornes vidéo et GPX sont reliées linéairement :
   `gpx_time = gpx_start + (video_time - video_start) * (gpx_duration / video_duration)`.
4. Le mapping inverse utilise la même formule.
5. Si les durées vidéo et GPX diffèrent, l'écart est calculé et affiché ; la vidéo n'est ni accélérée ni ralentie implicitement.
6. Pour l'export GPX, les temps sont normalisés à partir de 1970-01-01T00:00:00Z. Chaque plage exportée commence à l'offset cumulé correspondant à ses précédentes plages conservées :
   `output_time = base + elapsed_exported_video_time`.
7. Les pauses entre plages sont supprimées du résultat GPX.
8. Les points exacts sont conservés ; les frontières peuvent être interpolées linéairement, dans le même segment, uniquement pour les coordonnées et l'altitude. Toute interpolation doit être indiquée dans les avertissements. Le GPX exporté exclut les extensions et ne conserve aucune métadonnée, nom, commentaire, lien ou donnée personnelle.
9. Chaque plage source conservée devient un nouveau segment GPX dans l'ordre de sortie. Aucun point n'est ajouté entre deux segments discontinus.

## 7. Découpe en étapes

### Étape 0 - Initialisation du dépôt

Travaux :

- ajouter `pyproject.toml` avec les dépendances, les scripts pytest et les outils de formatage ;
- créer les dossiers `src`, `tests` et `tests/fixtures` ;
- créer un environnement virtuel ;
- installer PySide6, lxml et pytest ;
- ajouter les commandes documentées pour l'application, les tests et le build ;
- vérifier les licences des dépendances.

Tests de sortie :

- import du paquet ;
- lancement d'une fenêtre minimale ;
- exécution de `ffmpeg -version` et `ffprobe -version`.

Critère de passage : l'environnement est reproductible et les commandes de base fonctionnent.

### Étape 1 - Parsing vidéo

Travaux :

- implémenter `media_probe.py` avec `ffprobe` ;
- extraire durée, largeur, hauteur, taux moyen, taux réel, codec et nombre d'images si disponible ;
- mesurer la durée depuis les PTS plutôt que depuis un format présumé ;
- rendre les métadonnées partielles ou absentes explicites.

Tests ciblés :

- métadonnées exactes du MP4 d'exemple ;
- fichier absent ;
- fichier invalide ;
- chemin contenant des espaces ou accents ;
- fichier sans flux vidéo ;
- durée non disponible avec message actionnable.

Critère de passage : aucune métadonnée ambiguë n'est présentée comme valide.

### Étape 2 - Parsing GPX robuste

Travaux :

- lire les métadonnées, pistes, segments, points, coordonnées, altitude, temps et extensions ;
- résoudre les éléments par namespace local ;
- conserver les extensions inconnues dans une représentation XML ;
- identifier les points sans temps, horodatages non croissants, segments multiples, tracé vide et coordonnées invalides ;
- préserver les chaînes originales pour les champs disponibles.

Tests ciblés :

- les deux GPX d'exemple sont chargés ;
- vitesse, fréquence cardiaque et cadence du premier ;
- puissance du second ;
- GPX sans segment ;
- point sans temps ;
- temps dupliqué ou décroissant ;
- namespace par défaut ;
- namespaces préfixés différents ;
- extension inconnue conservée ;
- chemins avec caractères accentués.

Critère de passage : les incompatibilités sont des avertissements ou erreurs précis, jamais des corrections silencieuses.

### Étape 3 - Modèle des plages et annulation/rétablissement

Travaux :

- créer les classes/structures pour les plages vidéo, GPX et associations ;
- valider début/fin, limites, chevauchements et ordre ;
- implémenter l'historique avant/après pour création, modification, suppression et réordonnancement ;
- afficher la durée de chaque côté et l'écart.

Tests ciblés :

- début égal ou supérieur à fin ;
- limite hors vidéo ou hors GPX ;
- chevauchements ;
- plusieurs plages séparées ;
- réordonnancement ;
- annulation/rétablissement ;
- aucune modification des sources.

Critère de passage : une plage invalide ne peut pas entrer dans un export.

### Étape 4 - Premier parcours vertical

Travaux :

- charger un MP4 et un GPX ;
- afficher une fenêtre de lecture minimale ;
- afficher la trace dans une vue locale ;
- définir une plage vidéo simple ;
- définir une plage GPX simple ;
- associer les deux plages ;
- ouvrir le récapitulatif ;
- exporter une première sortie vidéo MP4 ; l'export GPX complet reste prévu à l'étape 8.

Tests ciblés :

- intégration du chargement fichier ;
- sélection des bornes ;
- association cohérente ;
- synchronisation aller-retour ;
- export de synthèse court.

Critère de passage : deux fichiers réels peuvent être chargés et une plage peut être exportée bout en bout.

### Étape 5 - Navigation synchronisée

Travaux :

- connecter lecture/pause, barre temporelle et navigation image par image ;
- mettre à jour le marqueur GPX depuis la position vidéo ;
- sélectionner un point GPX met à jour la position vidéo via le mapping ;
- afficher les segments conservés et supprimés ;
- empêcher le chargement en doublon si un média est incompatible.

Tests ciblés :

- bornes aux extrêmes ;
- position exacte sur un point ;
- position entre deux points ;
- durées égales ;
- durées différentes ;
- pas de GPX après la fin de la plage ;
- navigation dans les deux sens.

Critère de passage : la position vidéo et la position GPX restent toujours explicables par une formule visible.

### Étape 6 - Montage complet

Travaux :

- édition séparée des bornes vidéo et GPX ;
- ajout, modification, suppression et réordonnancement des plages ;
- avertissement avant fermeture avec modifications non exportées ;
- sauvegarde/rouverture du projet ;
- gestion des sources déplacées.

Tests ciblés :

- sauvegarde puis ouverture à l'identique ;
- source déplacée ;
- projet JSON invalide ;
- modification non enregistrée ;
- deux plages conservées ;
- ordre de sortie différent de l'ordre temporel source si cela est volontaire.

Critère de passage : au moins deux plages associées peuvent être organisées puis exportées dans l'ordre choisi.

### Étape 7 - Export vidéo

Travaux :

- demander les destinations avant traitement ;
- avertir avant remplacement ;
- construire une liste de segments FFmpeg dans l'ordre des plages conservées ;
- proposer par défaut le réencodage H.264/AAC pour une coupe à l'image près ;
- proposer la copie des flux en option pour conserver les paramètres d'origine ;
- recaler les PTS à partir de 0 ;
- concaténer puis relire les sorties ;
- afficher la progression, permettre l'annulation, et signaler erreurs et chemin final.

Comportement du choix de précision :

- **Réencodage H.264/AAC (par défaut)** : coupe à l'image près ; la durée doit être dans une
  tolérance de ±0,50 s.
- **Copie sans réencodage (optionnelle)** : conserve les flux vidéo/audio et leurs
  codecs ; les coupes dépendent des images-clés. Chaque segment est mesuré et la
  copie est refusée si son écart dépasse ±0,50 s, afin de ne pas inclure un passage
  non sélectionné. L'interface indique alors de choisir le réencodage.

Tests ciblés :

- sortie décodable ;
- durée dans la tolérance annoncée ;
- coupe sur une frame exacte ou au nearest frame documenté ;
- plusieurs plages ;
- chemin destination inaccessible ;
- export existant ;
- interruption du processus ;
- échec FFmpeg ;
- aucun remplacement de la source.

Critère de passage : le fichier de sortie est lisible, sa durée correspond aux plages et les sources sont intactes.

### Étape 8 - Export GPX

Travaux :

- parcourir les points sélectionnés dans l'ordre des plages ;
- n'exporter que les coordonnées, l'altitude disponible et les nouveaux horodatages ;
- exclure toutes les extensions, métadonnées, noms, commentaires, liens et données personnelles (fréquence cardiaque, puissance, cadence, vitesse, etc.) ;
- gérer les frontières avec interpolation documentée ;
- recalculer les horodatages avec offsets cumulés ;
- produire des segments séparés à chaque discontinuité ;
- supprimer les liaisons artificielles ;
- signaler les intervalles sans point.

Tests ciblés :

- horodatages strictement croissants ;
- première sortie à 1970-01-01T00:00:00Z ;
- durée finale correspondant à la durée vidéo dans la tolérance ;
- deux plages produit deux segments ;
- pas de point hors sélection ;
- absence d'extensions et de champs personnels, y compris si la source en contient ;
- frontière entre points ;
- plusieurs pistes/segments sources ;
- sortie atomique et source intacte ;
- métadonnées source absentes de la sortie.

Critère de passage : les sorties ne contiennent que position, altitude disponible et nouveau temps ; elles restent géographiquement cohérentes, triées et compatibles avec un parseur GPX standard.

### Étape 9 - XML Incyclist

Travaux :

- générer le modèle à partir du fichier XML d'exemple ;
- renseigner les noms de fichiers ;
- renseigner le framerate mesuré ;
- renseigner `start-frame` et `end-frame` réellement exportés ;
- générer un identifiant unique si requis ;
- conserver les informations optionnelles avec échappement XML ;
- ne pas affirmer la compatibilité sans test Incyclist disponible.

Tests ciblés :

- XML valide ;
- chemins et noms corrects ;
- taux de trames cohérent ;
- numéros de frames cohérents ;
- caractères accentués ;
- identifiant unique ;
- XML existant non écrasé sans confirmation.

Critère de passage : les valeurs sont mesurées et le XML est lisible.

### Étape 10 - Consolidation qualité

Travaux :

- revue des erreurs utilisateur ;
- revue de la gestion mémoire ;
- exécution progressive des opérations longues ;
- vérification du comportement sur fenêtres petites ;
- documentation d'installation, lancement, test et construction ;
- ajout des scripts de vérification automatisée ;
- rédaction du compte rendu manuel.

Critère de passage : l'application reste réactive, les actions à entreprendre sont expliquées et les sources sont non destructives.

## 8. Matrice globale des tests

| Domaine | Tests automatisés | Validation manuelle |
|---|---|---|
| Vidéo | ffprobe, formats invalides, chemins particuliers | lecture/pause/barre temporelle |
| GPX | deux formats, namespaces, extensions en entrée, temps | trace visible avec marqueur |
| Synchronisation | mapping aller/retour | comparaison vidéo/carte |
| Plages | validation, chevauchement, historique | ajout, modification, suppression |
| Projet | sauvegarde, ouverture, sources déplacées | fermeture avec modification |
| Export vidéo | décodage, durée, échec | lecture de chaque plage |
| Export GPX | ordre, temps, segments, champs autorisés, confidentialité | import dans un outil GPX |
| XML | champs, échappement, unicité | lecture/inspection |
| Qualité | pytest, lint, build | grande taille, chemin accentué |

## 9. Jeux de données synthétiques à créer

Créer de petits fichiers temporaires pour couvrir les cas difficiles sans redistribuer les médias tiers :

- GPX vide ;
- GPX sans horodatage ;
- GPX temps dupliqués/décroissants ;
- GPX avec plusieurs segments ;
- GPX avec namespace inconnu ;
- GPX avec interpolation de frontière ;
- GPX source contenant des extensions et métadonnées qui ne doivent pas apparaître dans l'export ;
- vidéo courte synthétique générée avec FFmpeg ;
- projet avec deux plages ;
- projet avec source déplacée ;
- XML avec caractères accentués.

Conserver les fichiers réels présents dans `example` et `track` en lecture seule.

## 10. Essai manuel obligatoire

1. Ouvrir la vidéo et le GPX d'exemple.
2. Vérifier les durées affichées : 1783 secondes pour la vidéo et 1782 secondes de trace.
3. Vérifier la carte hors connexion et le marqueur.
4. Sélectionner au moins deux plages vidéo et GPX.
5. Associer les plages et vérifier les écarts de durée.
6. Réordonner une plage puis revenir à l'ordre source.
7. Lancer l'export dans un dossier temporaire.
8. Vérifier que les sources sont inchangées.
9. Vérifier la sortie MP4 avec `ffprobe`.
10. Vérifier le GPX exporté avec un parseur XML/GPX :
    - horodatages strictement croissants ;
    - segments discontinus séparés ;
    - première sortie normalisée ;
    - seuls position, altitude disponible et nouveau temps présents ;
    - aucune extension, métadonnée ou donnée personnelle présente.
11. Générer le XML et vérifier les noms, framerate et frames.
12. Sauvegarder le projet, fermer l'application et rouvrir le projet.
13. Reproduire avec `track/Afternoon_Ride.gpx`.

## 11. Vérification des exports

Après chaque export, exécuter au minimum :

```bash
ffprobe -v error -show_entries format=duration:stream=codec_name,width,height,r_frame_rate,avg_frame_rate,duration,nb_frames -of json sortie.mp4
```

Puis charger le GPX exporté dans les tests XML/GPX et vérifier :

- lecture des points ;
- coordonnées valides ;
- horodatages strictement croissants ;
- durée couverte ;
- nombre et limites des segments ;
- présence exclusive des coordonnées, altitudes disponibles et nouveaux temps ;
- absence d'extensions et de données personnelles ;
- absence de liaisons géographiques entre segments discontinus.

## 12. Commandes prévues

Depuis la racine du dépôt, ces commandes utilisent explicitement l'environnement
virtuel `.venv` :

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e ".[dev]"
.venv/bin/gpx-video-editor
.venv/bin/python -m gpx_video_editor
.venv/bin/python -m pytest
.venv/bin/python -m pytest tests/test_gpx_io.py
.venv/bin/python -m pytest tests/test_app.py
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/python -m build
```

Les tests Qt configurent automatiquement le backend `offscreen`. Pour lancer les
commandes sans préfixer `.venv/bin/`, activer d'abord l'environnement avec
`source .venv/bin/activate`.

## 13. Points bloquants à trancher avant l'implémentation

- nom exact du paquet et du lanceur ;
- version minimale Python prise en charge ;
- système d'exploitation principal de construction ;
- comportement UI pour les durées vidéo/GPX divergentes ;
- tolérance exacte de durée vidéo acceptée ;
- choix d'export résolu à l'étape 7 : réencodage H.264/AAC par défaut, copie
  sans réencodage en option ;
- compatibilité réelle Incyclist à vérifier avec l'outil disponible ;
- licence et redistribution éventuelle des échantillons tiers.

Le choix de l'export vidéo est défini à l'étape 7 : réencodage H.264/AAC par défaut
pour garantir une coupe précise, avec copie sans réencodage disponible en option.

## 14. Critères d'acceptation du livrable

- Les deux GPX d'exemple peuvent être chargés ou une incompatibilité est expliquée précisément.
- Une vidéo peut être chargée et ses métadonnées sont visibles.
- Au moins deux plages sont associées et exportées dans l'ordre choisi.
- Les vues synchronisent les positions dans les deux sens.
- L'annulation/rétablissement couvre les opérations de montage.
- Le projet peut être sauvegardé et rouvert.
- L'export MP4 est décodable et sa durée correspond aux plages retenues.
- Le GPX contient uniquement les positions, altitudes disponibles et horodatages recalculés, sans extensions ni données personnelles.
- Le XML optionnel contient des noms, frames et framerate mesurés.
- Les fichiers source ne sont jamais remplacés.
- Les tests automatiques passent et les commandes sont documentées.
