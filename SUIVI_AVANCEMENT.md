# Suivi d'avancement

Dernière mise à jour : 2026-12-08

## État général

- **Avancement :** Étapes 0 à 9 terminées et vérifiées par tests automatisés.
- **Prochaine étape :** Étape 10 - Consolidation qualité.
- **Étape 5 :** Navigation synchronisée terminée.
- **Étape 6 :** Montage complet terminé.
- **Étape 6 bis :** Ergonomie d'association des plages, lignes de temps et aperçu global terminés.
- **Étape 9 :** XML Incyclist terminée.
- **Étape 10 :** non commencée.
- **Dépôt Git :** étape 6 commitée et poussée par l'utilisateur.

## Décisions de l'étape 0

- Nom de distribution : `gpx-tagged-video`.
- Module Python et commande : `gpx_video_editor` et `gpx-video-editor`.
- Version minimale Python : 3.12, correspondant à l'interpréteur disponible.
- Interface et lecteur : PySide6 Essentials/Qt Multimedia (Addons) ; XML/GPX : lxml.
- Outils de développement : pytest, Ruff et `python -m build`.
- Dépendances natives externes : FFmpeg et ffprobe ; versions vérifiées localement ci-dessous.
- Versions fixées dans `pyproject.toml` : PySide6-Addons et Essentials 6.12.1, lxml 6.2.1, pytest 8.4.2, Ruff 0.17.6, build 1.6.1 et setuptools 80.10.2.
- Licences relevées : lxml BSD-3-Clause ; pytest, Ruff, build et setuptools MIT ; PySide6 Addons/Essentials et Shiboken sous LGPLv3/GPLv3 ou licence commerciale Qt. Examiner les obligations applicables avant redistribution.
- Les fichiers `example/`, `track/` et `vangestelonlineDOC/` sont des ressources existantes et ne sont pas modifiés.

## Livrables réalisés

- [x] `pyproject.toml` avec dépendances, extra de développement, point d'entrée, pytest, Ruff et configuration du build.
- [x] Structure `src/`, `tests/` et `tests/fixtures/`.
- [x] Fenêtre Qt minimale et lanceur `gpx-video-editor`.
- [x] Test d'import et test de création de fenêtre Qt en mode headless.
- [x] `.gitignore` pour l'environnement virtuel et les artefacts Python.
- [x] Initialisation de Git sans création de commit.
- [x] Création de l'environnement virtuel et installation des dépendances Python.
- [x] Validation des tests, du lint/formatage, du build, du lanceur headless et des outils FFmpeg.
- [x] Étape 1 : parsing vidéo avec ffprobe, mesure de durée basée sur les PTS et métadonnées partielles explicites.
- [x] Étape 2 : parsing GPX robuste namespace-aware.
- [x] Étape 3 : modèle des plages, validation, correspondance linéaire et annulation/rétablissement.
- [x] Tests sur l'échantillon MP4, chemin accentué, fichier absent/invalide, média sans vidéo, durée indéterminée et ffprobe absent.
- [x] Identifiants uniques pour les plages associées, avec test de non-régression.
- [x] Étape 4 : lecture vidéo, visualisation GPX locale, association des plages, synchronisation d'aperçu, récapitulatif et export MP4 vérifié.
- [x] Étape 5 : navigation temporelle, navigation image par image, recherche vidéo/GPX et surlignage des plages sur la carte.
- [x] Correctifs d'interface : marqueur visible avant association, déplacement du marqueur, zoom/panoramique et fond OpenStreetMap activable avec attribution.
- [x] Étape 6 : montage multi-plages, réordonnancement, annulation/rétablissement, sauvegarde et ouverture du projet.
- [x] Étape 6 bis : repères et poignées indépendants sur les lignes de temps vidéo/GPX, résumé et validation en direct, édition explicite d'une association, et mapping global visible hors plage.
- [x] Étape 7 : export MP4 multi-plages dans l'ordre choisi, réencodage H.264/AAC précis par défaut ou copie sans réencodage en option, progression, annulation et vérification avant publication.

