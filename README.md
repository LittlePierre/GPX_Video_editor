# GPX Tagged Video

Application de bureau locale pour synchroniser une vidéo et une trace GPX.
Les parsers de métadonnées vidéo (Étape 1) et de trace GPX (Étape 2), ainsi que le
modèle des plages avec validation, correspondance temporelle et historique (Étape 3),
sont implémentés ; le suivi des étapes est dans
[SUIVI_AVANCEMENT.md](./SUIVI_AVANCEMENT.md).

## Prérequis

- Python 3.12 ou plus récent.
- FFmpeg et ffprobe disponibles dans le `PATH`.
- Une session graphique Qt pour lancer l'application.

Les dépendances Python sont déclarées avec versions fixes dans `pyproject.toml`.
PySide6 Addons fournit Qt Multimedia pour la lecture vidéo ; Qt WebEngine n'est pas
installé.

## Installation locale

```bash
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -e ".[dev]"
```

## Lancer l'application et les tests

Depuis la racine du dépôt, utilisez les exécutables de `.venv` directement :

```bash
.venv/bin/gpx-video-editor
.venv/bin/python -m gpx_video_editor  # autre façon de lancer l'application
.venv/bin/python -m pytest           # tests automatisés
.venv/bin/python -m pytest tests/test_app.py  # tests de l'interface
.venv/bin/ruff check .               # lint
.venv/bin/ruff format --check .      # vérifier le formatage
.venv/bin/python -m build            # construire les distributions
ffmpeg -version
ffprobe -version
ffmpeg -L               # consulter les licences activées dans ce build
```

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

« Exporter la vidéo MP4 » réencode la plage en H.264/AAC, vérifie les métadonnées,
la durée (tolérance de ±0,50 s) et le décodage complet avant de publier le fichier.
Les sources ne sont pas modifiées et un fichier de destination existant demande
confirmation. Cette première étape exporte uniquement la vidéo ; l'export GPX sera
implémenté à l'étape 8.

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
linéaire de la plage. Si le point dépasse les bornes GPX associées, l'application
refuse la navigation et affiche l'action à entreprendre. Pendant la lecture, la carte
affiche le marqueur courant ; les points retenus sont surlignés en orange et le tracé
complet reste visible pour distinguer clairement les passages conservés des passages
hors plage.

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

## Licences des dépendances principales

- PySide6 Addons et Essentials : LGPLv3/GPLv3 ou licence commerciale Qt ; vérifier les obligations avant toute redistribution.
- lxml : BSD-3-Clause.
- pytest : MIT.
- Ruff : MIT.
- FFmpeg : licence dépendante des options de construction ; consulter `ffmpeg -L` sur l'installation utilisée.

Les ressources d'exemple ne sont pas redistribuées par le logiciel. Voir les précautions de licence dans [PLAN_IMPLEMENTATION.md](./PLAN_IMPLEMENTATION.md).
