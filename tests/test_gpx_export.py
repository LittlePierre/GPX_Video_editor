from datetime import UTC, datetime, timedelta
from itertools import pairwise
from pathlib import Path

import pytest
from lxml import etree

from gpx_video_editor.gpx_export import GpxExportError, export_gpx_ranges
from gpx_video_editor.gpx_io import parse_gpx
from gpx_video_editor.ranges import GpxRange, RangePair, VideoRange


def create_source_gpx(path: Path) -> Path:
    start = datetime(2025, 1, 1, tzinfo=UTC)
    points = []
    for index in range(4):
        timestamp = (start + timedelta(seconds=index * 10)).isoformat().replace("+00:00", "Z")
        points.append(
            f'<trkpt lat="45.{index:06d}" lon="6.{index:06d}">'
            f"<ele>{100 + index * 10}</ele><time>{timestamp}</time>"
            "<extensions><gpxtpx:TrackPointExtension "
            'xmlns:gpxtpx="urn:personal"><gpxtpx:hr>150</gpxtpx:hr>'
            "<gpxtpx:cad>80</gpxtpx:cad><gpxtpx:power>200</gpxtpx:power>"
            "<gpxtpx:speed>9.2</gpxtpx:speed></gpxtpx:TrackPointExtension></extensions>"
            "</trkpt>"
        )
    path.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<gpx version="1.1" creator="Private Device" '
        'xmlns="http://www.topografix.com/GPX/1/1">'
        "<metadata><name>Private activity name</name></metadata>"
        '<wpt lat="1" lon="2"><name>Private waypoint</name></wpt>'
        "<trk><name>Private track name</name><trkseg>"
        f"{''.join(points)}"
        "</trkseg></trk></gpx>",
        encoding="utf-8",
    )
    return path


def make_range(
    range_id: str,
    video_start: float,
    video_end: float,
    gpx_start: datetime,
    gpx_end: datetime,
) -> RangePair:
    return RangePair(
        range_id,
        VideoRange(video_start, video_end),
        GpxRange(gpx_start, gpx_end),
    )


def test_exports_only_location_elevation_and_recalculated_time(tmp_path):
    source_path = create_source_gpx(tmp_path / "source.gpx")
    document = parse_gpx(source_path)
    start = document.points[0].time
    assert start is not None
    first = make_range(
        "first",
        0,
        5,
        start + timedelta(seconds=5),
        start + timedelta(seconds=15),
    )
    second = make_range(
        "second",
        5,
        10,
        start + timedelta(seconds=20),
        start + timedelta(seconds=30),
    )
    destination = tmp_path / "trace_exportee.gpx"

    result = export_gpx_ranges(document, (first, second), destination)

    root = etree.parse(str(destination)).getroot()
    namespace = {"gpx": "http://www.topografix.com/GPX/1/1"}
    segments = root.findall("./gpx:trk/gpx:trkseg", namespace)
    points = root.findall(".//gpx:trkpt", namespace)
    times = [
        datetime.fromisoformat(point.findtext("gpx:time", namespaces=namespace)) for point in points
    ]

    assert result.point_count == 5
    assert result.segment_count == 2
    assert result.duration_seconds == pytest.approx(10, abs=0.00001)
    assert result.interpolated_boundary_count == 2
    assert len(segments) == 2
    assert times[0] == datetime(1970, 1, 1, tzinfo=UTC)
    assert all(first < second for first, second in pairwise(times))
    assert times[-1] == datetime(1970, 1, 1, tzinfo=UTC) + timedelta(seconds=10)
    assert float(points[0].get("lat")) == pytest.approx(45.0000005)
    assert float(points[0].findtext("gpx:ele", namespaces=namespace)) == pytest.approx(105)
    assert {etree.QName(element).localname for element in root.iter()} <= {
        "gpx",
        "trk",
        "trkseg",
        "trkpt",
        "ele",
        "time",
    }
    assert root.find("gpx:metadata", namespace) is None
    assert root.find(".//gpx:name", namespace) is None
    assert root.find(".//gpx:extensions", namespace) is None
    assert all("heart" not in element.tag.lower() for element in root.iter())
    assert all("cad" not in element.tag.lower() for element in root.iter())
    assert all("power" not in element.tag.lower() for element in root.iter())
    assert all("speed" not in element.tag.lower() for element in root.iter())
    assert source_path.read_text(encoding="utf-8").find("Private activity name") >= 0


def test_export_rejects_source_destination_and_preserves_existing_output(tmp_path):
    source_path = create_source_gpx(tmp_path / "source.gpx")
    document = parse_gpx(source_path)
    start = document.points[0].time
    assert start is not None
    selected = make_range(
        "range",
        0,
        10,
        start,
        start + timedelta(seconds=10),
    )

    with pytest.raises(GpxExportError, match="ne peut pas remplacer"):
        export_gpx_ranges(document, (selected,), source_path, overwrite=True)

    destination = tmp_path / "existing.gpx"
    destination.write_text("existing output", encoding="utf-8")
    with pytest.raises(FileExistsError, match="existe déjà"):
        export_gpx_ranges(document, (selected,), destination)
    assert destination.read_text(encoding="utf-8") == "existing output"


def test_export_rejects_boundaries_without_an_interpolable_position(tmp_path):
    source_path = create_source_gpx(tmp_path / "source.gpx")
    document = parse_gpx(source_path)
    start = document.points[0].time
    assert start is not None
    selected = make_range(
        "range",
        0,
        2,
        start - timedelta(seconds=4),
        start - timedelta(seconds=2),
    )

    with pytest.raises(GpxExportError, match="ne contient aucun point GPX exploitable"):
        export_gpx_ranges(document, (selected,), tmp_path / "invalid.gpx")
