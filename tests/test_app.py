import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from gpx_video_editor import __version__
from gpx_video_editor.app import create_main_window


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
    start = datetime(2025, 1, 1, tzinfo=UTC)
    points = "\n".join(
        f'<trkpt lat="45.{index:06d}" lon="6.{index:06d}">'
        f"<time>{(start + timedelta(milliseconds=index * 500)).isoformat()}</time>"
        "</trkpt>"
        for index in range(5)
    )
    path.write_text(
        f"<gpx><trk><trkseg>{points}</trkseg></trk></gpx>",
        encoding="utf-8",
    )
    return path


def test_package_imports():
    assert __version__ == "0.1.0"


def test_minimal_window_can_be_created(qapp):
    assert qapp is not None
    window = create_main_window()
    assert window.windowTitle() == "GPX Tagged Video"
    window.close()


def test_loads_media_associates_range_and_maps_both_directions(qapp, tmp_path):
    assert qapp is not None
    video_path = create_video(tmp_path / "sortie vidéo.mp4")
    gpx_path = create_gpx(tmp_path / "trace.gpx")
    window = create_main_window()

    video = window.load_video(video_path)
    gpx = window.load_gpx(gpx_path)
    window.video_start.setValue(0.2)
    window.video_end.setValue(1.2)
    window.gpx_start.setValue(0.2)
    window.gpx_end.setValue(1.2)
    pair = window.associate_range()

    assert video.path == video_path.resolve()
    assert gpx.path == gpx_path.resolve()
    assert window.track_view._document == gpx
    assert window.associate_button.isEnabled()
    assert window.range_pair == pair
    assert window.mapping_for_current_range().video_duration == pytest.approx(1.0)
    assert window.gpx_time_for_video(0.7) == pair.gpx.start + timedelta(seconds=0.5)
    assert window.video_time_for_gpx(pair.gpx.start + timedelta(seconds=0.5)) == pytest.approx(0.7)
    assert "Écart GPX − vidéo" in window.summary_text()
    window.close()
