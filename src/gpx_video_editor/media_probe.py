import csv
import json
import math
import subprocess
import tempfile
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path


class VideoProbeError(RuntimeError):
    """Raised when ffprobe cannot inspect a video file."""


@dataclass(frozen=True, slots=True)
class VideoMetadata:
    path: Path
    duration_seconds: float | None
    width: int | None
    height: int | None
    average_frame_rate: Fraction | None
    nominal_frame_rate: Fraction | None
    codec_name: str | None
    frame_count: int | None
    warnings: tuple[str, ...]


def probe_video(video_path: str | Path, *, ffprobe_executable: str = "ffprobe") -> VideoMetadata:
    """Read video metadata and measure elapsed duration from presentation timestamps."""
    source = Path(video_path).expanduser()
    if not source.is_file():
        raise FileNotFoundError(f"Fichier vidéo introuvable : {source}")
    source = source.resolve()

    probe_data = _read_probe_json(source, ffprobe_executable)
    streams = probe_data.get("streams")
    if not isinstance(streams, list):
        raise VideoProbeError(f"ffprobe n'a retourné aucun flux pour « {source} ».")
    video_stream = next(
        (
            stream
            for stream in streams
            if isinstance(stream, dict) and stream.get("codec_type") == "video"
        ),
        None,
    )
    if video_stream is None:
        raise VideoProbeError(
            f"Aucun flux vidéo trouvé dans « {source} ». Choisissez un fichier contenant une vidéo."
        )

    warnings: list[str] = []
    try:
        duration = _read_packet_timing(source, ffprobe_executable)
    except VideoProbeError as error:
        duration = None
        warnings.append(f"Durée indéterminée : {error}")

    frame_count = _positive_int(video_stream.get("nb_frames"))
    width = _positive_int(video_stream.get("width"))
    height = _positive_int(video_stream.get("height"))
    average_frame_rate = _positive_fraction(video_stream.get("avg_frame_rate"))
    nominal_frame_rate = _positive_fraction(video_stream.get("r_frame_rate"))
    codec_name = _nonempty_string(video_stream.get("codec_name"))

    if duration is None and not warnings:
        warnings.append(
            "Durée indéterminée : ffprobe n'a fourni aucun PTS exploitable. "
            "Vérifiez que le fichier vidéo n'est pas tronqué."
        )
    if width is None or height is None:
        warnings.append("Résolution vidéo indisponible dans les métadonnées.")
    if average_frame_rate is None:
        warnings.append("Fréquence d'images moyenne indisponible dans les métadonnées.")
    if nominal_frame_rate is None:
        warnings.append("Fréquence d'images nominale indisponible dans les métadonnées.")
    if codec_name is None:
        warnings.append("Codec vidéo indisponible dans les métadonnées.")
    if frame_count is None:
        warnings.append("Nombre d'images indisponible dans les métadonnées.")

    return VideoMetadata(
        path=source,
        duration_seconds=duration,
        width=width,
        height=height,
        average_frame_rate=average_frame_rate,
        nominal_frame_rate=nominal_frame_rate,
        codec_name=codec_name,
        frame_count=frame_count,
        warnings=tuple(warnings),
    )


def _read_probe_json(video_path: Path, ffprobe_executable: str) -> dict[str, object]:
    command = [
        ffprobe_executable,
        "-v",
        "error",
        "-show_streams",
        "-of",
        "json",
        str(video_path),
    ]
    try:
        result = subprocess.run(
            command,
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
        )
    except FileNotFoundError as error:
        raise VideoProbeError(
            f"ffprobe introuvable (« {ffprobe_executable} »). "
            "Installez FFmpeg et vérifiez que ffprobe est dans PATH."
        ) from error
    except subprocess.TimeoutExpired as error:
        raise VideoProbeError(
            f"ffprobe n'a pas terminé l'analyse de « {video_path} » en 30 secondes."
        ) from error
    except OSError as error:
        raise VideoProbeError(f"Impossible de lancer ffprobe : {error}") from error

    if result.returncode != 0:
        detail = result.stderr.strip() or "erreur non précisée"
        raise VideoProbeError(
            f"Impossible de lire « {video_path} ». "
            f"Vérifiez le fichier et son format. ffprobe : {detail}"
        )
    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError as error:
        raise VideoProbeError(
            f"ffprobe a retourné des métadonnées invalides pour « {video_path} »."
        ) from error
    if not isinstance(data, dict):
        raise VideoProbeError(f"ffprobe a retourné une réponse invalide pour « {video_path} ».")
    return data


def _read_packet_timing(video_path: Path, ffprobe_executable: str) -> float | None:
    command = [
        ffprobe_executable,
        "-v",
        "error",
        "-select_streams",
        "v:0",
        "-show_packets",
        "-show_entries",
        "packet=pts_time,duration_time",
        "-of",
        "csv=p=0",
        str(video_path),
    ]
    first_pts: float | None = None
    last_frame_end: float | None = None

    with tempfile.TemporaryFile(mode="w+t", encoding="utf-8") as stderr:
        try:
            process = subprocess.Popen(
                command,
                stdout=subprocess.PIPE,
                stderr=stderr,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
        except FileNotFoundError as error:
            raise VideoProbeError(
                f"ffprobe introuvable (« {ffprobe_executable} »). "
                "Installez FFmpeg et vérifiez que ffprobe est dans PATH."
            ) from error
        except OSError as error:
            raise VideoProbeError(f"Impossible de lancer ffprobe : {error}") from error

        if process.stdout is None:
            process.kill()
            process.wait()
            raise VideoProbeError("ffprobe n'a pas fourni le flux des images.")

        with process.stdout:
            for row in csv.reader(process.stdout):
                if not row:
                    continue
                pts = _finite_float(row[0] if row else None)
                packet_duration = _finite_float(row[1] if len(row) > 1 else None)
                if pts is None:
                    continue
                first_pts = pts if first_pts is None else min(first_pts, pts)
                if packet_duration is not None and packet_duration > 0:
                    frame_end = pts + packet_duration
                    last_frame_end = (
                        frame_end if last_frame_end is None else max(last_frame_end, frame_end)
                    )

        return_code = process.wait()
        if return_code != 0:
            stderr.seek(0)
            detail = stderr.read(4096).strip() or "erreur non précisée"
            raise VideoProbeError(
                f"Impossible de lire les horodatages de « {video_path} ». ffprobe : {detail}"
            )

    duration = (
        last_frame_end - first_pts
        if first_pts is not None and last_frame_end is not None and last_frame_end > first_pts
        else None
    )
    return duration


def _finite_float(value: object) -> float | None:
    if not isinstance(value, str) or not value or value == "N/A":
        return None
    try:
        parsed = float(value)
    except ValueError:
        return None
    return parsed if math.isfinite(parsed) else None


def _positive_int(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        return None
    try:
        parsed = int(value)
    except ValueError:
        return None
    return parsed if parsed > 0 else None


def _positive_fraction(value: object) -> Fraction | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = Fraction(value)
    except (ValueError, ZeroDivisionError):
        return None
    return parsed if parsed > 0 else None


def _nonempty_string(value: object) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None
