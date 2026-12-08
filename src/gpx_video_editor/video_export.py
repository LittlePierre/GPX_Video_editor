import os
import subprocess
import tempfile
import threading
from collections.abc import Callable, Sequence
from dataclasses import replace
from itertools import pairwise
from math import isfinite
from pathlib import Path

from gpx_video_editor.media_probe import VideoMetadata, VideoProbeError, probe_video
from gpx_video_editor.ranges import VideoRange


class VideoExportError(RuntimeError):
    """Raised when selected video ranges cannot be exported and verified."""


class VideoExportCancelled(VideoExportError):
    """Raised when the user cancels a video export."""


DURATION_TOLERANCE_SECONDS = 0.5
ProgressCallback = Callable[[int, str], None]


def export_video_ranges(
    source_path: str | Path,
    destination_path: str | Path,
    ranges: Sequence[VideoRange],
    *,
    preserve_source_settings: bool = True,
    overwrite: bool = False,
    ffmpeg_executable: str = "ffmpeg",
    progress_callback: ProgressCallback | None = None,
    cancel_event: threading.Event | None = None,
) -> VideoMetadata:
    """Export ordered ranges, verify the MP4, then atomically publish it."""
    source = Path(source_path).expanduser().resolve()
    destination = Path(destination_path).expanduser()
    if not source.is_file():
        raise FileNotFoundError(f"Fichier vidéo introuvable : {source}")
    if not ranges:
        raise VideoExportError("Aucune plage vidéo enregistrée à exporter.")
    if destination.suffix.lower() != ".mp4":
        raise VideoExportError("Le fichier de destination doit avoir l'extension .mp4.")
    if not destination.parent.is_dir():
        raise FileNotFoundError(f"Le dossier de destination n'existe pas : {destination.parent}")

    destination = destination.resolve()
    if destination == source:
        raise VideoExportError("La destination ne peut pas remplacer la vidéo source.")
    if destination.exists() and not overwrite:
        raise FileExistsError(f"Le fichier de destination existe déjà : {destination}")

    try:
        source_metadata = probe_video(source)
    except (OSError, VideoProbeError) as error:
        raise VideoExportError(f"La vidéo source ne peut pas être vérifiée : {error}") from error
    if source_metadata.duration_seconds is None:
        raise VideoExportError("La durée de la vidéo source n'a pas pu être vérifiée.")

    _validate_ranges(ranges, source_metadata.duration_seconds)
    _check_cancelled(cancel_event)
    total_duration = sum(video_range.duration for video_range in ranges)
    try:
        with tempfile.TemporaryDirectory(
            prefix=f".{destination.stem}-",
            dir=destination.parent,
        ) as temporary_directory:
            working_directory = Path(temporary_directory)
            segments: list[Path] = []
            completed_duration = 0.0
            for index, video_range in enumerate(ranges):
                _check_cancelled(cancel_event)
                segment = working_directory / f"segment-{index:04d}.mp4"
                command = _segment_command(
                    source,
                    segment,
                    video_range,
                    preserve_source_settings=preserve_source_settings,
                    ffmpeg_executable=ffmpeg_executable,
                )
                _run_ffmpeg(
                    command,
                    ffmpeg_executable,
                    cancel_event=cancel_event,
                    progress_callback=progress_callback,
                    completed_duration=completed_duration,
                    total_duration=total_duration,
                    segment_duration=video_range.duration,
                    status=f"Traitement de la plage {index + 1}/{len(ranges)}…",
                )
                if preserve_source_settings:
                    try:
                        segment_metadata = probe_video(segment)
                    except (OSError, VideoProbeError) as error:
                        raise VideoExportError(
                            f"La plage {index + 1} copiée ne peut pas être vérifiée : {error}"
                        ) from error
                    if (
                        segment_metadata.duration_seconds is None
                        or abs(segment_metadata.duration_seconds - video_range.duration)
                        > DURATION_TOLERANCE_SECONDS
                    ):
                        measured_duration = segment_metadata.duration_seconds
                        measured_text = (
                            f"{measured_duration:.3f} s"
                            if measured_duration is not None
                            else "indéterminée"
                        )
                        raise VideoExportError(
                            f"La copie de la plage {index + 1} donnerait {measured_text}, "
                            f"au lieu de {video_range.duration:.3f} s. Les images-clés "
                            "ne permettent pas une coupe assez précise ; désactivez "
                            "« Conserver les paramètres vidéo d'origine » pour réencoder."
                        )
                segments.append(segment)
                completed_duration += video_range.duration

            concatenation_list = working_directory / "segments.txt"
            concatenation_list.write_text(
                "".join(f"file '{_escape_concat_path(segment)}'\n" for segment in segments),
                encoding="utf-8",
            )
            temporary_output = working_directory / "export.mp4"
            concat_command = [
                ffmpeg_executable,
                "-hide_banner",
                "-loglevel",
                "error",
                "-nostats",
                "-progress",
                "pipe:1",
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(concatenation_list),
                "-map",
                "0:v:0",
                "-map",
                "0:a?",
                "-c",
                "copy",
                "-movflags",
                "+faststart",
                str(temporary_output),
            ]
            _run_ffmpeg(
                concat_command,
                ffmpeg_executable,
                cancel_event=cancel_event,
                progress_callback=progress_callback,
                completed_duration=total_duration,
                total_duration=total_duration,
                segment_duration=total_duration,
                status="Assemblage des plages…",
                progress_start=90,
                progress_end=94,
            )

            _check_cancelled(cancel_event)
            try:
                metadata = probe_video(temporary_output)
            except (OSError, VideoProbeError) as error:
                raise VideoExportError(f"La vidéo exportée est illisible : {error}") from error
            if metadata.duration_seconds is None or metadata.duration_seconds <= 0:
                raise VideoExportError("La durée de la vidéo exportée n'a pas pu être vérifiée.")
            if not preserve_source_settings and abs(metadata.duration_seconds - total_duration) > (
                DURATION_TOLERANCE_SECONDS
            ):
                raise VideoExportError(
                    "La durée de la vidéo exportée est hors tolérance : "
                    f"{metadata.duration_seconds:.3f} s au lieu de {total_duration:.3f} s "
                    f"(tolérance ±{DURATION_TOLERANCE_SECONDS:.2f} s)."
                )

            _run_ffmpeg(
                [
                    ffmpeg_executable,
                    "-hide_banner",
                    "-v",
                    "error",
                    "-nostats",
                    "-progress",
                    "pipe:1",
                    "-i",
                    str(temporary_output),
                    "-f",
                    "null",
                    "-",
                ],
                ffmpeg_executable,
                cancel_event=cancel_event,
                progress_callback=progress_callback,
                completed_duration=total_duration,
                total_duration=total_duration,
                segment_duration=total_duration,
                status="Vérification complète du décodage…",
                progress_start=94,
                progress_end=99,
            )
            _check_cancelled(cancel_event)
            if destination.exists() and not overwrite:
                raise FileExistsError(f"Le fichier de destination existe déjà : {destination}")
            os.replace(temporary_output, destination)
            if progress_callback is not None:
                progress_callback(100, "Export vérifié.")
            return replace(metadata, path=destination)
    except VideoExportError:
        raise
    except OSError as error:
        raise VideoExportError(
            f"Impossible d'écrire le fichier de destination : {error}"
        ) from error