## Commandes d'installation et d'utilisation

```bash
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -e ".[dev]"
.venv/bin/gpx-video-editor
.venv/bin/python -m pytest
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/python -m build
```

Toutes les commandes ci-dessus utilisent explicitement `.venv` depuis la racine du
dépôt, sans activation préalable. Le test de fenêtre sélectionne automatiquement
le backend Qt `offscreen`, ce qui permet son exécution sans écran graphique. Pour
ouvrir l'application, une session de bureau avec support Qt est nécessaire.

## Vérifications d'environnement

Constat initial au 2026-12-06 :

- Python : 3.12.3.
- FFmpeg : 6.1.1.
- ffprobe : 6.1.1.
- `.venv` : PySide6-Addons/Essentials 6.12.1, lxml 6.2.1, pytest 8.4.2, Ruff 0.17.6, build 1.6.1.
- Qt Multimedia nécessite PySide6-Addons ; Qt WebEngine reste exclu.

Résultats :

- `python -m pytest -q` : 2 tests réussis.
- `ruff check .` : réussi.
- `ruff format --check .` : réussi.
- `python -m build` : distributions source et wheel construites.
- `QT_QPA_PLATFORM=offscreen gpx-video-editor` : le processus reste actif jusqu'à l'arrêt du test, comme attendu pour une boucle d'interface.
- `ffmpeg -version` et `ffprobe -version` : exécutables disponibles, version 6.1.1.
- `ffmpeg -L` : configuration locale avec `--enable-gpl`; elle émet un avertissement de différence de configuration entre bibliothèques FFmpeg. Les commandes de version et ffprobe restent disponibles ; vérifier le build FFmpeg choisi avant toute redistribution.

## Étape 1 - Parsing vidéo

- Service : `src/gpx_video_editor/media_probe.py`, API `probe_video(path)`.
- Durée : calculée en flux depuis le PTS minimal et la fin du paquet vidéo (PTS + durée), sans décodage vidéo ni mise en mémoire du média.
- Métadonnées : résolution, taux moyen et nominal, codec et nombre d'images ; propriétés absentes représentées comme indisponibles avec avertissements explicites.
- Résultat sur `FR_Le_petit_Menglonnais.mp4` : durée 1783 s, 1280 × 720, 30/1 i/s, AV1, 53490 images.
- Résultat : `python -m pytest -q tests/test_media_probe.py` — 7 tests réussis.

## Suite

Étape suivante : consolidation qualité (Étape 10).

## Étape 2 - Parsing GPX

- Service : `src/gpx_video_editor/gpx_io.py`, API `parse_gpx(path)`.
- Structures : document, métadonnées, pistes, segments, points, horodatages UTC et extensions.
- Lecture namespace-aware des pistes, segments, points, altitudes, temps et extensions.
- Extensions connues reconnues : vitesse, fréquence cardiaque, cadence et puissance.
- Les extensions XML inconnues sont conservées sous forme sérialisée sur chaque point.
- Avertissements explicites pour piste/segment vide, point sans temps, temps invalide,
  temps dupliqué/décroissant, coordonnées hors limites ou altitude invalide.
- Résultats vérifiés sur les deux GPX d'exemple : 1783 et 4133 points.
- Résultat : `python -m pytest -q tests/test_gpx_io.py` — 8 tests réussis.

## Étape 3 - Modèle des plages

- Service : `src/gpx_video_editor/ranges.py`, API `RangeEditor` et `RangeMapping`.
- Structures : plage vidéo, plage GPX et plage associée avec identifiant.
- Validation des bornes, limites disponibles, inversions et chevauchements vidéo/GPX.
- Correspondance linéaire aller-retour et calcul explicite des écarts de durée.
- Historique borné pour création, modification, suppression et réordonnancement.
- Nouveaux exemples vérifiés : deux MP4 1920 × 1080 à 60000/1001 i/s, durée 104.8047 s,
  et le GPX `Gravel_le_midi.gpx` avec 95 points.

