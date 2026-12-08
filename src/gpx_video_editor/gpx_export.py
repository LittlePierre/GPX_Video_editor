import os
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from itertools import pairwise
from pathlib import Path

from lxml import etree

from gpx_video_editor.gpx_io import GpxDocument, GpxPoint, GpxSegment
from gpx_video_editor.ranges import RangePair

GPX_NAMESPACE = "http://www.topografix.com/GPX/1/1"
_TAG = f"{{{GPX_NAMESPACE}}}"
_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


class GpxExportError(RuntimeError):
    """Raised when selected GPX ranges cannot be safely exported."""


@dataclass(frozen=True, slots=True)
class GpxExportResult:
    path: Path
    point_count: int
    segment_count: int
    duration_seconds: float
    interpolated_boundary_count: int


@dataclass(frozen=True, slots=True)
class _OutputPoint:
    source_time: datetime
    latitude: float
    longitude: float
    latitude_text: str
    longitude_text: str
    elevation: float | None
    elevation_text: str | None
    interpolated: bool = False


def export_gpx_ranges(
    document: GpxDocument,
    ranges: Sequence[RangePair],
    destination_path: str | Path,
    *,
    overwrite: bool = False,
) -> GpxExportResult:
    """Export selected ranges with only coordinates, elevation, and normalized time."""
    source = document.path.expanduser().resolve()
    destination = Path(destination_path).expanduser()
    if not ranges:
        raise GpxExportError("Aucune plage GPX enregistrée à exporter.")
    if destination.suffix.lower() != ".gpx":
        raise GpxExportError("Le fichier de destination doit avoir l'extension .gpx.")
    if not destination.parent.is_dir():
        raise FileNotFoundError(f"Le dossier de destination n'existe pas : {destination.parent}")

    destination = destination.resolve()
    if destination == source:
        raise GpxExportError("La destination ne peut pas remplacer la trace GPX source.")
    if destination.exists() and not overwrite:
        raise FileExistsError(f"Le fichier de destination existe déjà : {destination}")

    output_segments: list[list[tuple[_OutputPoint, datetime]]] = []
    elapsed_video_seconds = 0.0
    previous_output_time: datetime | None = None

    for range_index, pair in enumerate(ranges, start=1):
        if pair.gpx.duration <= 0 or pair.video.duration <= 0:
            raise GpxExportError(f"La plage {range_index} a une durée nulle ou négative.")

        range_segments = _clip_range(document.segments, pair, range_index)
        if not range_segments:
            raise GpxExportError(f"La plage {range_index} ne contient aucun point GPX exploitable.")

        for segment in range_segments:
            timed_segment: list[tuple[_OutputPoint, datetime]] = []
            for point in segment:
                ratio = (point.source_time - pair.gpx.start).total_seconds() / pair.gpx.duration
                output_time = _EPOCH + timedelta(
                    seconds=elapsed_video_seconds + ratio * pair.video.duration
                )
                if previous_output_time is not None:
                    if output_time < previous_output_time:
                        raise GpxExportError(
                            "Les points sélectionnés ne sont pas dans un ordre temporel "
                            "strictement croissant."
                        )
                    if output_time == previous_output_time:
                        output_time += timedelta(microseconds=1)
                timed_segment.append((point, output_time))
                previous_output_time = output_time
            if timed_segment:
                output_segments.append(timed_segment)

        elapsed_video_seconds += pair.video.duration

    if not output_segments:
        raise GpxExportError("Aucun point GPX valide n'a été sélectionné.")
    first_time = output_segments[0][0][1]
    last_time = output_segments[-1][-1][1]
    expected_end = _EPOCH + timedelta(seconds=elapsed_video_seconds)
    if first_time != _EPOCH or abs((last_time - expected_end).total_seconds()) > 0.5:
        raise GpxExportError(
            "Les points GPX ne couvrent pas les bornes des plages sélectionnées. "
            "Aucune position n'a été inventée ; ajustez les bornes à des points "
            "interpolables dans un même segment."
        )

    tree = _build_gpx_tree(output_segments)
    try:
        with tempfile.TemporaryDirectory(
            prefix=f".{destination.stem}-",
            dir=destination.parent,
        ) as temporary_directory:
            temporary_output = Path(temporary_directory) / "export.gpx"
            tree.write(
                str(temporary_output),
                encoding="UTF-8",
                xml_declaration=True,
                pretty_print=True,
            )
            point_count, segment_count = _verify_output(temporary_output)
            if destination.exists() and not overwrite:
                raise FileExistsError(f"Le fichier de destination existe déjà : {destination}")
            os.replace(temporary_output, destination)
    except GpxExportError:
        raise
    except OSError as error:
        raise GpxExportError(f"Impossible d'écrire le fichier de destination : {error}") from error

    return GpxExportResult(
        destination,
        point_count,
        segment_count,
        (last_time - first_time).total_seconds(),
        sum(point.interpolated for segment in output_segments for point, _ in segment),
    )


