from dataclasses import dataclass
from datetime import UTC, datetime
from math import isfinite
from uuid import uuid4


class RangeError(ValueError):
    """Raised when a video or GPX range cannot be retained."""


@dataclass(frozen=True, slots=True)
class VideoRange:
    start: float
    end: float

    @property
    def duration(self) -> float:
        return self.end - self.start


@dataclass(frozen=True, slots=True)
class GpxRange:
    start: datetime
    end: datetime

    @property
    def duration(self) -> float:
        return (self.end - self.start).total_seconds()


@dataclass(frozen=True, slots=True)
class RangePair:
    id: str
    video: VideoRange
    gpx: GpxRange


@dataclass(frozen=True, slots=True)
class RangeMapping:
    pair: RangePair

    @property
    def video_duration(self) -> float:
        return self.pair.video.duration

    @property
    def gpx_duration(self) -> float:
        return self.pair.gpx.duration

    @property
    def duration_difference(self) -> float:
        return self.gpx_duration - self.video_duration

    @property
    def absolute_duration_difference(self) -> float:
        return abs(self.duration_difference)

    def video_to_gpx(self, video_time: float) -> datetime:
        _validate_finite(video_time, "Position vidéo")
        if not self.pair.video.start <= video_time <= self.pair.video.end:
            raise RangeError("La position vidéo doit appartenir à la plage associée.")
        ratio = (video_time - self.pair.video.start) / self.video_duration
        return self.pair.gpx.start + (self.pair.gpx.end - self.pair.gpx.start) * ratio

    def gpx_to_video(self, gpx_time: datetime) -> float:
        gpx_time = _utc_datetime(gpx_time)
        if not self.pair.gpx.start <= gpx_time <= self.pair.gpx.end:
            raise RangeError("La position GPX doit appartenir à la plage associée.")
        elapsed = (gpx_time - self.pair.gpx.start).total_seconds()
        ratio = elapsed / (self.pair.gpx.end - self.pair.gpx.start).total_seconds()
        return self.pair.video.start + ratio * self.video_duration


