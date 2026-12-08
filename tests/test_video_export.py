import hashlib
import subprocess
import threading
import time

import pytest

from gpx_video_editor.ranges import VideoRange
from gpx_video_editor.video_export import (
    VideoExportCancelled,
    VideoExportError,
    export_video_range,
    export_video_ranges,
)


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


def test_exports_multiple_ranges_in_requested_order_and_preserves_source_codec(tmp_path):
    source = tmp_path / "scènes.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=c=red:size=64x48:rate=2:duration=1",
            "-f",
            "lavfi",
            "-i",
            "color=c=blue:size=64x48:rate=2:duration=1",
            "-filter_complex",
            "[0:v][1:v]concat=n=2:v=1:a=0[v]",
            "-map",
            "[v]",
            "-c:v",
            "mpeg4",
            "-g",
            "1",
            str(source),
        ],
        check=True,
        capture_output=True,
    )
    destination = tmp_path / "plages.mp4"
    source_hash = file_hash(source)
    progress = []

    metadata = export_video_ranges(
        source,
        destination,
        (VideoRange(1, 2), VideoRange(0, 1)),
        progress_callback=lambda value, status: progress.append((value, status)),
    )

    assert metadata.codec_name == "mpeg4"
    assert file_hash(source) == source_hash
    assert progress[-1][0] == 100
    frames = []
    for seek in (0.1, 1.1):
        frame = subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-ss",
                str(seek),
                "-i",
                str(destination),
                "-frames:v",
                "1",
                "-f",
                "rawvideo",
                "-pix_fmt",
                "rgb24",
                "-",
            ],
            check=True,
            capture_output=True,
        ).stdout
        frames.append(tuple(frame[:3]))
    assert frames[0][2] > frames[0][0]
    assert frames[1][0] > frames[1][2]


def test_cancelled_export_keeps_existing_destination_intact(tmp_path):
    source = create_video(tmp_path / "source.mp4")
    destination = tmp_path / "existing.mp4"
    destination.write_bytes(b"existing output")
    cancel_event = threading.Event()
    cancel_event.set()

    with pytest.raises(VideoExportCancelled, match="annulé"):
        export_video_ranges(
            source,
            destination,
            (VideoRange(0, 1),),
            overwrite=True,
            cancel_event=cancel_event,
        )

    assert destination.read_bytes() == b"existing output"
    assert not list(tmp_path.glob(".existing-*.mp4"))


def test_cancelling_running_ffmpeg_stops_process_and_cleans_temporary_files(tmp_path):
    source = create_video(tmp_path / "source.mp4")
    destination = tmp_path / "cancelled.mp4"
    ffmpeg_stub = tmp_path / "ffmpeg-stub"
    ffmpeg_stub.write_text(
        "#!/usr/bin/env python3\nimport time\ntime.sleep(30)\n", encoding="utf-8"
    )
    ffmpeg_stub.chmod(ffmpeg_stub.stat().st_mode | 0o111)
    cancel_event = threading.Event()
    outcome = []

    def run_export():
        try:
            export_video_ranges(
                source,
                destination,
                (VideoRange(0, 1),),
                preserve_source_settings=False,
                ffmpeg_executable=str(ffmpeg_stub),
                cancel_event=cancel_event,
            )
        except VideoExportCancelled:
            outcome.append("cancelled")

    worker = threading.Thread(target=run_export)
    worker.start()
    time.sleep(0.2)
    cancel_event.set()
    worker.join(timeout=5)

    assert not worker.is_alive()
    assert outcome == ["cancelled"]
    assert not destination.exists()
    assert not list(tmp_path.glob(".cancelled-*"))


def test_multi_range_export_rejects_overlaps(tmp_path):
    source = create_video(tmp_path / "source.mp4")

    with pytest.raises(VideoExportError, match="chevaucher"):
        export_video_ranges(
            source,
            tmp_path / "output.mp4",
            (VideoRange(0, 1.2), VideoRange(1, 2)),
        )


def test_default_copy_mode_refuses_a_cut_far_from_a_keyframe(tmp_path):
    source = create_video(tmp_path / "source.mp4")
    destination = tmp_path / "inexact.mp4"

    with pytest.raises(VideoExportError, match="ne permettent pas une coupe assez précise"):
        export_video_ranges(source, destination, (VideoRange(0.8, 1.0),))

    assert not destination.exists()
    assert not list(tmp_path.glob(".inexact-*"))
