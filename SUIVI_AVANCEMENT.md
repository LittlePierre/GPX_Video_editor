# Suivi d'avancement

Dernière mise à jour : 2026-12-07

## État général

- **Étape en cours :** Étape 3 - Modèle des plages.
- **Avancement :** Étapes 0 et 1 terminées et vérifiées.
- **Étape 2 terminée :** parsing GPX robuste.
- **Étape 3 terminée :** modèle des plages, validation, correspondance linéaire et historique.
- **Étapes 4 à 10 :** non commencées.
- **Dépôt Git :** changements de l'étape 3 commités localement, aucun push effectué.

## Décisions de l'étape 0

- Nom de distribution : `gpx-tagged-video`.
- Module Python et commande : `gpx_video_editor` et `gpx-video-editor`.
- Version minimale Python : 3.12, correspondant à l'interpréteur disponible.
- Interface : PySide6 Essentials (API PySide6) ; XML/GPX : lxml.
- Outils de développement : pytest, Ruff et `python -m build`.
- Dépendances natives externes : FFmpeg et ffprobe ; versions vérifiées localement ci-dessous.
- Versions fixées dans `pyproject.toml` : PySide6-Essentials 6.12.1, lxml 6.2.1, pytest 8.4.2, Ruff 0.17.6, build 1.6.1 et setuptools 80.10.2.
- Licences relevées : lxml BSD-3-Clause ; pytest, Ruff, build et setuptools MIT ; PySide6 Essentials et Shiboken sous LGPLv3/GPLv3 ou licence commerciale Qt. Examiner les obligations applicables avant redistribution.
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

## Commandes d'installation et d'utilisation

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
gpx-video-editor
python -m pytest
ruff check .
python -m build
```

Le test de fenêtre utilise automatiquement le backend Qt `offscreen`, ce qui permet son exécution sans écran graphique. Pour ouvrir l'application, une session de bureau avec support Qt est nécessaire.

## Vérifications d'environnement

Constat initial au 2026-12-06 :

- Python : 3.12.3.
- FFmpeg : 6.1.1.
- ffprobe : 6.1.1.
- `.venv` : PySide6-Essentials 6.12.1, lxml 6.2.1, pytest 8.4.2, Ruff 0.17.6, build 1.6.1.
- Le paquet PySide6 complet ajoute les modules Addons/WebEngine non requis à ce stade ; Essentials est utilisé pour limiter les dépendances.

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

Étape suivante : premier parcours vertical (Étape 4).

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