def _clip_range(
    source_segments: Sequence[GpxSegment],
    pair: RangePair,
    range_index: int,
) -> list[list[_OutputPoint]]:
    clipped_segments: list[list[_OutputPoint]] = []
    for segment_index, segment in enumerate(source_segments, start=1):
        points = segment.points
        timed_points = [point for point in points if point.time is not None]
        selected = [point for point in timed_points if pair.gpx.start <= point.time <= pair.gpx.end]
        if any(
            second.time <= first.time
            for first, second in pairwise(selected)
            if first.time is not None and second.time is not None
        ):
            raise GpxExportError(
                f"La plage {range_index}, segment {segment_index} contient des "
                "horodatages dupliqués ou décroissants."
            )
        if not selected:
            start_sample = _sample_at(points, pair.gpx.start, range_index, segment_index)
            end_sample = _sample_at(points, pair.gpx.end, range_index, segment_index)
            if start_sample is None or end_sample is None:
                continue
        else:
            start_sample = _sample_at(points, pair.gpx.start, range_index, segment_index)
            end_sample = _sample_at(points, pair.gpx.end, range_index, segment_index)

        samples: list[_OutputPoint] = []
        if start_sample is not None:
            samples.append(start_sample)
        for point in selected:
            if point.time in (pair.gpx.start, pair.gpx.end):
                continue
            samples.append(_from_gpx_point(point, range_index, segment_index))
        if end_sample is not None:
            samples.append(end_sample)

        if not samples:
            continue
        for first, second in pairwise(samples):
            if second.source_time <= first.source_time:
                raise GpxExportError(
                    f"La plage {range_index}, segment {segment_index} contient des "
                    "horodatages dupliqués ou décroissants."
                )
        clipped_segments.append(samples)
    return clipped_segments


def _sample_at(
    points: Sequence[GpxPoint],
    target: datetime,
    range_index: int,
    segment_index: int,
) -> _OutputPoint | None:
    for point in points:
        if point.time == target:
            return _from_gpx_point(point, range_index, segment_index)

    for first, second in pairwise(points):
        if first.time is None or second.time is None or not first.time < target < second.time:
            continue
        first_sample = _from_gpx_point(first, range_index, segment_index)
        second_sample = _from_gpx_point(second, range_index, segment_index)
        fraction = (target - first.time).total_seconds() / (
            second.time - first.time
        ).total_seconds()
        latitude = (
            first_sample.latitude + (second_sample.latitude - first_sample.latitude) * fraction
        )
        longitude = (
            first_sample.longitude + (second_sample.longitude - first_sample.longitude) * fraction
        )
        elevation = None
        elevation_text = None
        if first_sample.elevation is not None and second_sample.elevation is not None:
            elevation = (
                first_sample.elevation
                + (second_sample.elevation - first_sample.elevation) * fraction
            )
            elevation_text = _number_text(elevation)
        return _OutputPoint(
            target,
            latitude,
            longitude,
            _number_text(latitude),
            _number_text(longitude),
            elevation,
            elevation_text,
            True,
        )
    return None


