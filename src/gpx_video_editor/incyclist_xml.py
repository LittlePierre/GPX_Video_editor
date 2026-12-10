import json
import os
import subprocess
import tempfile
from dataclasses import dataclass
from fractions import Fraction
from http.client import HTTPException
from pathlib import Path
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from uuid import uuid4

from lxml import etree

from gpx_video_editor import __version__
from gpx_video_editor.gpx_io import GpxParseError, parse_gpx
from gpx_video_editor.media_probe import VideoProbeError, probe_video

NOMINATIM_REVERSE_URL = "https://nominatim.openstreetmap.org/reverse"
NOMINATIM_REVERSE_URL_ENV = "GPX_TAGGED_VIDEO_NOMINATIM_REVERSE_URL"


class IncyclistXmlError(RuntimeError):
    """Raised when an Incyclist control XML cannot be safely generated."""


@dataclass(frozen=True, slots=True)
class IncyclistXmlResult:
    path: Path
    video_path: Path
    gpx_path: Path
    frame_rate: float
    frame_count: int
    identifier: str


def export_incyclist_xml(
    video_path: str | Path,
    gpx_path: str | Path,
    destination_path: str | Path,
    *,
    overwrite: bool = False,
    template_path: str | Path | None = None,
    title: str | None = None,
) -> IncyclistXmlResult:
    """Write an Incyclist control XML referencing existing, readable media."""
    video = Path(video_path).expanduser().resolve()
    gpx = Path(gpx_path).expanduser().resolve()
    destination = Path(destination_path).expanduser()

    if not video.is_file():
        raise FileNotFoundError(f"Fichier vidéo introuvable : {video}")
    if video.suffix.lower() != ".mp4":
        raise IncyclistXmlError("Le fichier vidéo référencé doit être un MP4.")
    if not gpx.is_file():
        raise FileNotFoundError(f"Fichier GPX introuvable : {gpx}")
    if gpx.suffix.lower() != ".gpx":
        raise IncyclistXmlError("Le fichier de trace référencé doit être un GPX.")
    if destination.suffix.lower() != ".xml":
        raise IncyclistXmlError("Le fichier de destination doit avoir l'extension .xml.")
    if not destination.parent.is_dir():
        raise FileNotFoundError(f"Le dossier de destination n'existe pas : {destination.parent}")

    destination = destination.resolve()
    if destination in (video, gpx):
        raise IncyclistXmlError("Le XML ne peut pas remplacer le fichier vidéo ou GPX référencé.")
    if destination.exists() and not overwrite:
        raise FileExistsError(f"Le fichier de destination existe déjà : {destination}")

    try:
        metadata = probe_video(video)
    except (OSError, VideoProbeError) as error:
        raise IncyclistXmlError(
            f"La vidéo référencée ne peut pas être vérifiée : {error}"
        ) from error
    frame_rate_fraction = metadata.average_frame_rate or metadata.nominal_frame_rate
    if frame_rate_fraction is None:
        raise IncyclistXmlError("La fréquence d'images de la vidéo est indisponible.")
    if metadata.frame_count is None:
        frame_count = _count_video_frames(video)
    else:
        frame_count = metadata.frame_count
    if frame_count <= 0:
        raise IncyclistXmlError("Le nombre d'images de la vidéo n'est pas valide.")

    try:
        gpx_document = parse_gpx(gpx)
    except (OSError, GpxParseError) as error:
        raise IncyclistXmlError(
            f"La trace GPX référencée ne peut pas être lue : {error}"
        ) from error

    first_point = next(
        (
            point
            for point in gpx_document.points
            if point.latitude is not None and point.longitude is not None
        ),
        None,
    )
    if first_point is None:
        raise IncyclistXmlError(
            "La trace GPX ne contient aucun point avec des coordonnées valides."
        )
    xml_title = video.stem if title is None else title.strip()
    if not xml_title:
        raise IncyclistXmlError("Le titre de la sortie ne peut pas être vide.")
    country = _lookup_country(first_point.latitude, first_point.longitude)

    identifier = str(uuid4())
    tree = _build_tree(
        video=video,
        gpx=gpx,
        destination=destination,
        frame_rate=frame_rate_fraction,
        frame_count=frame_count,
        identifier=identifier,
        country=country,
        title=xml_title,
        template_path=Path(template_path).expanduser() if template_path is not None else None,
    )
    try:
        with tempfile.TemporaryDirectory(
            prefix=f".{destination.stem}-", dir=destination.parent
        ) as tmp:
            temporary_output = Path(tmp) / "control.xml"
            tree.write(
                str(temporary_output),
                encoding="UTF-8",
                xml_declaration=True,
                standalone=True,
                pretty_print=True,
            )
            _verify_output(
                temporary_output,
                video_path=video,
                gpx_path=gpx,
                destination=destination,
                frame_rate=frame_rate_fraction,
                frame_count=frame_count,
                identifier=identifier,
                country=country,
                title=xml_title,
            )
            if destination.exists() and not overwrite:
                raise FileExistsError(f"Le fichier de destination existe déjà : {destination}")
            os.replace(temporary_output, destination)
    except IncyclistXmlError:
        raise
    except (OSError, etree.XMLSyntaxError) as error:
        raise IncyclistXmlError(f"Impossible d'écrire le fichier XML : {error}") from error

    return IncyclistXmlResult(
        destination,
        video,
        gpx,
        float(frame_rate_fraction),
        frame_count,
        identifier,
    )


