# GPX Tagged Video

Application de bureau locale pour synchroniser une vidéo et une trace GPX. Le projet est au stade d'initialisation ; le suivi des étapes est dans [SUIVI_AVANCEMENT.md](./SUIVI_AVANCEMENT.md).

## Prérequis

- Python 3.12 ou plus récent.
- FFmpeg et ffprobe disponibles dans le `PATH`.
- Une session graphique Qt pour lancer l'application.

Les dépendances Python sont déclarées avec versions fixes dans `pyproject.toml`. PySide6 Essentials fournit les composants Qt utilisés sans installer les modules Qt WebEngine, non requis par le MVP.

## Installation locale

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

## Commandes

```bash
gpx-video-editor        # lancer l'application
python -m gpx_video_editor
python -m pytest        # tests automatisés
ruff check .            # lint
ruff format --check .   # vérifier le formatage
python -m build         # construire les distributions
ffmpeg -version
ffprobe -version
ffmpeg -L               # consulter les licences activées dans ce build
```

Les tests Qt tournent avec le backend `offscreen` et n'ont pas besoin d'un affichage graphique.

## Licences des dépendances principales

- PySide6 Essentials : LGPLv3/GPLv3 ou licence commerciale Qt ; vérifier les obligations avant toute redistribution.
- lxml : BSD-3-Clause.
- pytest : MIT.
- Ruff : MIT.
- FFmpeg : licence dépendante des options de construction ; consulter `ffmpeg -L` sur l'installation utilisée.

Les ressources d'exemple ne sont pas redistribuées par le logiciel. Voir les précautions de licence dans [PLAN_IMPLEMENTATION.md](./PLAN_IMPLEMENTATION.md).