def export_video_range(
    source_path: str | Path,
    destination_path: str | Path,
    *,
    start_seconds: float,
    end_seconds: float,
    overwrite: bool = False,
    ffmpeg_executable: str = "ffmpeg",
) -> VideoMetadata:
    """Compatibility wrapper exporting one range with precise H.264/AAC encoding."""
    return export_video_ranges(
        source_path,
        destination_path,
        (VideoRange(start_seconds, end_seconds),),
        preserve_source_settings=False,
        overwrite=overwrite,
        ffmpeg_executable=ffmpeg_executable,
    )


def _validate_ranges(ranges: Sequence[VideoRange], source_duration: float) -> None:
    intervals: list[tuple[float, float]] = []
    for video_range in ranges:
        start, end = video_range.start, video_range.end
        if (
            isinstance(start, bool)
            or isinstance(end, bool)
            or not isfinite(start)
            or not isfinite(end)
            or start < 0
        ):
            raise VideoExportError("Les bornes vidéo doivent être des nombres finis positifs.")
        if end <= start:
            raise VideoExportError("La fin de chaque plage doit être postérieure à son début.")
        if end > source_duration:
            raise VideoExportError(
                f"La fin d'une plage dépasse la durée de la vidéo source ({source_duration:.3f} s)."
            )
        intervals.append((start, end))
    ordered_intervals = sorted(intervals)
    for (_, end), (next_start, _) in pairwise(ordered_intervals):
        if next_start < end:
            raise VideoExportError("Les plages vidéo à exporter ne doivent pas se chevaucher.")


