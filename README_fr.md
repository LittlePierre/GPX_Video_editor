# GPX Tagged Video

Application de bureau locale pour synchroniser une vidéo et une trace GPX.
Les étapes de parsing, montage et export MP4 sont réalisées ; le suivi est dans
[SUIVI_AVANCEMENT.md](./SUIVI_AVANCEMENT.md).

## Prérequis

- Python 3.12 ou plus récent.
- FFmpeg et ffprobe disponibles dans le `PATH`.
- Une session graphique Qt pour lancer l'application.
- Sous Ubuntu/Debian, le greffon Qt XCB nécessite `libxcb-cursor0` :
  `sudo apt install libxcb-cursor0`.

Les dépendances Python sont déclarées avec versions fixes dans `pyproject.toml`.
PySide6 Addons fournit Qt Multimedia pour la lecture vidéo ; Qt WebEngine n'est pas
installé.

## Langues

L'interface démarre en anglais par défaut. Le menu « Language » permet de choisir
l'anglais, le français, l'espagnol ou l'allemand ; redémarrez l'application pour
appliquer le changement. Le choix est conservé dans les paramètres de l'application.

Les traductions sont maintenues dans `src/gpx_video_editor/locale/*/LC_MESSAGES/*.po`.
Le module standard `gettext` est utilisé à l'exécution. `python-gettext`, installé
dans `.venv` avec les dépendances de développement, compile les catalogues sans
nécessiter GNU gettext (`msgfmt`) sur le système. `setup_venv.sh` compile les
catalogues pour une installation fraîche, et `run_app.sh` les recompile à chaque
lancement afin d'appliquer les dernières modifications des fichiers `.po`. Le
français reste le texte source de l'interface et n'a donc pas besoin de traduire à
nouveau les chaînes françaises. Pour compiler manuellement :

```bash
./compile_translations.sh
```

## Installation locale

```bash
./setup_venv.sh
```

Le script crée `.venv` si nécessaire, met à jour `pip` et installe le projet en mode
éditable avec les dépendances de développement.
Sur Ubuntu/Debian, si la création ou la réparation de l'environnement virtuel échoue,
installez le paquet `python3-venv` (ou le paquet correspondant à votre version, par
exemple `python3.12-venv`), puis relancez le script. `python3-pip` seul ne fournit pas
`pip` dans `.venv`.

## Lancer l'application et les tests

Depuis la racine du dépôt, utilisez les exécutables de `.venv` directement :

```bash
./run_app.sh
.venv/bin/gpx-video-editor
.venv/bin/python -m gpx_video_editor  # autre façon de lancer l'application
.venv/bin/python -m pytest           # tests automatisés
.venv/bin/python -m pytest tests/test_app.py  # tests de l'interface
.venv/bin/python -m pytest tests/test_timeline.py  # lignes de temps
.venv/bin/ruff check .               # lint
.venv/bin/ruff format --check .      # vérifier le formatage
.venv/bin/python -m build            # construire les distributions
ffmpeg -version
ffprobe -version
ffmpeg -L               # consulter les licences activées dans ce build
```

`run_app.sh` recompile les traductions avant de lancer l'application. Si vous la
lancez directement avec `.venv/bin/gpx-video-editor` ou `python -m gpx_video_editor`,
relancez `./compile_translations.sh` après toute modification des fichiers `.po`.

Les tests Qt sélectionnent automatiquement le backend `offscreen` et n'ont pas
besoin d'un affichage graphique. L'application, elle, nécessite une session
graphique Qt.

Il est aussi possible d'activer l'environnement avant d'utiliser les commandes
habituelles :

```bash
source .venv/bin/activate
gpx-video-editor
python -m pytest
```

Les journaux applicatifs et Qt sont enregistrés dans
`gpx-video-editor.log` sous le dossier de données locales de Qt (sous Linux :
`~/.local/share/gpx-video-editor/gpx-video-editor.log`). Le chemin apparaît aussi
dans la console au démarrage ; les messages INFO ou supérieurs sont affichés dans
la console. Les messages natifs FFmpeg sont séparés dans
`gpx-video-editor-native.log` au même emplacement.

## Analyse des vidéos

Le service `gpx_video_editor.media_probe.probe_video(path)` utilise `ffprobe` pour lire le codec, la résolution, les fréquences d'images et le nombre d'images s'ils sont disponibles. La durée est calculée à partir des PTS et durées de paquets vidéo, sans décoder la vidéo ni se fier à la durée du conteneur. Les métadonnées absentes sont signalées dans `VideoMetadata.warnings`; un chemin absent ou un fichier illisible produit une erreur explicite.

Les tests ciblés s'exécutent avec `.venv/bin/python -m pytest tests/test_media_probe.py`. Ils incluent l'échantillon local et créent des médias synthétiques temporaires pour les cas limites.

