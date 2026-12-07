from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from gpx_video_editor.project_io import ProjectError, load_project, save_project
from gpx_video_editor.ranges import GpxRange, RangePair, VideoRange


def test_save_and_load_project_preserves_paths_ranges_and_order(tmp_path: Path):
    video = tmp_path / "video accentuée.mp4"
    gpx = tmp_path / "trace accentuée.gpx"
    video.touch()
    gpx.touch()
    start = datetime(2025, 1, 1, tzinfo=UTC)
    ranges = (
        RangePair(
            "premiere",
            VideoRange(0.0, 2.0),
            GpxRange(start, start + timedelta(seconds=2)),
        ),
        RangePair(
            "deuxieme",
            VideoRange(4.0, 6.0),
            GpxRange(start + timedelta(seconds=4), start + timedelta(seconds=7)),
        ),
    )
    project_path = tmp_path / "montage gpv.json"

    saved = save_project(
        project_path,
        video_path=video,
        gpx_path=gpx,
        ranges=ranges,
        include_incyclist_xml=True,
    )
    loaded = load_project(saved)

    assert loaded.video_path == video.resolve()
    assert loaded.gpx_path == gpx.resolve()
    assert loaded.ranges == ranges
    assert loaded.include_incyclist_xml is True


def test_load_rejects_invalid_project_json(tmp_path: Path):
    project = tmp_path / "invalid.gpv.json"
    project.write_text("{", encoding="utf-8")

    with pytest.raises(ProjectError, match="JSON est invalide"):
        load_project(project)


def test_load_rejects_unknown_format(tmp_path: Path):
    project = tmp_path / "unknown.gpv.json"
    project.write_text('{"format_version": 99}', encoding="utf-8")

    with pytest.raises(ProjectError, match="inconnu"):
        load_project(project)