def _segment_command(
    source: Path,
    segment: Path,
    video_range: VideoRange,
    *,
    preserve_source_settings: bool,
    ffmpeg_executable: str,
) -> list[str]:
    command = [
        ffmpeg_executable,
        "-hide_banner",
        "-loglevel",
        "error",
        "-nostats",
        "-progress",
        "pipe:1",
        "-y",
        "-ss",
        f"{video_range.start:.9f}",
        "-i",
        str(source),
        "-t",
        f"{video_range.duration:.9f}",
        "-map",
        "0:v:0",
        "-map",
        "0:a?",
    ]
    if preserve_source_settings:
        command.extend(["-c", "copy", "-avoid_negative_ts", "make_zero"])
    else:
        command.extend(
            [
                "-c:v",
                "libx264",
                "-preset",
                "ultrafast",
                "-crf",
                "23",
                "-c:a",
                "aac",
            ]
        )
    command.extend(["-movflags", "+faststart", str(segment)])
    return command


def _run_ffmpeg(
    command: list[str],
    ffmpeg_executable: str,
    *,
    cancel_event: threading.Event | None,
    progress_callback: ProgressCallback | None,
    completed_duration: float,
    total_duration: float,
    segment_duration: float,
    status: str,
    progress_start: int | None = None,
    progress_end: int | None = None,
) -> None:
    try:
        process = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    except FileNotFoundError as error:
        raise VideoExportError(
            f"FFmpeg introuvable (« {ffmpeg_executable} »). "
            "Installez FFmpeg et vérifiez qu'il est dans PATH."
        ) from error
    except OSError as error:
        raise VideoExportError(f"Impossible de lancer FFmpeg : {error}") from error

    previous_output_length = 0
    output_so_far = ""
    try:
        while True:
            _check_cancelled(cancel_event, process)
            try:
                stdout, stderr = process.communicate(timeout=0.2)
                output_so_far += stdout[previous_output_length:]
                if process.returncode != 0:
                    detail = stderr.strip()[-4000:] or "erreur non précisée"
                    raise VideoExportError(f"FFmpeg n'a pas pu exporter la vidéo : {detail}")
                break
            except subprocess.TimeoutExpired as error:
                output = error.stdout or ""
                if isinstance(output, bytes):
                    output = output.decode("utf-8", errors="replace")
                if len(output) > previous_output_length:
                    output_so_far += output[previous_output_length:]
                    previous_output_length = len(output)
                    _report_progress(
                        output_so_far,
                        progress_callback,
                        completed_duration=completed_duration,
                        total_duration=total_duration,
                        segment_duration=segment_duration,
                        status=status,
                        progress_start=progress_start,
                        progress_end=progress_end,
                    )
    except VideoExportCancelled:
        if process.poll() is None:
            process.terminate()
            try:
                process.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.communicate()
        raise
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()


def _report_progress(
    output: str,
    callback: ProgressCallback | None,
    *,
    completed_duration: float,
    total_duration: float,
    segment_duration: float,
    status: str,
    progress_start: int | None,
    progress_end: int | None,
) -> None:
    if callback is None:
        return
    output_time_us = None
    for line in output.splitlines():
        key, separator, value = line.partition("=")
        if separator and key == "out_time_ms":
            try:
                output_time_us = max(0, int(value))
            except ValueError:
                continue
    if progress_start is not None and progress_end is not None:
        percent = progress_start
        if segment_duration > 0 and output_time_us is not None:
            ratio = min(1.0, output_time_us / (segment_duration * 1_000_000))
            percent += round((progress_end - progress_start) * ratio)
    else:
        elapsed = completed_duration
        if segment_duration > 0 and output_time_us is not None:
            elapsed += min(segment_duration, output_time_us / 1_000_000)
        percent = round(90 * elapsed / total_duration) if total_duration > 0 else 0
    callback(max(0, min(percent, 99)), status)


def _check_cancelled(cancel_event: threading.Event | None, process=None) -> None:
    if cancel_event is not None and cancel_event.is_set():
        if process is not None and process.poll() is None:
            process.terminate()
        raise VideoExportCancelled("L'export vidéo a été annulé.")


def _escape_concat_path(path: Path) -> str:
    return str(path).replace("\\", "\\\\").replace("'", "'\\''")
