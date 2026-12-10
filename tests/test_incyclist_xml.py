import io
import json
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from uuid import UUID

import pytest
from lxml import etree

from gpx_video_editor.incyclist_xml import (
    IncyclistXmlError,
    _lookup_country,
    export_incyclist_xml,
)


def create_video(path: Path) -> Path:
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc=size=64x48:rate=10",
            "-t",
            "2",
            "-c:v",
            "mpeg4",
            "-threads",
            "1",
            str(path),
        ],
        check=True,
        capture_output=True,
    )
    return path


def create_gpx(path: Path) -> Path:
    points = "".join(
        f'<trkpt lat="45.{index:06d}" lon="6.{index:06d}">'
        f"<time>{(datetime(2025, 1, 1, tzinfo=UTC) + timedelta(seconds=index)).isoformat()}</time>"
        "</trkpt>"
        for index in range(2)
    )
    path.write_text(f"<gpx><trk><trkseg>{points}</trkseg></trk></gpx>", encoding="utf-8")
    return path


def test_exports_valid_xml_with_measured_frames_and_relative_unicode_paths(tmp_path, monkeypatch):
    lookup_coordinates = []
    monkeypatch.setattr(
        "gpx_video_editor.incyclist_xml._lookup_country",
        lambda latitude, longitude: lookup_coordinates.append((latitude, longitude)) or "FR",
    )
    media_dir = tmp_path / "sortie vélo"
    media_dir.mkdir()
    video = create_video(media_dir / "vidéo & forêt.mp4")
    gpx = create_gpx(media_dir / "trace été.gpx")
    destination = tmp_path / "contrôle.xml"

    result = export_incyclist_xml(video, gpx, destination)

    root = etree.parse(str(destination)).getroot()
    assert root.tag == "gpx-import"
    assert root.findtext("video-file-path") == "sortie vélo/vidéo & forêt.mp4"
    assert root.findtext("gpx-file-path") == "sortie vélo/trace été.gpx"
    assert root.findtext("name") == "vidéo & forêt"
    assert root.findtext("country") == "FR"
    assert root.findtext("title") == "vidéo & forêt"
    assert root.findtext("framerate") == "10"
    assert root.findtext("start-frame") == "1"
    assert root.findtext("end-frame") == "20"
    assert root.findtext("id") == result.identifier
    assert result.identifier == str(UUID(result.identifier))
    assert lookup_coordinates == [(45.0, 6.0)]
    assert result.frame_rate == pytest.approx(10)
    assert result.frame_count == 20
    assert result.path == destination.resolve()


def test_generates_a_unique_identifier_and_preserves_template_information(tmp_path, monkeypatch):
    def fake_country_lookup(latitude, longitude):
        assert latitude == 45
        assert longitude == 6
        return "FR"

    monkeypatch.setattr(
        "gpx_video_editor.incyclist_xml._lookup_country",
        fake_country_lookup,
    )
    video = create_video(tmp_path / "sortie.mp4")
    gpx = create_gpx(tmp_path / "trace.gpx")
    template = tmp_path / "modele.xml"
    template.write_text(
        "<gpx-import><name>old</name><id>old</id><video-file-path>old</video-file-path>"
        "<gpx-file-path>old</gpx-file-path><framerate>1</framerate><start-frame>0</start-frame>"
        '<end-frame>0</end-frame><informations><information distance="3" '
        'en="A &amp; B">Texte &amp; suite</information></informations></gpx-import>',
        encoding="utf-8",
    )

    first = export_incyclist_xml(
        video, gpx, tmp_path / "first.xml", template_path=template, title="Ma balade"
    )
    second = export_incyclist_xml(video, gpx, tmp_path / "second.xml")
    root = etree.parse(str(first.path)).getroot()

    assert first.identifier != second.identifier
    information = root.find("./informations/information")
    assert root.findtext("country") == "FR"
    assert root.findtext("title") == "Ma balade"
    assert information is not None
    assert information.get("en") == "A & B"
    assert information.text == "Texte & suite"


def test_lookup_country_uses_nominatim_country_detail(monkeypatch):
    requests = []

    def fake_urlopen(request, timeout):
        requests.append((request, timeout))
        return io.BytesIO(json.dumps({"address": {"country_code": "fr"}}).encode())

    monkeypatch.setattr("gpx_video_editor.incyclist_xml.urlopen", fake_urlopen)

    assert _lookup_country(45.5, 6.25) == "FR"
    request, timeout = requests[0]
    query = parse_qs(urlparse(request.full_url).query)
    assert query == {
        "lat": ["45.5"],
        "lon": ["6.25"],
        "format": ["jsonv2"],
        "addressdetails": ["1"],
        "zoom": ["3"],
    }
    assert "GPX Tagged Video/" in request.get_header("User-agent")
    assert timeout == 10


def test_refuses_to_replace_media_or_existing_xml_without_confirmation(tmp_path):
    video = create_video(tmp_path / "sortie.mp4")
    gpx = create_gpx(tmp_path / "trace.gpx")
    existing = tmp_path / "controle.xml"
    existing.write_text("existing output", encoding="utf-8")
    media_alias = tmp_path / "video.xml"
    media_alias.symlink_to(video)

    with pytest.raises(IncyclistXmlError, match="ne peut pas remplacer"):
        export_incyclist_xml(video, gpx, media_alias, overwrite=True)
    with pytest.raises(FileExistsError, match="existe déjà"):
        export_incyclist_xml(video, gpx, existing)
    assert existing.read_text(encoding="utf-8") == "existing output"