## Étape 4 - Premier parcours vertical

- Interface : `editor_window.py` charge une vidéo MP4 et un GPX, affiche la vidéo avec
  Qt Multimedia et dessine la trace localement sans fond réseau.
- Sélection : bornes vidéo en secondes depuis le début du fichier ; bornes GPX en
  secondes depuis le premier point. Une trace sans au moins deux temps strictement
  croissants reste visible, mais ne peut pas être associée.
- Synchronisation initiale : la position vidéo met à jour le marqueur GPX via
  `RangeMapping` ; cliquer un point de la trace déplace le lecteur si l'instant est
  dans la plage associée.
- Récapitulatif : chemins, bornes, durées et écart GPX − vidéo.
- Export initial : la plage vidéo est réencodée en H.264/AAC vers un MP4 temporaire,
  inspectée par ffprobe, décodée entièrement par FFmpeg puis publiée seulement après
  vérification. La tolérance de durée annoncée est ±0,50 s. Les fichiers sources ne
  sont jamais la destination.
- Limite de cette étape : l'export GPX n'est pas encore implémenté (étape 8).
- Dépendance Qt Multimedia : PySide6-Addons 6.12.1 ; Qt WebEngine reste absent.
- Tests : `python -m pytest -q` — 34 réussis ; `ruff check .` et
  `ruff format --check .` réussis.
- Essai avec `FR_Le_petit_Menglonnais.mp4` et son GPX : 1783 s, 1783 points ;
  plage vidéo/GPX de 4 s exportée en MP4 H.264 de 4 s et vérifiée.

## Étape 5 - Navigation synchronisée

- Lecture/pause, barre temporelle et navigation précédente/suivante image par image.
- Recherche vidéo bornée aux limites mesurées ou à la durée du lecteur.
- Position logique immédiate pour conserver une navigation déterministe avec Qt.
- Sélection d'un point GPX vers la position vidéo par correspondance linéaire.
- Marqueur GPX courant pour les positions de la plage associée.
- Points conservés mis en évidence en orange sur la trace locale ; les points hors
  plage restent visibles sur le tracé de base.
- Bornes aux extrêmes, positions exactes et intermédiaires vérifiées par les tests.
- Résultat ciblé : `python -m pytest tests/test_app.py tests/test_ranges.py` —
  11 tests réussis.

### Correctifs de navigation et de carte

- Le marqueur est affiché dès que la vidéo mesurable et la trace horodatée sont
  chargées ; avant toute association il suit le mapping des durées complètes.
- Après association, le mapping de la plage sélectionnée prend le relais. Cliquer
  dans la trace ou déplacer le marqueur jaune le long du tracé met à jour la vidéo.
- Le zoom se fait avec la molette autour du curseur ; le déplacement de la vue se
  fait avec le bouton droit ou milieu.
- Le fond OpenStreetMap est facultatif, désactivé par défaut et activé seulement par
  une case explicite. Les tuiles sont servies par `tile.openstreetmap.org` et mises
  en cache ; l'attribution OSM et la licence ODbL sont visibles. Le texte de la case
  indique que la zone consultée est transmise au fournisseur. La trace reste
  utilisable hors connexion. Le serveur public est best-effort, soumis à sa politique
  d'utilisation et n'offre aucune garantie de disponibilité ; un autre fournisseur
  ou un hébergement propre sera nécessaire pour une diffusion à grande échelle.
- Correctif après signalement : les tuiles sont dessinées avec des rectangles
  fractionnaires (sans arrondir séparément leur position et leur taille) ; une tuile
  parente disponible en cache est affichée pendant le chargement des tuiles du zoom
  courant. Un test couvre la continuité des bords et le découpage de la tuile parente.
