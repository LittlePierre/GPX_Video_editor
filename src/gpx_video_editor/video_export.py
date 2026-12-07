import os
import subprocess
import tempfile
from dataclasses import replace
from math import isfinite
from pathlib import Path

from gpx_video_editor.media_probe import VideoMetadata, VideoProbeError, probe_video


class VideoExportError(RuntimeError):
    """Raised when a selected video range cannot be exported and verified."""


DURATION_TOLERANCE_SECONDS = 0.5


def export_video_range(
    source_path: str | Path,
    destination_path: str | Path,
    *,
    start_seconds: float,
    end_seconds: float,
    overwrite: bool = False,
    ffmpeg_executable: str = "ffmpeg",
) -> VideoMetadata:
    """Re-encode one range to MP4, verify it, then atomically publish the output."""
    source = Path(source_path).expanduser().resolve()
    destination = Path(destination_path).expanduser()
    if not source.is_file():
        raise FileNotFoundError(f"Fichier vidéo introuvable : {source}")
    if not isfinite(start_seconds) or not isfinite(end_seconds) or start_seconds < 0:
        raise VideoExportError("Les bornes vidéo doivent être des nombres finis positifs.")
    if end_seconds <= start_seconds:
        raise VideoExportError("La fin de la plage doit être postérieure à son début.")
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
    if end_seconds > source_metadata.duration_seconds:
        raise VideoExportError(
            "La fin de la plage dépasse la durée de la vidéo source "
            f"({source_metadata.duration_seconds:.3f} s)."
        )

    temporary_fd, temporary_name = tempfile.mkstemp(
        prefix=f".{destination.stem}-",
        suffix=".mp4",
        dir=destination.parent,
    )
    os.close(temporary_fd)
    temporary = Path(temporary_name)
    duration = end_seconds - start_seconds
    command = [
        ffmpeg_executable,
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-ss",
        f"{start_seconds:.9f}",
        "-i",
        str(source),
        "-t",
        f"{duration:.9f}",
        "-map",
        "0:v:0",
        "-map",
        "0:a?",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-crf",
        "23",
        "-c:a",
        "aac",
        "-movflags",
        "+faststart",
        str(temporary),
    ]

    try:
        try:
            result = subprocess.run(
                command,
                check=False,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=300,
            )
        except FileNotFoundError as error:
            raise VideoExportError(
                f"FFmpeg introuvable (« {ffmpeg_executable} »). "
                "Installez FFmpeg et vérifiez qu'il est dans PATH."
            ) from error
        except subprocess.TimeoutExpired as error:
            raise VideoExportError("L'export vidéo a dépassé la limite de 300 secondes.") from error
        except OSError as error:
            raise VideoExportError(f"Impossible de lancer FFmpeg : {error}") from error

        if result.returncode != 0:
            detail = result.stderr.strip()[-4000:] or "erreur non précisée"
            raise VideoExportError(f"FFmpeg n'a pas pu exporter la plage : {detail}")

        try:
            metadata = probe_video(temporary)
        except (OSError, VideoProbeError) as error:
            raise VideoExportError(f"La vidéo exportée est illisible : {error}") from error

        if metadata.duration_seconds is None:
            raise VideoExportError("La durée de la vidéo exportée n'a pas pu être vérifiée.")
        if abs(metadata.duration_seconds - duration) > DURATION_TOLERANCE_SECONDS:
            raise VideoExportError(
                "La durée de la vidéo exportée est hors tolérance : "
                f"{metadata.duration_seconds:.3f} s au lieu de {duration:.3f} s "
                f"(tolérance ±{DURATION_TOLERANCE_SECONDS:.2f} s)."
            )
        _verify_decodable(temporary, ffmpeg_executable)

        if destination.exists() and not overwrite:
            raise FileExistsError(f"Le fichier de destination existe déjà : {destination}")
        os.replace(temporary, destination)
        return replace(metadata, path=destination)
    finally:
        temporary.unlink(missing_ok=True)


def _verify_decodable(path: Path, ffmpeg_executable: str) -> None:
    command = [
        ffmpeg_executable,
        "-hide_banner",
        "-v",
        "error",
        "-i",
        str(path),
        "-f",
        "null",
        "-",
    ]
    try:
        result = subprocess.run(
            command,
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=300,
        )
    except subprocess.TimeoutExpired as error:
        raise VideoExportError("La vérification de décodage a dépassé 300 secondes.") from error
    except OSError as error:
        raise VideoExportError(f"Impossible de vérifier le décodage du MP4 : {error}") from error

    if result.returncode != 0:
        detail = result.stderr.strip()[-4000:] or "erreur non précisée"
        raise VideoExportError(f"Le MP4 exporté n'est pas entièrement décodable : {detail}")
