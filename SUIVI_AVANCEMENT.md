# Suivi d'avancement

Dernière mise à jour : 2026-12-06

## État général

- **Étape en cours :** Étape 0 - Initialisation du dépôt.
- **Avancement :** Étape 0 terminée et vérifiée.
- **Étapes 1 à 10 :** non commencées.
- **Dépôt Git :** initialisation locale effectuée, aucun commit créé.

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

## Suite

1. Installer les dépendances dans `.venv` et relever les versions résolues.
2. Étape suivante : implémenter l'analyse des métadonnées vidéo avec ffprobe (Étape 1).
