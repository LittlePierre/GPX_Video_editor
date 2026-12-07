import math
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from lxml import etree


class GpxParseError(RuntimeError):
    """Raised when a GPX file cannot be opened or parsed."""


@dataclass(frozen=True, slots=True)
class GpxPoint:
    latitude: float | None
    longitude: float | None
    latitude_text: str
    longitude_text: str
    elevation: float | None
    elevation_text: str | None
    time: datetime | None
    time_text: str | None
    speed: float | None
    heart_rate: int | None
    cadence: int | None
    power: int | None
    extension_xml: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class GpxSegment:
    points: tuple[GpxPoint, ...]


@dataclass(frozen=True, slots=True)
class GpxTrack:
    name: str | None
    type: str | None
    segments: tuple[GpxSegment, ...]


@dataclass(frozen=True, slots=True)
class GpxMetadata:
    name: str | None
    time: datetime | None
    time_text: str | None
    xml: str


@dataclass(frozen=True, slots=True)
class GpxDocument:
    path: Path
    metadata: GpxMetadata | None
    tracks: tuple[GpxTrack, ...]
    warnings: tuple[str, ...]

    @property
    def segments(self) -> tuple[GpxSegment, ...]:
        return tuple(segment for track in self.tracks for segment in track.segments)

    @property
    def points(self) -> tuple[GpxPoint, ...]:
        return tuple(point for segment in self.segments for point in segment.points)


def parse_gpx(gpx_path: str | Path) -> GpxDocument:
    """Parse a GPX file while preserving namespace-qualified and unknown extensions."""
    source = Path(gpx_path).expanduser()
    if not source.is_file():
        raise FileNotFoundError(f"Fichier GPX introuvable : {source}")
    source = source.resolve()

    try:
        tree = etree.parse(str(source), parser=etree.XMLParser(resolve_entities=False))
    except (etree.XMLSyntaxError, OSError) as error:
        raise GpxParseError(
            f"Impossible de lire « {source} ». Vérifiez que le fichier est un XML GPX valide."
        ) from error

    root = tree.getroot()
    if _local_name(root) != "gpx":
        raise GpxParseError(f"Le fichier « {source} » n'est pas un document GPX.")

    warnings: list[str] = []
    metadata = _parse_metadata(root)
    tracks: list[GpxTrack] = []

    track_elements = _direct_children(root, "trk")
    if not track_elements:
        warnings.append("Aucune piste GPX trouvée : le fichier ne contient pas de <trk>.")

    for track_index, track_element in enumerate(track_elements, start=1):
        name = _direct_text(track_element, "name")
        track_type = _direct_text(track_element, "type")
        segments: list[GpxSegment] = []
        segment_elements = _direct_children(track_element, "trkseg")

        if not segment_elements:
            warnings.append(f"La piste {track_index} ne contient aucun segment <trkseg>.")

        for segment_index, segment_element in enumerate(segment_elements, start=1):
            points: list[GpxPoint] = []
            point_elements = _direct_children(segment_element, "trkpt")
            if not point_elements:
                warnings.append(
                    f"Le segment {segment_index} de la piste {track_index} ne contient aucun point."
                )

            previous_time: datetime | None = None
            for point_index, point_element in enumerate(point_elements, start=1):
                point, point_warnings = _parse_point(point_element)
                warnings.extend(
                    f"Piste {track_index}, segment {segment_index}, point {point_index}: {warning}"
                    for warning in point_warnings
                )
                points.append(point)

                if point.time is not None:
                    if previous_time is not None and point.time < previous_time:
                        warnings.append(
                            f"Piste {track_index}, segment {segment_index}, point {point_index}: "
                            "horodatage décroissant."
                        )
                    elif previous_time is not None and point.time == previous_time:
                        warnings.append(
                            f"Piste {track_index}, segment {segment_index}, point {point_index}: "
                            "horodatage dupliqué."
                        )
                    previous_time = point.time

            segments.append(GpxSegment(tuple(points)))
        tracks.append(GpxTrack(name, track_type, tuple(segments)))

    if not any(segment.points for segment in _segments(tracks)):
        warnings.append("Trace GPX vide : aucun point n'a été trouvé.")

    return GpxDocument(source, metadata, tuple(tracks), tuple(warnings))


# A concise probe-style alias is convenient for callers that mirror media_probe.
probe_gpx = parse_gpx
read_gpx = parse_gpx


