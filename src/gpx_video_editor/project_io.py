import json
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from gpx_video_editor.ranges import GpxRange, RangePair, VideoRange


class ProjectError(ValueError):
    """Raised when a project file cannot be read or written."""


class ProjectSourceMissing(ProjectError):
    """Raised when a project source path no longer exists."""


@dataclass(frozen=True, slots=True)
class ProjectData:
    video_path: Path
    gpx_path: Path
    ranges: tuple[RangePair, ...]
    include_incyclist_xml: bool = False


def save_project(
    path: str | Path,
    *,
    video_path: str | Path,
    gpx_path: str | Path,
    ranges: Iterable[RangePair],
    include_incyclist_xml: bool = False,
) -> Path:
    destination = Path(path).expanduser()
    destination.parent.mkdir(parents=True, exist_ok=True)
    data = {
        "format_version": 1,
        "video": {"path": str(Path(video_path).expanduser().resolve())},
        "gpx": {"path": str(Path(gpx_path).expanduser().resolve())},
        "ranges": [
            {
                "id": pair.id,
                "video": {"start": pair.video.start, "end": pair.video.end},
                "gpx": {
                    "start": pair.gpx.start.isoformat(),
                    "end": pair.gpx.end.isoformat(),
                },
                "order": index,
            }
            for index, pair in enumerate(ranges)
        ],
        "export": {"include_incyclist_xml": include_incyclist_xml},
    }
    temporary = destination.with_name(destination.name + ".tmp")
    temporary.write_text(
        json.dumps(data, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    temporary.replace(destination)
    return destination


def load_project(path: str | Path) -> ProjectData:
    source = Path(path).expanduser()
    try:
        data = json.loads(source.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise ProjectError(f"Le projet JSON est invalide : {error.msg}.") from error
    except OSError as error:
        raise ProjectError(f"Impossible de lire le projet : {error}.") from error

    if not isinstance(data, dict) or data.get("format_version") != 1:
        raise ProjectError("Format de projet inconnu ou manquant.")

    try:
        video_path = _resolve_project_path(source, data["video"]["path"])
        gpx_path = _resolve_project_path(source, data["gpx"]["path"])
        range_items = data["ranges"]
    except (KeyError, TypeError) as error:
        raise ProjectError("Le projet ne contient pas les chemins ou plages attendus.") from error
    if not isinstance(range_items, list):
        raise ProjectError("La liste des plages du projet est invalide.")

    ranges: list[RangePair] = []
    seen_ids: set[str] = set()
    for index, item in enumerate(range_items):
        try:
            pair_id = item["id"]
            video_start = item["video"]["start"]
            video_end = item["video"]["end"]
            gpx_start = datetime.fromisoformat(item["gpx"]["start"])
            gpx_end = datetime.fromisoformat(item["gpx"]["end"])
        except (KeyError, TypeError, ValueError) as error:
            raise ProjectError(f"La plage du projet numéro {index + 1} est invalide.") from error
        if not isinstance(pair_id, str) or not pair_id or pair_id in seen_ids:
            raise ProjectError("Les identifiants des plages du projet doivent être uniques.")
        seen_ids.add(pair_id)
        ranges.append(
            RangePair(
                pair_id,
                VideoRange(float(video_start), float(video_end)),
                GpxRange(gpx_start, gpx_end),
            )
        )

    export = data.get("export", {})
    include_xml = export.get("include_incyclist_xml", False) if isinstance(export, dict) else False
    return ProjectData(
        video_path=video_path,
        gpx_path=gpx_path,
        ranges=tuple(ranges),
        include_incyclist_xml=bool(include_xml),
    )


def _resolve_project_path(project_path: Path, value: str) -> Path:
    if not isinstance(value, str) or not value:
        raise ProjectError("Un chemin source du projet est invalide.")
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = project_path.parent / path
    return path.resolve()