- Vérification après correctifs : `python -m pytest -q` — 39 tests réussis ;
  `ruff check .`, `ruff format --check .` et `python -m build` réussis.

## Étape 6 - Montage complet

- Plusieurs plages peuvent être ajoutées, sélectionnées, modifiées, supprimées,
  déplacées dans l'ordre de sortie et restaurées avec l'annulation/rétablissement.
- Le menu « Fichier » permet d'enregistrer et de rouvrir un projet JSON versionné.
- Le format conserve les chemins résolus des sources, les identifiants, les bornes
  vidéo/GPX et l'ordre des plages.
- Les chemins relatifs sont résolus depuis le dossier du projet ; une source
  déplacée ou absente produit une erreur actionnable.
- Une sortie avec modifications non enregistrées demande confirmation avant
  fermeture en mode graphique.
- Vérification : `python -m pytest -q` — 45 tests réussis ;
  `ruff check .`, `ruff format --check .` et `python -m build` réussis.

## Étape 6 bis - Ergonomie de l'association des plages

- Lignes de temps vidéo et GPX graduées, navigables et avec affichage de la position
  courante ; les bornes enregistrées et les bornes en cours d'ajustement sont
  distinguées visuellement.
- Boutons indépendants pour poser les débuts et fins vidéo/GPX ; les poignées D/F
  déplacent une seule borne à la fois. Les champs numériques sont conservés dans le
  panneau repliable « Ajustement précis ».
- Résumé immédiat des durées et de l'écart signé, explication du mapping linéaire et
  de la vitesse vidéo normale, validation des bornes sans effacer un brouillon invalide.
- Bouton facultatif « Faire correspondre les durées » : conserve le début GPX et les
  bornes vidéo, recalcule uniquement la fin GPX du brouillon et refuse explicitement
  un résultat hors limites sans écrêter la valeur.
- Actions distinguées entre « Enregistrer l'association » et « Mettre à jour
  l'association » ; les modifications non validées ne sont pas exportables.
- Hors de la plage sélectionnée, le marqueur reste visible en style d'aperçu global
  et le contexte non synchronisé est annoncé sous les vues.
- Essais ciblés : navigation dans/hors plage, pose indépendante des bornes,
  conservation d'un brouillon invalide et interaction des poignées de ligne de temps.
- Vérification finale : `python -m pytest -q` — 51 tests réussis ;
  `ruff check .`, `ruff format --check .`, `python -m build` et `git diff --check`
  réussis. Aucun commit ni push n'a été effectué.

## Étape 7 - Export vidéo multi-plages

- L'export prend toutes les plages enregistrées dans l'ordre de la liste et assemble
  les segments dans un dossier temporaire placé avec la destination.
- Mode par défaut : réencodage H.264/AAC à l'image près, avec validation de durée
  à ±0,50 s.
- Option de copie sans réencodage : conserve les flux vidéo/audio et leurs codecs.
  Chaque segment est mesuré ; l'export est
  refusé si la coupe aux images-clés dépasse l'écart de ±0,50 s, avec une indication
  invitant à choisir le réencodage plutôt que d'inclure un long passage non sélectionné.
- L'interface affiche la progression et permet l'annulation ; le bouton d'export est
  bloqué pendant le traitement. Une sortie n'est publiée qu'après ffprobe et décodage
  complet. Les sources et une destination existante restent intactes en cas d'échec
  ou d'annulation.
- Tests ciblés : deux plages réordonnées et vérifiées par contenu d'image, maintien
  du codec source en mode copie, précision du mode réencodé par défaut, intégrité des sources,
  export dans un worker Qt, annulation pendant FFmpeg, refus de plages chevauchantes
  et refus des coupes trop imprécises.
- Vérification ciblée : `.venv/bin/pytest -q tests/test_video_export.py
  tests/test_app.py` — 31 tests réussis ; Ruff et `git diff --check` réussis.