## Analyse des traces GPX

Le service `gpx_video_editor.gpx_io.parse_gpx(path)` lit les pistes, segments et points
sans dépendre d'un préfixe XML. Il expose les coordonnées, altitudes, horodatages et
extensions reconnues (vitesse, fréquence cardiaque, cadence et puissance) tout en
conservant la représentation XML des extensions du point. Les problèmes de données,
tels que les points sans temps, les horodatages dupliqués ou décroissants, les
coordonnées invalides et les segments vides, sont ajoutés aux avertissements du
document.

Les tests ciblés s'exécutent avec `.venv/bin/python -m pytest tests/test_gpx_io.py`. Ils couvrent
les deux traces d'exemple, les namespaces préfixés, les extensions inconnues, les
chemins avec caractères accentués et les GPX synthétiques invalides.

## Modèle des plages

Le module `gpx_video_editor.ranges` fournit les structures typées pour les plages
vidéo, les plages GPX et leur association. `RangeEditor` valide les bornes, les limites
des deux médias, les chevauchements et applique l'annulation/rétablissement aux
créations, modifications, suppressions et réordonnancements. `RangeMapping` relie
linéairement les bornes vidéo et GPX et expose leur écart de durée.

## Premier parcours vertical

Lancez `.venv/bin/gpx-video-editor`, ouvrez une vidéo MP4 et une trace GPX, puis définissez
les bornes en secondes dans les champs de sélection. Les temps GPX sont relatifs au
premier point. « Associer les plages » valide les bornes ; le récapitulatif montre
les deux durées et leur écart. La vidéo et la trace sont affichées côte à côte,
avec un tracé GPX utilisable hors connexion. Avant l'association d'une plage, le
marqueur suit la correspondance linéaire entre la durée complète de la vidéo et celle
de la trace ; après association, il suit la plage sélectionnée.

« Exporter la vidéo MP4 » assemble toutes les plages enregistrées dans l'ordre de la
liste. Par défaut, l'export réencode en H.264/AAC pour couper à l'image près
(tolérance de durée ±0,50 s). Cochez « Conserver les paramètres vidéo d'origine »
pour copier les flux sans réencodage : les codecs et paramètres sont conservés,
mais les coupes sont limitées aux images-clés. En mode copie, chaque segment est
mesuré : si les images-clés
produisent un écart supérieur à ±0,50 s, l'export est refusé avec l'instruction de
choisir le réencodage, afin d'éviter d'inclure un long passage non sélectionné.
L'export est vérifié avec ffprobe et par un décodage complet avant publication ; la
progression est affichée et l'opération peut être annulée. Les sources ne sont pas
modifiées et un fichier de destination existant demande confirmation.

« Exporter le GPX » écrit uniquement les coordonnées, l'altitude disponible et les
nouveaux horodatages recalculés à partir des durées vidéo. Chaque plage et chaque
segment source restent séparés ; les frontières sont interpolées linéairement
uniquement dans un segment source. Le fichier ne contient ni métadonnées, ni noms, ni extensions,
ni fréquence cardiaque, puissance, cadence ou vitesse. Les sources ne sont jamais
remplacées ; un export existant demande confirmation.

« Créer XML Incyclist » demande une vidéo MP4 et un GPX déjà exportés, puis crée
le fichier de contrôle XML à côté de l'emplacement choisi. Les chemins relatifs
pointent vers les fichiers sélectionnés ; le framerate et le nombre d'images
proviennent de la vidéo vérifiée, avec les frames numérotées à partir de 1.
Un modèle XML fourni peut être utilisé par l'API Python et ses éléments
`informations` sont conservés ; l'interface crée un modèle neutre pour éviter de
reprendre les métadonnées d'un parcours d'exemple. L'écriture est vérifiée avant
publication et un XML existant demande confirmation. La compatibilité avec
l'importeur Incyclist n'a pas été vérifiée.

## Montage multi-plages

Le bouton « Nouvelle plage » ajoute une association à partir des bornes vidéo et
GPX courantes. La liste permet de sélectionner, modifier, supprimer et réordonner
les plages. Les boutons « Annuler » et « Rétablir » couvrent ces opérations.

Le menu « Fichier » permet d'enregistrer un projet `.gpv.json` et de le rouvrir.
Le projet conserve les chemins des sources, les identifiants et les bornes dans
l'ordre de sortie. Si une source a été déplacée ou supprimée, l'application
indique le chemin à retrouver. Une fermeture avec des modifications non
enregistrées demande confirmation.

## Navigation synchronisée

La barre temporelle permet de déplacer la lecture et les boutons « Image précédente »
et « Image suivante » avancent d'une frame selon le taux mesuré, avec une durée
de repli à 30 i/s si le taux est indisponible. Les positions sont limitées aux
bornes de la vidéo.