def _from_gpx_point(
    point: GpxPoint,
    range_index: int,
    segment_index: int,
) -> _OutputPoint:
    if point.time is None or point.latitude is None or point.longitude is None:
        raise GpxExportError(
            f"La plage {range_index}, segment {segment_index} contient un point "
            "sans heure ou sans coordonnées valides."
        )
    return _OutputPoint(
        point.time,
        point.latitude,
        point.longitude,
        point.latitude_text,
        point.longitude_text,
        point.elevation,
        point.elevation_text if point.elevation is not None else None,
        False,
    )


def _build_gpx_tree(
    segments: Sequence[Sequence[tuple[_OutputPoint, datetime]]],
) -> etree._ElementTree:
    root = etree.Element(
        f"{_TAG}gpx",
        nsmap={None: GPX_NAMESPACE},
        version="1.1",
        creator="GPX Tagged Video",
    )
    track = etree.SubElement(root, f"{_TAG}trk")
    for segment in segments:
        output_segment = etree.SubElement(track, f"{_TAG}trkseg")
        for point, timestamp in segment:
            output_point = etree.SubElement(
                output_segment,
                f"{_TAG}trkpt",
                lat=point.latitude_text,
                lon=point.longitude_text,
            )
            if point.elevation_text is not None:
                etree.SubElement(output_point, f"{_TAG}ele").text = point.elevation_text
            etree.SubElement(output_point, f"{_TAG}time").text = _time_text(timestamp)
    return etree.ElementTree(root)


def _verify_output(path: Path) -> tuple[int, int]:
    try:
        root = etree.parse(str(path)).getroot()
    except (OSError, etree.XMLSyntaxError) as error:
        raise GpxExportError(f"Le GPX temporaire est illisible : {error}") from error
    if (
        root.tag != f"{_TAG}gpx"
        or set(root.attrib) != {"version", "creator"}
        or root.attrib["version"] != "1.1"
    ):
        raise GpxExportError("Le GPX temporaire ne respecte pas le format de sortie attendu.")
    tracks = list(root)
    if len(tracks) != 1 or tracks[0].tag != f"{_TAG}trk":
        raise GpxExportError("Le GPX temporaire contient une structure de piste inattendue.")

    segment_count = 0
    point_count = 0
    previous_time: datetime | None = None
    for segment in tracks[0]:
        if segment.tag != f"{_TAG}trkseg":
            raise GpxExportError("Le GPX temporaire contient des données non autorisées.")
        segment_count += 1
        for point in segment:
            if point.tag != f"{_TAG}trkpt" or set(point.attrib) != {"lat", "lon"}:
                raise GpxExportError("Le GPX temporaire contient des données non autorisées.")
            children = list(point)
            if any(child.tag not in {f"{_TAG}ele", f"{_TAG}time"} for child in children):
                raise GpxExportError("Le GPX temporaire contient des données non autorisées.")
            time_elements = [child for child in children if child.tag == f"{_TAG}time"]
            if len(time_elements) != 1 or time_elements[0].text is None:
                raise GpxExportError("Un point GPX exporté n'a pas d'horodatage.")
            timestamp = datetime.fromisoformat(time_elements[0].text)
            if previous_time is not None and timestamp <= previous_time:
                raise GpxExportError(
                    "Les horodatages GPX exportés ne sont pas strictement croissants."
                )
            previous_time = timestamp
            point_count += 1
    if point_count == 0:
        raise GpxExportError("Le GPX temporaire ne contient aucun point.")
    return point_count, segment_count


def _time_text(value: datetime) -> str:
    text = value.isoformat(timespec="microseconds")
    date, offset = text[:-6], text[-6:]
    if "." in date:
        date = date.rstrip("0").rstrip(".")
    return f"{date}Z" if offset == "+00:00" else f"{date}{offset}"


def _number_text(value: float) -> str:
    return format(value, ".10g")