class RangeEditor:
    """In-memory range collection with validation and undo/redo history."""

    def __init__(
        self,
        *,
        video_duration: float,
        gpx_start: datetime | None = None,
        gpx_end: datetime | None = None,
    ) -> None:
        _validate_finite(video_duration, "Durée vidéo")
        if video_duration <= 0:
            raise RangeError("La durée vidéo doit être strictement positive.")

        self.video_duration = video_duration
        self.gpx_start = _utc_datetime(gpx_start) if gpx_start is not None else None
        self.gpx_end = _utc_datetime(gpx_end) if gpx_end is not None else None
        if (
            self.gpx_start is not None
            and self.gpx_end is not None
            and self.gpx_start >= self.gpx_end
        ):
            raise RangeError("Les limites GPX doivent former un intervalle strictement croissant.")

        self._ranges: tuple[RangePair, ...] = ()
        self._undo: list[tuple[RangePair, ...]] = []
        self._redo: list[tuple[RangePair, ...]] = []

    @property
    def ranges(self) -> tuple[RangePair, ...]:
        return self._ranges

    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo)

    def add(self, pair: RangePair) -> RangePair:
        pair = self._normalize_pair(pair)
        if any(existing.id == pair.id for existing in self._ranges):
            raise RangeError(f"Une plage associée possède déjà l'identifiant « {pair.id} ».")
        self._validate_pair(pair)
        self._push_undo()
        self._ranges = (*self._ranges, pair)
        self._redo.clear()
        return pair

    def create(self, video: VideoRange, gpx: GpxRange) -> RangePair:
        pair = RangePair(str(uuid4()), video, gpx)
        return self.add(pair)

    def replace(self, pair: RangePair) -> RangePair:
        pair = self._normalize_pair(pair)
        if not any(existing.id == pair.id for existing in self._ranges):
            raise RangeError(f"Aucune plage associée ne possède l'identifiant « {pair.id} ».")
        self._validate_pair(pair, exclude_id=pair.id)
        self._push_undo()
        self._ranges = tuple(
            pair if existing.id == pair.id else existing for existing in self._ranges
        )
        self._redo.clear()
        return pair

    def remove(self, range_id: str) -> RangePair:
        for index, pair in enumerate(self._ranges):
            if pair.id == range_id:
                self._push_undo()
                removed = pair
                self._ranges = self._ranges[:index] + self._ranges[index + 1 :]
                self._redo.clear()
                return removed
        raise RangeError(f"Aucune plage associée ne possède l'identifiant « {range_id} ».")

    def reorder(self, range_ids: tuple[str, ...] | list[str]) -> None:
        requested = tuple(range_ids)
        current_ids = tuple(pair.id for pair in self._ranges)
        if len(requested) != len(set(requested)):
            raise RangeError("La liste de réordonnancement contient des identifiants dupliqués.")
        if set(requested) != set(current_ids) or len(requested) != len(current_ids):
            raise RangeError(
                "La liste de réordonnancement doit contenir toutes les plages, une seule fois."
            )

        by_id = {pair.id: pair for pair in self._ranges}
        reordered = tuple(by_id[range_id] for range_id in requested)
        self._push_undo()
        self._ranges = reordered
        self._redo.clear()

    def undo(self) -> bool:
        if not self._undo:
            return False
        self._redo.append(self._ranges)
        self._ranges = self._undo.pop()
        return True

    def redo(self) -> bool:
        if not self._redo:
            return False
        self._undo.append(self._ranges)
        self._ranges = self._redo.pop()
        return True

    def mapping(self, pair: RangePair) -> RangeMapping:
        normalized = self._normalize_pair(pair)
        if any(existing.id == normalized.id for existing in self._ranges):
            self._validate_pair(normalized, exclude_id=normalized.id)
        else:
            self._validate_pair(normalized)
        return RangeMapping(normalized)

    def mapping_for_id(self, range_id: str) -> RangeMapping:
        for pair in self._ranges:
            if pair.id == range_id:
                return RangeMapping(pair)
        raise RangeError(f"Aucune plage associée ne possède l'identifiant « {range_id} ».")

    def _normalize_pair(self, pair: RangePair) -> RangePair:
        if not isinstance(pair.id, str) or not pair.id.strip():
            raise RangeError("Chaque plage associée doit avoir un identifiant non vide.")
        gpx = GpxRange(_utc_datetime(pair.gpx.start), _utc_datetime(pair.gpx.end))
        return RangePair(pair.id, pair.video, gpx)

    def _validate_pair(self, pair: RangePair, *, exclude_id: str | None = None) -> None:
        video = pair.video
        gpx = pair.gpx

        _validate_finite(video.start, "Début vidéo")
        _validate_finite(video.end, "Fin vidéo")
        if video.start >= video.end:
            raise RangeError("Le début vidéo doit être strictement inférieur à la fin vidéo.")
        if video.start < 0 or video.end > self.video_duration:
            raise RangeError(
                f"Les limites vidéo doivent être comprises entre 0 et {self.video_duration:g} secondes."
            )

        if gpx.start >= gpx.end:
            raise RangeError("Le début GPX doit être strictement antérieur à la fin GPX.")
        if self.gpx_start is not None and gpx.start < self.gpx_start:
            raise RangeError("Le début GPX est antérieur aux limites disponibles.")
        if self.gpx_end is not None and gpx.end > self.gpx_end:
            raise RangeError("La fin GPX est postérieure aux limites disponibles.")

        for existing in self._ranges:
            if existing.id == exclude_id:
                continue
            if _intervals_overlap(video.start, video.end, existing.video.start, existing.video.end):
                raise RangeError("Cette plage vidéo chevauche une plage déjà conservée.")
            if _intervals_overlap(
                gpx.start.timestamp(),
                gpx.end.timestamp(),
                existing.gpx.start.timestamp(),
                existing.gpx.end.timestamp(),
            ):
                raise RangeError("Cette plage GPX chevauche une plage déjà conservée.")

    def _push_undo(self) -> None:
        self._undo.append(self._ranges)
        if len(self._undo) > 100:
            del self._undo[:-100]


def _validate_finite(value: float, label: str) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise RangeError(f"{label} doit être une valeur numérique.")
    if not isfinite(float(value)):
        raise RangeError(f"{label} doit être une valeur numérique finie.")


def _utc_datetime(value: datetime) -> datetime:
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _intervals_overlap(
    start_a: float,
    end_a: float,
    start_b: float,
    end_b: float,
) -> bool:
    return start_a < end_b and start_b < end_a