def _build_tree(
    *,
    video: Path,
    gpx: Path,
    destination: Path,
    frame_rate: Fraction,
    frame_count: int,
    identifier: str,
    country: str,
    title: str,
    template_path: Path | None,
) -> etree._ElementTree:
    if template_path is None:
        root = etree.Element("gpx-import")
        for tag in (
            "name",
            "id",
            "country",
            "title",
            "video-file-path",
            "gpx-file-path",
            "framerate",
            "start-frame",
            "end-frame",
            "informations",
        ):
            etree.SubElement(root, tag)
        tree = etree.ElementTree(root)
    else:
        try:
            tree = etree.parse(
                str(template_path),
                etree.XMLParser(resolve_entities=False, no_network=True),
            )
        except (OSError, etree.XMLSyntaxError) as error:
            raise IncyclistXmlError(f"Le modèle XML est illisible : {error}") from error
        root = tree.getroot()
        if etree.QName(root).localname != "gpx-import":
            raise IncyclistXmlError("Le modèle XML n'a pas la racine <gpx-import>.")

    fields = {
        "name": video.stem,
        "id": identifier,
        "country": country,
        "title": title,
        "video-file-path": os.path.relpath(video, destination.parent).replace(os.sep, "/"),
        "gpx-file-path": os.path.relpath(gpx, destination.parent).replace(os.sep, "/"),
        "framerate": _format_rate(frame_rate),
        "start-frame": "1",
        "end-frame": str(frame_count),
    }
    for tag, text in fields.items():
        elements = root.findall(tag)
        if not elements:
            elements = [etree.SubElement(root, tag)]
        for element in elements:
            element.text = text
    if not root.findall("informations"):
        etree.SubElement(root, "informations")
    return tree


