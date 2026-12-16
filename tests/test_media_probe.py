import subprocess
from fractions import Fraction
from pathlib import Path

import pytest

from gpx_video_editor.media_probe import VideoProbeError, probe_video

EXAMPLE_VIDEO = (
    Path(__file__).parents[1]
    / "example"
    / "FR_Le_petit_Menglonnais"
    / "FR_Le_petit_Menglonnais.mp4"
)
NEW_EXAMPLE_VIDEOS = (
    Path(__file__).parents[1] / "example" / "new_example" / "GX010005.MP4",
    Path(__file__).parents[1] / "example" / "new_example" / "GX010005_reduite.mp4",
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
            "testsrc=size=64x48:rate=5",
            "-t",
            "1",
            "-c:v",
            "mpeg4",
            "-pix_fmt",
            "yuv420p",
            "-threads",
            "1",
            str(path),
        ],
        check=True,
        capture_output=True,
    )
    return path


@pytest.mark.skipif(not EXAMPLE_VIDEO.is_file(), reason="Optional example video is not included in CI")
def test_probe_reads_example_video_metadata_from_pts():
    metadata = probe_video(EXAMPLE_VIDEO)

    assert metadata.duration_seconds == pytest.approx(1783)
    assert (metadata.width, metadata.height) == (1280, 720)
    assert metadata.average_frame_rate == Fraction(30, 1)
    assert metadata.nominal_frame_rate == Fraction(30, 1)
    assert metadata.codec_name == "av1"
    assert metadata.frame_count == 53490
    assert metadata.warnings == ()


@pytest.mark.parametrize("video_path", NEW_EXAMPLE_VIDEOS)
def test_probe_reads_1080p_60fps_new_examples(video_path):
    if not video_path.is_file():
        pytest.skip("Optional example video is not included in CI")

    metadata = probe_video(video_path)

    assert metadata.duration_seconds == pytest.approx(104.8047)
    assert (metadata.width, metadata.height) == (1920, 1080)
    assert metadata.average_frame_rate == Fraction(60000, 1001)
    assert metadata.nominal_frame_rate == Fraction(60000, 1001)
    assert metadata.frame_count == 6282
    assert metadata.warnings == ()


def test_probe_supports_paths_with_spaces_and_accents(tmp_path):
    video_path = create_video(tmp_path / "vidéo été.mp4")

    metadata = probe_video(video_path)

    assert metadata.path == video_path.resolve()
    assert metadata.duration_seconds == pytest.approx(1)
    assert metadata.frame_count == 5


def test_probe_reports_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError, match="Fichier vidéo introuvable"):
        probe_video(tmp_path / "fichier vidéo absent.mp4")


def test_probe_reports_invalid_file(tmp_path):
    invalid_video = tmp_path / "invalide.mp4"
    invalid_video.write_text("pas une vidéo", encoding="utf-8")

    with pytest.raises(VideoProbeError, match="Impossible de lire"):
        probe_video(invalid_video)


def test_probe_rejects_file_without_video_stream(tmp_path):
    audio_path = tmp_path / "audio.wav"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=1000:duration=1",
            "-c:a",
            "pcm_s16le",
            str(audio_path),
        ],
        check=True,
        capture_output=True,
    )

    with pytest.raises(VideoProbeError, match="Aucun flux vidéo"):
        probe_video(audio_path)


def test_probe_marks_unavailable_duration_as_partial_metadata(tmp_path, monkeypatch):
    from gpx_video_editor import media_probe

    video_path = create_video(tmp_path / "duration.mp4")
    monkeypatch.setattr(media_probe, "_read_packet_timing", lambda *_: None)

    metadata = probe_video(video_path)

    assert metadata.duration_seconds is None
    assert any("Durée indéterminée" in warning for warning in metadata.warnings)
    assert any("Vérifiez que le fichier vidéo" in warning for warning in metadata.warnings)


def test_probe_reports_missing_ffprobe(tmp_path):
    video_path = create_video(tmp_path / "video.mp4")

    with pytest.raises(VideoProbeError, match="ffprobe introuvable"):
        probe_video(video_path, ffprobe_executable=str(tmp_path / "ffprobe-absent"))