def _parse_metadata(root: etree._Element) -> GpxMetadata | None:
    metadata_elements = _direct_children(root, "metadata")
    if not metadata_elements:
        return None
    metadata_element = metadata_elements[0]
    name = _direct_text(metadata_element, "name")
    time_text = _direct_text(metadata_element, "time")
    time = _parse_time(time_text) if time_text is not None else None
    xml = etree.tostring(metadata_element, encoding="unicode", with_tail=False)
    return GpxMetadata(name, time, time_text, xml)


def _parse_point(point_element: etree._Element) -> tuple[GpxPoint, tuple[str, ...]]:
    warnings: list[str] = []
    latitude_text = point_element.get("lat", "")
    longitude_text = point_element.get("lon", "")
    latitude = _parse_coordinate(latitude_text, "latitude")
    longitude = _parse_coordinate(longitude_text, "longitude")

    if latitude is None:
        warnings.append("latitude manquante ou invalide.")
    elif not -90 <= latitude <= 90:
        warnings.append(f"latitude hors limites ({latitude_text}).")
        latitude = None
    if longitude is None:
        warnings.append("longitude manquante ou invalide.")
    elif not -180 <= longitude <= 180:
        warnings.append(f"longitude hors limites ({longitude_text}).")
        longitude = None

    elevation_text = _direct_text(point_element, "ele")
    elevation = _parse_optional_float(elevation_text)
    if elevation_text is not None and elevation is None:
        warnings.append("altitude numérique invalide.")

    time_text = _direct_text(point_element, "time")
    time = _parse_time(time_text) if time_text is not None else None
    if time_text is None:
        warnings.append("point sans horodatage.")
    elif time is None:
        warnings.append("horodatage invalide.")

    extension_xml: list[str] = []
    speed: float | None = None
    heart_rate: int | None = None
    cadence: int | None = None
    power: int | None = None

    for element in point_element.iter():
        if element is point_element:
            continue
        local_name = _local_name(element)
        if local_name in {"extensions", "ele", "time"}:
            continue
        extension_xml.append(etree.tostring(element, encoding="unicode", with_tail=False))

        if local_name == "gps":
            speed = _parse_optional_float(element.get("speed"))
            if speed is None:
                warnings.append("vitesse d'extension invalide.")
        elif local_name == "hr":
            heart_rate = _parse_optional_int(_element_text(element))
        elif local_name == "cad":
            cadence = _parse_optional_int(_element_text(element))
        elif local_name == "power":
            power = _parse_optional_int(_element_text(element))

    # Keep unknown child XML once at the extension root, rather than duplicating descendants.
    extension_elements = _direct_descendants(point_element, "extensions")
    if extension_elements:
        extension_xml = [
            etree.tostring(element, encoding="unicode", with_tail=False)
            for element in extension_elements[0]
        ]

    return (
        GpxPoint(
            latitude=latitude,
            longitude=longitude,
            latitude_text=latitude_text,
            longitude_text=longitude_text,
            elevation=elevation,
            elevation_text=elevation_text,
            time=time,
            time_text=time_text,
            speed=speed,
            heart_rate=heart_rate,
            cadence=cadence,
            power=power,
            extension_xml=tuple(extension_xml),
        ),
        tuple(warnings),
    )


def _parse_coordinate(value: str, name: str) -> float | None:
    del name
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def _parse_optional_float(value: str | None) -> float | None:
    if value is None:
        return None
    try:
        parsed = float(value.strip())
    except (AttributeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def _parse_optional_int(value: str | None) -> int | None:
    if value is None:
        return None
    try:
        return int(value.strip())
    except (AttributeError, ValueError):
        return None


def _parse_time(value: str | None) -> datetime | None:
    if value is None:
        return None
    text = value.strip()
    if text.endswith(("Z", "z")):
        text = f"{text[:-1]}+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _local_name(element: etree._Element) -> str:
    return etree.QName(element).localname


def _direct_children(element: etree._Element, local_name: str) -> list[etree._Element]:
    return [
        child
        for child in element
        if isinstance(child.tag, str) and _local_name(child) == local_name
    ]


def _direct_descendants(element: etree._Element, local_name: str) -> list[etree._Element]:
    return [
        descendant
        for descendant in element.iterdescendants()
        if isinstance(descendant.tag, str) and _local_name(descendant) == local_name
    ]


def _direct_text(element: etree._Element, local_name: str) -> str | None:
    for child in element:
        if isinstance(child.tag, str) and _local_name(child) == local_name:
            text = child.text
            return text.strip() if text is not None and text.strip() else None
    return None


def _element_text(element: etree._Element) -> str | None:
    text = element.text
    return text.strip() if text is not None and text.strip() else None


def _segments(tracks: Iterable[GpxTrack]) -> Iterable[GpxSegment]:
    for track in tracks:
        yield from track.segments