def _verify_output(
    path: Path,
    *,
    video_path: Path,
    gpx_path: Path,
    destination: Path,
    frame_rate: Fraction,
    frame_count: int,
    identifier: str,
    country: str,
    title: str,
) -> None:
    try:
        root = etree.parse(
            str(path),
            etree.XMLParser(resolve_entities=False, no_network=True),
        ).getroot()
    except (OSError, etree.XMLSyntaxError) as error:
        raise IncyclistXmlError(f"Le XML temporaire est illisible : {error}") from error
    if etree.QName(root).localname != "gpx-import":
        raise IncyclistXmlError("Le XML temporaire ne respecte pas le format Incyclist attendu.")
    expected = {
        "name": video_path.stem,
        "id": identifier,
        "country": country,
        "title": title,
        "video-file-path": os.path.relpath(video_path, destination.parent).replace(os.sep, "/"),
        "gpx-file-path": os.path.relpath(gpx_path, destination.parent).replace(os.sep, "/"),
        "framerate": _format_rate(frame_rate),
        "start-frame": "1",
        "end-frame": str(frame_count),
    }
    for tag, expected_text in expected.items():
        values = root.findall(tag)
        if len(values) != 1 or values[0].text != expected_text:
            raise IncyclistXmlError(f"La valeur XML <{tag}> n'a pas été vérifiée.")


def _lookup_country(latitude: float, longitude: float) -> str:
    query = urlencode(
        {
            "lat": latitude,
            "lon": longitude,
            "format": "jsonv2",
            "addressdetails": 1,
            "zoom": 3,
        }
    )
    endpoint = os.environ.get(NOMINATIM_REVERSE_URL_ENV, NOMINATIM_REVERSE_URL)
    separator = "&" if "?" in endpoint else "?"
    request = Request(
        f"{endpoint}{separator}{query}",
        headers={
            "User-Agent": (
                f"GPX Tagged Video/{__version__} (https://github.com/LittlePierre/GPX_Video_editor)"
            )
        },
    )
    try:
        with urlopen(request, timeout=10) as response:
            payload = json.load(response)
    except URLError as error:
        raise IncyclistXmlError(f"Impossible de contacter Nominatim : {error}") from error
    except (
        HTTPException,
        OSError,
        TimeoutError,
        UnicodeDecodeError,
        json.JSONDecodeError,
    ) as error:
        raise IncyclistXmlError(
            f"Impossible de déterminer le pays avec Nominatim : {error}"
        ) from error

    if not isinstance(payload, dict):
        raise IncyclistXmlError("La réponse de Nominatim ne contient pas de pays valide.")
    address = payload.get("address")
    if not isinstance(address, dict):
        raise IncyclistXmlError("Nominatim n'a pas trouvé de pays pour le premier point GPX.")
    country_code = address.get("country_code")
    if (
        not isinstance(country_code, str)
        or len(country_code) != 2
        or not country_code.isascii()
        or not country_code.isalpha()
    ):
        raise IncyclistXmlError("Nominatim n'a pas renvoyé de code pays ISO valide.")
    return country_code.upper()


def _format_rate(frame_rate: Fraction) -> str:
    return format(float(frame_rate), ".12g")


def _count_video_frames(video: Path) -> int:
    command = [
        "ffprobe",
        "-v",
        "error",
        "-count_frames",
        "-select_streams",
        "v:0",
        "-show_entries",
        "stream=nb_read_frames",
        "-of",
        "default=nokey=1:noprint_wrappers=1",
        str(video),
    ]
    try:
        result = subprocess.run(
            command,
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
        )
    except FileNotFoundError as error:
        raise IncyclistXmlError(
            "ffprobe introuvable ; installez FFmpeg et vérifiez le PATH."
        ) from error
    except subprocess.TimeoutExpired as error:
        raise IncyclistXmlError(
            "ffprobe n'a pas terminé le comptage des images en 120 secondes."
        ) from error
    except OSError as error:
        raise IncyclistXmlError(
            f"Impossible de compter les images de la vidéo : {error}"
        ) from error
    if result.returncode != 0:
        detail = result.stderr.strip() or "erreur non précisée"
        raise IncyclistXmlError(f"ffprobe n'a pas pu compter les images : {detail}")
    try:
        count = int(result.stdout.strip())
    except ValueError as error:
        raise IncyclistXmlError("ffprobe n'a pas fourni un nombre d'images valide.") from error
    if count <= 0:
        raise IncyclistXmlError("ffprobe n'a trouvé aucune image vidéo.")
    return count