Après association, cliquer sur un point GPX déplace le lecteur selon la correspondance
linéaire de la plage quand le point est dans ses bornes. Hors de l'association
sélectionnée, l'aperçu global entre les durées complètes vidéo et GPX permet de
continuer la navigation sans prolonger artificiellement la synchronisation éditée.
Le contexte courant est indiqué sous les vues ; le marqueur reste visible et adopte
un style distinct en aperçu global. Les points retenus sont surlignés en orange et le
tracé complet reste visible.

Le marqueur courant peut être glissé le long de la trace pour déplacer la vidéo. La
molette zoome autour du curseur ; le bouton droit ou le bouton milieu déplace la vue.
La case « Afficher OpenStreetMap » active explicitement les requêtes réseau vers le
service public de tuiles ; elle est désactivée par défaut. Seules les tuiles de la
zone affichée sont demandées, pas le fichier GPX, mais le fournisseur peut déduire
la zone consultée. Les tuiles sont mises en cache localement. Les données OSM sont
libres sous conditions, mais le serveur public n'est pas une API gratuite garantie :
il est sans SLA, peut limiter ou refuser les requêtes et impose sa
[politique d'utilisation des tuiles](https://operations.osmfoundation.org/policies/tiles/).
Pour une diffusion à grande échelle, il faudra choisir un fournisseur approprié ou
héberger ses propres tuiles.
Attribution : © OpenStreetMap contributors, données sous licence ODbL 1.0 (ce n'est
pas une licence « sans droits » : attribution et obligations de partage à l'identique
peuvent s'appliquer). Le tracé reste visible si le réseau ou le service de tuiles est
indisponible. Les tuiles sont dessinées avec leurs coordonnées fractionnaires pour
rester alignées sur la projection du tracé ; pendant un changement de zoom, une tuile
parente en cache sert de fond provisoire jusqu'à l'arrivée de la tuile demandée.

Sous Linux, le décodage vidéo matériel de Qt FFmpeg est désactivé par défaut afin
de contourner les erreurs de synchronisation des surfaces signalées par certains
pilotes (notamment VAAPI). Le réglage Qt privé
`QT_FFMPEG_DECODING_HW_DEVICE_TYPES` peut être défini avant le lancement pour
choisir explicitement des périphériques matériels. Pour obtenir les traces de
diagnostic détaillées de FFmpeg et de Qt Multimedia :

```bash
QT_FFMPEG_DEBUG=1 QT_LOGGING_RULES="*.ffmpeg.*=true" gpx-video-editor
```

## Repérage et association des plages

Les lignes de temps vidéo et GPX sont graduées et navigables. Les actions « Définir
le début/la fin vidéo » et « Définir le début/la fin GPX » posent uniquement la borne
du média concerné ; les bornes des deux sources restent indépendantes. Les poignées
D/F sur chaque ligne de temps permettent aussi de déplacer les bornes, tandis que les
champs numériques de précision restent disponibles dans le panneau repliable
« Ajustement précis ».

Les plages enregistrées sont repérées sur les deux lignes de temps. La plage en cours
de préparation ou les bornes ajustées d'une association existante apparaissent en
surimpression distincte. L'interface affiche les deux durées, l'écart GPX − vidéo et
les erreurs de validation sans effacer les valeurs saisies ; une plage invalide ne
peut pas être enregistrée. L'action distingue « Enregistrer l'association » de
« Mettre à jour l'association ». Une nouvelle plage est explicitement annoncée comme
non enregistrée. Les durées peuvent différer : la correspondance est linéaire entre
les bornes et la vidéo conserve sa vitesse normale.

Le bouton « Faire correspondre les durées » est une aide facultative : il garde
les bornes vidéo et le début GPX courant, puis ajuste la fin GPX du brouillon pour
égaler la durée vidéo. Il ne sauvegarde pas l'association. Si la trace ne contient
pas assez de durée GPX après le début choisi, les bornes restent inchangées et
l'interface indique comment corriger la sélection. Des durées égales ne garantissent
pas à elles seules que les événements vidéo et GPX commencent au même instant.

## Licences des dépendances principales

- PySide6 Addons et Essentials : LGPLv3/GPLv3 ou licence commerciale Qt ; vérifier les obligations avant toute redistribution.
- lxml : BSD-3-Clause.
- pytest : MIT.
- Ruff : MIT.
- FFmpeg : licence dépendante des options de construction ; consulter `ffmpeg -L` sur l'installation utilisée.

Les ressources d'exemple ne sont pas redistribuées par le logiciel. Voir les précautions de licence dans [PLAN_IMPLEMENTATION.md](./PLAN_IMPLEMENTATION.md).
