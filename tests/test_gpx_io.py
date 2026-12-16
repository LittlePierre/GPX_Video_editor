from datetime import UTC, datetime
from pathlib import Path

import pytest

from gpx_video_editor.gpx_io import GpxParseError, parse_gpx

ROOT = Path(__file__).parents[1]
EXAMPLE_GPX = ROOT / "example/FR_Le_petit_Menglonnais/FR_Le_petit_Menglonnais.gpx"
AFTERNOON_GPX = ROOT / "track/Afternoon_Ride.gpx"
NEW_GPX = ROOT / "example/new_example/Gravel_le_midi.gpx"


def write_gpx(tmp_path: Path, body: str, name: str = "sample.gpx") -> Path:
    path = tmp_path / name
    path.write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<gpx version="1.1" xmlns="http://www.topografix.com/GPX/1/1">'
        f"{body}"
        "</gpx>",
        encoding="utf-8",
    )
    return path


@pytest.mark.skipif(not EXAMPLE_GPX.is_file(), reason="Optional example GPX is not included in CI")
def test_parse_first_example_extensions_and_count():
    document = parse_gpx(EXAMPLE_GPX)

    assert document.warnings == ()
    assert len(document.tracks) == 1
    assert len(document.segments) == 1
    assert len(document.points) == 1783
    assert document.metadata is not None
    assert document.metadata.name == "FR_Le_petit_Menglonnais.gpx"

    first = document.points[0]
    assert first.latitude == pytest.approx(44.660217)
    assert first.longitude == pytest.approx(5.420908)
    assert first.elevation == pytest.approx(498.13)
    assert first.time == datetime(1999, 12, 31, 23, 0, tzinfo=UTC)
    assert first.speed == 16.8
    assert first.heart_rate == 118
    assert first.cadence == 70
    assert first.extension_xml


@pytest.mark.skipif(not AFTERNOON_GPX.is_file(), reason="Optional example GPX is not included in CI")
def test_parse_second_example_power():
    document = parse_gpx(AFTERNOON_GPX)

    assert document.warnings == ()
    assert len(document.points) == 4133
    first = document.points[0]
    assert first.power == 0
    assert first.heart_rate == 88
    assert first.cadence == 0


@pytest.mark.skipif(not NEW_GPX.is_file(), reason="Optional example GPX is not included in CI")
def test_parse_new_example_gravel_gpx():
    document = parse_gpx(NEW_GPX)

    assert document.warnings == ()
    assert len(document.tracks) == 1
    assert len(document.segments) == 1
    assert len(document.points) == 95


def test_missing_file():
    with pytest.raises(FileNotFoundError, match="Fichier GPX introuvable"):
        parse_gpx("/tmp/trace absente.gpx")


def test_invalid_xml_and_not_gpx(tmp_path):
    invalid = tmp_path / "invalid.gpx"
    invalid.write_text("<gpx>", encoding="utf-8")
    with pytest.raises(GpxParseError, match="XML GPX valide"):
        parse_gpx(invalid)

    not_gpx = tmp_path / "not-gpx.gpx"
    not_gpx.write_text("<root/>", encoding="utf-8")
    with pytest.raises(GpxParseError, match="n'est pas un document GPX"):
        parse_gpx(not_gpx)


def test_gpx_without_segment_is_reported(tmp_path):
    path = write_gpx(tmp_path, "<trk><name>Empty</name></trk>")
    document = parse_gpx(path)

    assert any("aucun segment" in warning for warning in document.warnings)
    assert any("Trace GPX vide" in warning for warning in document.warnings)


def test_missing_duplicate_and_decreasing_times(tmp_path):
    path = write_gpx(
        tmp_path,
        "<trk><trkseg>"
        '<trkpt lat="1" lon="2"><ele>10</ele></trkpt>'
        '<trkpt lat="1" lon="2"><time>2025-01-01T00:00:00Z</time></trkpt>'
        '<trkpt lat="1" lon="2"><time>2025-01-01T00:00:00Z</time></trkpt>'
        '<trkpt lat="1" lon="2"><time>2024-12-31T23:59:59Z</time></trkpt>'
        "</trkseg></trk>",
    )
    document = parse_gpx(path)

    assert any("sans horodatage" in warning for warning in document.warnings)
    assert any("dupliqué" in warning for warning in document.warnings)
    assert any("décroissant" in warning for warning in document.warnings)


def test_prefix_namespaces_and_unknown_extension_are_preserved(tmp_path):
    path = tmp_path / "préfixé été.gpx"
    path.write_text(
        '<?xml version="1.0"?>'
        '<gpx xmlns="http://www.topografix.com/GPX/1/1" '
        'xmlns:custom="urn:custom"><trk><trkseg>'
        '<trkpt lat="48.2" lon="2.3"><time>2025-01-01T01:00:00+01:00</time>'
        '<extensions><custom:value code="été">42</custom:value></extensions>'
        "</trkpt></trkseg></trk></gpx>",
        encoding="utf-8",
    )
    document = parse_gpx(path)

    point = document.points[0]
    assert point.time == datetime(2025, 1, 1, 0, 0, tzinfo=UTC)
    assert len(point.extension_xml) == 1
    assert "custom:value" in point.extension_xml[0]
    assert "42" in point.extension_xml[0]


def test_invalid_coordinates_are_explicit(tmp_path):
    path = write_gpx(
        tmp_path,
        "<trk><trkseg>"
        '<trkpt lat="91" lon="no"><time>2025-01-01T00:00:00Z</time></trkpt>'
        "</trkseg></trk>",
    )
    document = parse_gpx(path)

    point = document.points[0]
    assert point.latitude is None
    assert point.longitude is None
    assert any("latitude hors limites" in warning for warning in document.warnings)
    assert any("longitude manquante ou invalide" in warning for warning in document.warnings)