- Le réencodage est le mode d'export par défaut après vérification sur l'échantillon
  GoPro : la copie a été refusée à 5,055 s pour une sélection de 4 s, tandis que le
  réencodage a produit un H.264 vérifié de 4,004 s.
- Les journaux applicatifs/Qt et la sortie native FFmpeg sont enregistrés séparément ;
  le chemin de journal est affiché au démarrage et les messages INFO et supérieurs
  sont maintenant visibles dans la console.
- Vérification complète finale : `python -m pytest -q` — 57 tests réussis ;
  `ruff check .`, `ruff format --check .`, `git diff --check` et
  `python -m build` réussis.
- Aucun commit ni push n'a été effectué.

## Étape 8 - Export GPX privé

- Le bouton « Exporter le GPX » exporte les plages enregistrées dans l'ordre choisi.
- Le fichier de sortie ne contient que les coordonnées, l'altitude lorsqu'elle est
  disponible et les nouveaux horodatages normalisés à partir de
  `1970-01-01T00:00:00Z`.
- Les extensions, métadonnées, noms, commentaires, liens et champs personnels
  (fréquence cardiaque, puissance, cadence, vitesse, etc.) ne sont jamais copiés.
- Les frontières sont interpolées linéairement uniquement dans un segment source ; aucune
  position n'est inventée pour combler une lacune entre segments. Les plages et
  segments source restent distincts et les horodatages de sortie sont vérifiés
  comme strictement croissants.
- La sortie temporaire est analysée et contrôlée avant publication atomique. La
  source GPX et une destination existante restent intactes en cas d'erreur.
- « Nouvelle plage » ancre maintenant le début vidéo et GPX à la fin de la dernière
  plage, puis reprend sa durée dans les limites restantes.
- Les journaux d'application/Qt affichent les niveaux INFO et supérieurs dans la
  console ; le chemin du fichier est affiché au démarrage.
- Tests ciblés : export de deux plages avec interpolation de frontières, absence
  de données personnelles/extensions, temps strictement croissants, limites de
  publication et comportement de « Nouvelle plage ».
- Vérification complète : `python -m pytest -q` — 65 tests réussis ;
  `ruff check .`, `ruff format --check .`, `git diff --check` et
  `python -m build` réussis.
- Essai sur les deux GPX fournis : 1783 et 4133 points exportés ; l'analyse XML
  confirme l'absence de métadonnées et d'extensions et ne retrouve que les champs
  de position, altitude et nouveau temps.

## Étape 9 - XML Incyclist

- Nouveau service `incyclist_xml.py` : génère et vérifie le XML de contrôle à
  partir des chemins de la vidéo MP4 et du GPX exportés.
- Les chemins sont relatifs au dossier du XML ; le framerate mesuré et le nombre
  d'images rapporté par ffprobe alimentent `framerate`, `start-frame` (1) et
  `end-frame`. En l'absence du nombre d'images dans les métadonnées, ffprobe
  compte les images décodées.
- Un identifiant UUID est créé pour chaque XML. Le service peut reprendre un
  modèle XML fourni en préservant les éléments `informations`; l'interface utilise
  un modèle neutre pour éviter de recopier les informations propres aux médias
  tiers de l'exemple.
- L'interface « Créer XML Incyclist » demande la vidéo et la trace exportées,
  confirme avant remplacement et signale que la compatibilité avec Incyclist
  n'a pas été vérifiée.
- Tests ciblés : XML valide, chemins accentués et caractères réservés, framerate
  et frames vérifiés sur une vidéo synthétique, identifiant unique, conservation
  des informations optionnelles du modèle et refus d'écrasement.
- Vérification : `.venv/bin/python -m pytest -q` — 68 tests réussis ;
  `.venv/bin/ruff check .`, `.venv/bin/ruff format --check .`,
  `git diff --check` et `.venv/bin/python -m build` réussis.
