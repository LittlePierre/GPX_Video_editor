import hashlib
import subprocess

import pytest

from gpx_video_editor.video_export import VideoExportError, export_video_range


def create_video(path):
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


def file_hash(path):
    return hashlib.sha256(path.read_bytes()).digest()


def test_exports_and_verifies_a_video_range_without_changing_source(tmp_path):
    source = create_video(tmp_path / "source.mp4")
    destination = tmp_path / "résultat.mp4"
    original_hash = file_hash(source)

    metadata = export_video_range(source, destination, start_seconds=0.3, end_seconds=1.3)

    assert metadata.path == destination.resolve()
    assert metadata.duration_seconds == pytest.approx(1.0, abs=0.15)
    assert destination.is_file()
    assert file_hash(source) == original_hash


def test_export_rejects_source_destination_and_existing_output(tmp_path):
    source = create_video(tmp_path / "source.mp4")
    with pytest.raises(VideoExportError, match="ne peut pas remplacer"):
        export_video_range(source, source, start_seconds=0, end_seconds=1)

    destination = tmp_path / "existing.mp4"
    destination.write_bytes(b"existing")
    with pytest.raises(FileExistsError, match="existe déjà"):
        export_video_range(source, destination, start_seconds=0, end_seconds=1)
    assert destination.read_bytes() == b"existing"


@pytest.mark.parametrize(
    ("start", "end"),
    [(1, 1), (-1, 1), (float("nan"), 1)],
)
def test_export_rejects_invalid_range(tmp_path, start, end):
    source = create_video(tmp_path / "source.mp4")

    with pytest.raises(VideoExportError):
        export_video_range(source, tmp_path / "output.mp4", start_seconds=start, end_seconds=end)


def test_export_reports_missing_ffmpeg_and_cleans_temporary_output(tmp_path):
    source = create_video(tmp_path / "source.mp4")

    with pytest.raises(VideoExportError, match="FFmpeg introuvable"):
        export_video_range(
            source,
            tmp_path / "output.mp4",
            start_seconds=0,
            end_seconds=1,
            ffmpeg_executable=str(tmp_path / "ffmpeg-absent"),
        )

    assert not list(tmp_path.glob(".output-*.mp4"))
