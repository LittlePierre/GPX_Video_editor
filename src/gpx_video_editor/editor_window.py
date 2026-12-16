import logging
import math
import os
import sys
import threading
from datetime import datetime, timedelta
from itertools import pairwise
from pathlib import Path
from uuid import uuid4

from PySide6.QtCore import QPointF, QRectF, QSettings, QStandardPaths, Qt, QThread, QUrl, Signal
from PySide6.QtGui import (
    QActionGroup,
    QColor,
    QGuiApplication,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtNetwork import (
    QNetworkAccessManager,
    QNetworkDiskCache,
    QNetworkReply,
    QNetworkRequest,
)
from PySide6.QtWidgets import (
    QCheckBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QProgressDialog,
    QPushButton,
    QScrollArea,
    QSlider,
    QTextEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from gpx_video_editor.gpx_export import GpxExportError, GpxExportResult, export_gpx_ranges
from gpx_video_editor.gpx_io import GpxDocument, GpxParseError, GpxPoint, parse_gpx
from gpx_video_editor.i18n import SUPPORTED_LANGUAGES, _, configure_language, get_language
from gpx_video_editor.incyclist_xml import (
    IncyclistXmlError,
    IncyclistXmlResult,
    export_incyclist_xml,
)
from gpx_video_editor.media_probe import VideoMetadata, VideoProbeError, probe_video
from gpx_video_editor.project_io import (
    ProjectError,
    load_project,
    save_project,
)
from gpx_video_editor.ranges import (
    GpxRange,
    RangeEditor,
    RangeError,
    RangeMapping,
    RangePair,
    VideoRange,
)
from gpx_video_editor.timeline import RangeTimeline
from gpx_video_editor.video_export import (
    VideoExportError,
    export_video_ranges,
)

logger = logging.getLogger(__name__)


def _configure_video_backend() -> None:
    if sys.platform.startswith("linux"):
        os.environ.setdefault("QT_FFMPEG_DECODING_HW_DEVICE_TYPES", ",")


class TrackView(QWidget):
    pointSelected = Signal(object)
    mapError = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(320, 240)
        self.setMouseTracking(True)
        self._document: GpxDocument | None = None
        self._current_time: datetime | None = None
        self._global_preview = False
        self._projected_points: list[tuple[float, float, GpxPoint]] = []
        self._projected_segments: list[tuple[float, float, datetime, float, float, datetime]] = []
        self._range_pair: RangePair | None = None
        self._view_center: QPointF | None = None
        self._view_scale: float | None = None
        self._tiles_enabled = False
        self._tiles: dict[tuple[int, int, int], QPixmap] = {}
        self._requested_tiles: set[tuple[int, int, int]] = set()
        self._tile_error: str | None = None
        self._dragging_marker = False
        self._panning = False
        self._drag_position = QPointF()
        self._pan_center = QPointF()

        self._network = QNetworkAccessManager(self)
        cache = QNetworkDiskCache(self)
        cache_path = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.CacheLocation)
        cache.setCacheDirectory(
            str(Path(cache_path or Path.home() / ".cache") / "gpx-video-editor" / "osm")
        )
        cache.setMaximumCacheSize(100 * 1024 * 1024)
        self._network.setCache(cache)

    def set_document(self, document: GpxDocument | None) -> None:
        self._document = document
        self._current_time = None
        self._range_pair = None
        self._view_center = None
        self._view_scale = None
        self._projected_points = []
        self._projected_segments = []
        self.update()

    def set_range_pair(self, pair: RangePair | None) -> None:
        self._range_pair = pair
        self.update()

    def set_tiles_enabled(self, enabled: bool) -> None:
        self._tiles_enabled = enabled
        self._tile_error = None
        self.update()

    def set_current_time(self, value: datetime | None, *, global_preview: bool = False) -> None:
        self._current_time = value
        self._global_preview = global_preview
        self.update()

    def paintEvent(self, event) -> None:
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), self.palette().base())
        self._projected_points = []
        self._projected_segments = []
        if self._document is None:
            painter.setPen(self.palette().text().color())
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, _("Chargez une trace GPX"))
            return

        coordinates = [
            point
            for segment in self._document.segments
            for point in segment.points
            if point.latitude is not None and point.longitude is not None
        ]
        if not coordinates:
            painter.setPen(self.palette().text().color())
            painter.drawText(
                self.rect(),
                Qt.AlignmentFlag.AlignCenter,
                _("Aucune coordonnée valide à afficher"),
            )
            return

        projected = [(self._world_coordinates(point), point) for point in coordinates]
        projected = [(x, y, point) for (x, y), point in projected]
        min_x = min(point[0] for point in projected)
        max_x = max(point[0] for point in projected)
        min_y = min(point[1] for point in projected)
        max_y = max(point[1] for point in projected)

        bounds = self.rect().adjusted(16, 16, -16, -16)
        span_x = max(max_x - min_x, 1e-9)
        span_y = max(max_y - min_y, 1e-9)
        if self._view_center is None or self._view_scale is None:
            self._view_scale = max(
                min(bounds.width() / span_x, bounds.height() / span_y) * 0.9,
                1e-6,
            )
            self._view_center = QPointF((min_x + max_x) / 2, (min_y + max_y) / 2)

        def to_screen(x: float, y: float) -> tuple[float, float]:
            return (
                bounds.center().x() + (x - self._view_center.x()) * self._view_scale,
                bounds.center().y() + (y - self._view_center.y()) * self._view_scale,
            )

        self._projected_points = [(*to_screen(x, y), point) for x, y, point in projected]
        coordinate_lookup = {id(point): (x, y) for x, y, point in self._projected_points}

        if self._tiles_enabled:
            self._paint_tiles(painter, bounds)

        painter.setPen(QPen(QColor("#276749"), 2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for segment in self._document.segments:
            path = QPainterPath()
            started = False
            for point in segment.points:
                coordinates_for_point = coordinate_lookup.get(id(point))
                if coordinates_for_point is None:
                    started = False
                    continue
                x, y = coordinates_for_point
                if started:
                    path.lineTo(x, y)
                else:
                    path.moveTo(x, y)
                    started = True
            painter.drawPath(path)

        if self._range_pair is not None:
            painter.setPen(QPen(QColor("#dd6b20"), 3))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            for segment in self._document.segments:
                retained_path = QPainterPath()
                retained_started = False
                for point in segment.points:
                    if point.time is None:
                        retained_started = False
                        continue
                    if not (self._range_pair.gpx.start <= point.time <= self._range_pair.gpx.end):
                        retained_started = False
                        continue
                    coordinates_for_point = coordinate_lookup.get(id(point))
                    if coordinates_for_point is None:
                        retained_started = False
                        continue
                    x, y = coordinates_for_point
                    if retained_started:
                        retained_path.lineTo(x, y)
                    else:
                        retained_path.moveTo(x, y)
                        retained_started = True
                painter.drawPath(retained_path)

        for segment in self._document.segments:
            previous: tuple[float, float, datetime] | None = None
            for point in segment.points:
                coordinates_for_point = coordinate_lookup.get(id(point))
                if coordinates_for_point is None or point.time is None:
                    previous = None
                    continue
                x, y = coordinates_for_point
                if previous is not None and point.time > previous[2]:
                    self._projected_segments.append(
                        (previous[0], previous[1], previous[2], x, y, point.time)
                    )
                previous = (x, y, point.time)

        first = self._projected_points[0]
        last = self._projected_points[-1]
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#2b6cb0"))
        painter.drawEllipse(int(first[0]) - 4, int(first[1]) - 4, 8, 8)
        painter.setBrush(QColor("#c53030"))
        painter.drawEllipse(int(last[0]) - 4, int(last[1]) - 4, 8, 8)

        if self._current_time is not None:
            marker = self._position_for_time(self._current_time)
            if marker is not None:
                x, y = marker
                if self._global_preview:
                    painter.setPen(QPen(QColor("#553c9a"), 2, Qt.PenStyle.DashLine))
                    painter.setBrush(self.palette().base())
                    painter.drawEllipse(int(x) - 10, int(y) - 10, 20, 20)
                    painter.setBrush(QColor("#553c9a"))
                else:
                    painter.setPen(QPen(QColor("#1a202c"), 2))
                    painter.setBrush(QColor("#f6e05e"))
                    painter.drawEllipse(int(x) - 9, int(y) - 9, 18, 18)
                    painter.setBrush(QColor("#1a202c"))
                painter.drawEllipse(int(x) - 2, int(y) - 2, 4, 4)

        if self._tiles_enabled and self._tile_error:
            painter.setPen(QColor("#9b2c2c"))
            painter.drawText(
                self.rect().adjusted(8, 8, -8, -8),
                Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter,
                f"Fond OpenStreetMap indisponible : {self._tile_error}",
            )

    @staticmethod
    def _world_coordinates(point: GpxPoint) -> tuple[float, float]:
        longitude = point.longitude
        latitude = min(max(point.latitude, -85.05112878), 85.05112878)
        x = 256 * (longitude + 180) / 360
        latitude_radians = math.radians(latitude)
        y = 256 * (1 - math.asinh(math.tan(latitude_radians)) / math.pi) / 2
        return x, y

    def _paint_tiles(self, painter: QPainter, bounds) -> None:
        if self._view_center is None or self._view_scale is None:
            return
        zoom = min(max(round(math.log2(max(self._view_scale, 1e-6))), 0), 19)
        tiles_per_axis = 1 << zoom
        world_tile_size = 256 / tiles_per_axis
        half_world_width = bounds.width() / (2 * self._view_scale)
        half_world_height = bounds.height() / (2 * self._view_scale)
        min_x = self._view_center.x() - half_world_width
        max_x = self._view_center.x() + half_world_width
        min_y = max(0.0, self._view_center.y() - half_world_height)
        max_y = min(256.0, self._view_center.y() + half_world_height)
        start_x = math.floor(min_x / world_tile_size)
        end_x = math.floor(max_x / world_tile_size)
        start_y = max(0, math.floor(min_y / world_tile_size))
        end_y = min(tiles_per_axis - 1, math.floor(max_y / world_tile_size))

        for tile_y in range(start_y, end_y + 1):
            for unwrapped_x in range(start_x, end_x + 1):
                tile_x = unwrapped_x % tiles_per_axis
                key = (zoom, tile_x, tile_y)
                left, top = _to_screen_world(
                    unwrapped_x * world_tile_size,
                    tile_y * world_tile_size,
                    self._view_center,
                    self._view_scale,
                    bounds.center(),
                )
                right, bottom = _to_screen_world(
                    (unwrapped_x + 1) * world_tile_size,
                    (tile_y + 1) * world_tile_size,
                    self._view_center,
                    self._view_scale,
                    bounds.center(),
                )
                tile = self._tiles.get(key)
                target = QRectF(left, top, right - left, bottom - top)
                if tile is not None:
                    painter.drawPixmap(target, tile, QRectF(tile.rect()))
                else:
                    self._paint_cached_parent_tile(painter, key, target)
                if tile is None and key not in self._requested_tiles:
                    self._request_tile(key)

    def _paint_cached_parent_tile(self, painter, key: tuple[int, int, int], target: QRectF) -> bool:
        zoom, x, y = key
        for parent_zoom in range(zoom - 1, -1, -1):
            factor = 1 << (zoom - parent_zoom)
            parent_key = (parent_zoom, x // factor, y // factor)
            parent = self._tiles.get(parent_key)
            if parent is None:
                continue
            source_size_x = parent.width() / factor
            source_size_y = parent.height() / factor
            source = QRectF(
                (x % factor) * source_size_x,
                (y % factor) * source_size_y,
                source_size_x,
                source_size_y,
            )
            painter.drawPixmap(target, parent, source)
            return True
        return False

    def _request_tile(self, key: tuple[int, int, int]) -> None:
        zoom, x, y = key
        request = QNetworkRequest(QUrl(f"https://tile.openstreetmap.org/{zoom}/{x}/{y}.png"))
        request.setHeader(
            QNetworkRequest.KnownHeaders.UserAgentHeader,
            "GPX-Tagged-Video/0.1 (desktop map view)",
        )
        request.setAttribute(
            QNetworkRequest.Attribute.CacheLoadControlAttribute,
            QNetworkRequest.CacheLoadControl.PreferCache,
        )
        self._requested_tiles.add(key)
        reply = self._network.get(request)
        reply.finished.connect(lambda reply=reply, key=key: self._tile_received(reply, key))

    def _tile_received(self, reply: QNetworkReply, key: tuple[int, int, int]) -> None:
        self._requested_tiles.discard(key)
        if reply.error() != QNetworkReply.NetworkError.NoError:
            self._tile_error = reply.errorString()
            self.mapError.emit(self._tile_error)
        else:
            tile = QPixmap()
            if tile.loadFromData(bytes(reply.readAll())):
                self._tiles[key] = tile
                if len(self._tiles) > 256:
                    self._tiles.pop(next(iter(self._tiles)))
                self._tile_error = None
            else:
                self._tile_error = "l'image reçue n'est pas valide."
                self.mapError.emit(self._tile_error)
        reply.deleteLater()
        self.update()

    def _position_for_time(self, value: datetime) -> tuple[float, float] | None:
        if not self._projected_points:
            return None
        for x1, y1, time1, x2, y2, time2 in self._projected_segments:
            if time1 <= value <= time2:
                ratio = (value - time1).total_seconds() / (time2 - time1).total_seconds()
                return (x1 + (x2 - x1) * ratio, y1 + (y2 - y1) * ratio)
        timed = [
            (abs((point.time - value).total_seconds()), x, y)
            for x, y, point in self._projected_points
            if point.time is not None
        ]
        if timed:
            _, x, y = min(timed)
            return x, y
        return None

    def mousePressEvent(self, event) -> None:
        if (
            event.button() in (Qt.MouseButton.MiddleButton, Qt.MouseButton.RightButton)
            and self._view_center is not None
        ):
            self._panning = True
            self._drag_position = event.position()
            self._pan_center = QPointF(self._view_center)
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        if event.button() == Qt.MouseButton.LeftButton and self._projected_points:
            if self._current_time is not None:
                marker = self._position_for_time(self._current_time)
                if (
                    marker is not None
                    and math.hypot(
                        marker[0] - event.position().x(), marker[1] - event.position().y()
                    )
                    <= 14
                ):
                    self._dragging_marker = True
                    event.accept()
                    return
            _, _, point = min(
                self._projected_points,
                key=lambda projected: (
                    (projected[0] - event.position().x()) ** 2
                    + (projected[1] - event.position().y()) ** 2
                ),
            )
            if point.time is not None:
                self.pointSelected.emit(point.time)
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._dragging_marker:
            value = self._time_for_position(event.position())
            if value is not None:
                self.pointSelected.emit(value)
            event.accept()
            return
        if self._panning and self._view_scale is not None:
            delta = event.position() - self._drag_position
            self._view_center = QPointF(
                self._pan_center.x() - delta.x() / self._view_scale,
                self._pan_center.y() - delta.y() / self._view_scale,
            )
            self.update()
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging_marker = False
        if event.button() in (Qt.MouseButton.MiddleButton, Qt.MouseButton.RightButton):
            self._panning = False
            self.unsetCursor()
        super().mouseReleaseEvent(event)

    def wheelEvent(self, event) -> None:
        if self._view_center is None or self._view_scale is None:
            return
        bounds = self.rect().adjusted(16, 16, -16, -16)
        cursor = event.position()
        world_x = self._view_center.x() + (cursor.x() - bounds.center().x()) / self._view_scale
        world_y = self._view_center.y() + (cursor.y() - bounds.center().y()) / self._view_scale
        new_scale = min(max(self._view_scale * (1.2 ** (event.angleDelta().y() / 120)), 1e-3), 1e7)
        self._view_center = QPointF(
            world_x - (cursor.x() - bounds.center().x()) / new_scale,
            world_y - (cursor.y() - bounds.center().y()) / new_scale,
        )
        self._view_scale = new_scale
        self.update()
        event.accept()

    def _time_for_position(self, position: QPointF) -> datetime | None:
        if not self._projected_segments:
            points = [
                (math.hypot(x - position.x(), y - position.y()), point.time)
                for x, y, point in self._projected_points
                if point.time is not None
            ]
            return min(points, key=lambda item: item[0])[1] if points else None
        nearest: tuple[float, datetime] | None = None
        for x1, y1, time1, x2, y2, time2 in self._projected_segments:
            dx, dy = x2 - x1, y2 - y1
            length_squared = dx * dx + dy * dy
            ratio = (
                0.0
                if length_squared == 0
                else min(
                    max(((position.x() - x1) * dx + (position.y() - y1) * dy) / length_squared, 0),
                    1,
                )
            )
            x, y = x1 + ratio * dx, y1 + ratio * dy
            distance = math.hypot(x - position.x(), y - position.y())
            value = time1 + (time2 - time1) * ratio
            if nearest is None or distance < nearest[0]:
                nearest = (distance, value)
        return nearest[1] if nearest is not None else None


class _VideoExportThread(QThread):
    progress = Signal(int, str)
    succeeded = Signal(object)
    failed = Signal(str)

    def __init__(
        self,
        source: Path,
        destination: Path,
        ranges: tuple[VideoRange, ...],
        preserve_source_settings: bool,
        overwrite: bool,
        cancel_event: threading.Event,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._source = source
        self._destination = destination
        self._ranges = ranges
        self._preserve_source_settings = preserve_source_settings
        self._overwrite = overwrite
        self._cancel_event = cancel_event

    def run(self) -> None:
        try:
            result = export_video_ranges(
                self._source,
                self._destination,
                self._ranges,
                preserve_source_settings=self._preserve_source_settings,
                overwrite=self._overwrite,
                progress_callback=self.progress.emit,
                cancel_event=self._cancel_event,
            )
        except (OSError, VideoExportError, ValueError) as error:
            self.failed.emit(str(error))
        else:
            self.succeeded.emit(result)


class EditorWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        _configure_video_backend()
        self.setWindowTitle(_("GPX Tagged Video"))
        self.resize(1120, 760)

        self.video_metadata: VideoMetadata | None = None
        self.gpx_document: GpxDocument | None = None
        self.range_editor: RangeEditor | None = None
        self.range_pair: RangePair | None = None
        self.gpx_time_start: datetime | None = None
        self.gpx_time_end: datetime | None = None
        self._target_video_position_milliseconds = 0
        self._unsaved_changes = False
        self._project_path: Path | None = None
        self._mapping_is_global_preview = True
        self._export_thread: _VideoExportThread | None = None
        self._export_dialog: QProgressDialog | None = None
        self._export_cancel_event: threading.Event | None = None

        self.player = QMediaPlayer(self)
        self.audio_output = QAudioOutput(self)
        self.player.setAudioOutput(self.audio_output)
        self.video_widget = QVideoWidget(self)
        self.player.setVideoOutput(self.video_widget)

        self.video_path_label = QLabel(_("Vidéo : non chargée"))
        self.gpx_path_label = QLabel(_("GPX : non chargé"))
        self.video_metadata_label = QLabel(_("Durée : — | Dimensions : — | Fréquence : —"))
        self.gpx_metadata_label = QLabel(_("Points : — | Durée : —"))
        self.status_label = QLabel(_("Chargez une vidéo MP4 et une trace GPX."))
        self.warnings = QTextEdit()
        self.warnings.setReadOnly(True)
        self.warnings.setMaximumHeight(90)
        self.warnings.setPlaceholderText(_("Les avertissements de fichiers apparaîtront ici."))
        self.track_view = TrackView()
        self.basemap_checkbox = QCheckBox(
            _("Afficher OpenStreetMap (internet ; zone consultée transmise)")
        )
        self.map_attribution = QLabel(
            '<a href="https://www.openstreetmap.org/copyright">'
            + _("© OpenStreetMap contributors · données sous licence ODbL 1.0")
            + "</a>"
        )
        self.map_attribution.setOpenExternalLinks(True)
        self.map_navigation_hint = QLabel(
            _("Molette : zoom · bouton droit/milieu : déplacer · glisser le marqueur : naviguer")
        )
        self.mapping_context_label = QLabel(_("Aperçu global — aucune association sélectionnée."))

        self.play_button = QPushButton(_("Lire"))
        self.previous_frame_button = QPushButton(_("Image précédente"))
        self.next_frame_button = QPushButton(_("Image suivante"))
        self.position_slider = QSlider(Qt.Orientation.Horizontal)
        self.position_label = QLabel("00:00.000 / 00:00.000")
        self.video_timeline = RangeTimeline("vidéo")
        self.gpx_timeline = RangeTimeline("GPX")
        self.set_video_start_button = QPushButton(_("Définir le début vidéo"))
        self.set_video_end_button = QPushButton(_("Définir la fin vidéo"))
        self.set_gpx_start_button = QPushButton(_("Définir le début GPX"))
        self.set_gpx_end_button = QPushButton(_("Définir la fin GPX"))
        self.go_to_video_start_button = QPushButton(_("Aller au début vidéo"))
        self.go_to_video_end_button = QPushButton(_("Aller à la fin vidéo"))
        self.go_to_gpx_start_button = QPushButton(_("Aller au début GPX"))
        self.go_to_gpx_end_button = QPushButton(_("Aller à la fin GPX"))
        for button in (
            self.go_to_video_start_button,
            self.go_to_video_end_button,
            self.go_to_gpx_start_button,
            self.go_to_gpx_end_button,
        ):
            button.setEnabled(False)

        self.video_start = self._time_spin_box()
        self.video_end = self._time_spin_box()
        self.gpx_start = self._time_spin_box()
        self.gpx_end = self._time_spin_box()
        self.associate_button = QPushButton(_("Enregistrer l'association"))
        self.match_duration_button = QPushButton(_("Faire correspondre les durées"))
        self.match_duration_button.setToolTip(
            _(
                "Garde le début GPX actuel et ajuste sa fin à la durée vidéo. "
                "Le brouillon n'est pas enregistré automatiquement."
            )
        )
        self.summary_button = QPushButton(_("Récapitulatif"))
        self.export_button = QPushButton(_("Exporter la vidéo MP4"))
        self.export_gpx_button = QPushButton(_("Exporter le GPX"))
        self.export_incyclist_xml_button = QPushButton(_("Créer XML Incyclist"))
        self.preserve_source_settings = QCheckBox(
            _(
                "Conserver les paramètres vidéo d'origine "
                "(copie sans réencodage, précision vérifiée)"
            )
        )
        self.preserve_source_settings.setChecked(False)
        self.preserve_source_settings.setToolTip(
            _(
                "Activé : conserve les codecs et paramètres des flux. L'export est refusé "
                "si les images-clés entraînent un écart de durée supérieur à 0,50 s. "
                "Désactivé par défaut : réencode en H.264/AAC pour couper à l'image près."
            )
        )
        self.range_summary = QLabel(_("Aucune plage associée."))
        self.range_summary.setWordWrap(True)
        self.association_validation_label = QLabel(_("Chargez les deux médias."))
        self.association_validation_label.setWordWrap(True)
        self.precision_toggle = QToolButton()
        self.precision_toggle.setText(_("Ajustement précis"))
        self.precision_toggle.setCheckable(True)
        self.precision_toggle.setChecked(True)
        self.precision_toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.precision_toggle.setArrowType(Qt.ArrowType.DownArrow)
        self.precision_panel = QWidget()
        self.range_list = QListWidget()
        self.new_range_button = QPushButton(_("Nouvelle plage"))
        self.remove_range_button = QPushButton(_("Supprimer"))
        self.move_up_button = QPushButton(_("Monter"))
        self.move_down_button = QPushButton(_("Descendre"))
        self.undo_button = QPushButton(_("Annuler"))
        self.redo_button = QPushButton(_("Rétablir"))
        self.remove_range_button.setEnabled(False)
        self.move_up_button.setEnabled(False)
        self.move_down_button.setEnabled(False)
        self.undo_button.setEnabled(False)
        self.redo_button.setEnabled(False)
        self.summary_button.setEnabled(False)
        self.export_button.setEnabled(False)
        self.export_gpx_button.setEnabled(False)
        self.associate_button.setEnabled(False)
        self.match_duration_button.setEnabled(False)

        self._build_ui()
        self._connect_signals()

    @staticmethod
    def _time_spin_box() -> QDoubleSpinBox:
        spin_box = QDoubleSpinBox()
        spin_box.setDecimals(3)
        spin_box.setSingleStep(1.0)
        spin_box.setSuffix(" s")
        spin_box.setRange(0.0, 0.0)
        spin_box.setEnabled(False)
        return spin_box

    def _build_ui(self) -> None:
        central = QWidget(self)
        root = QVBoxLayout(central)

        file_menu = self.menuBar().addMenu(_("Fichier"))
        open_project_action = file_menu.addAction(_("Ouvrir un projet…"))
        save_project_action = file_menu.addAction(_("Enregistrer le projet…"))
        open_project_action.triggered.connect(self._choose_project_open)
        save_project_action.triggered.connect(self._choose_project_save)
        language_menu = self.menuBar().addMenu(_("Langue"))
        language_group = QActionGroup(language_menu)
        language_group.setExclusive(True)
        for language, name in SUPPORTED_LANGUAGES.items():
            action = language_menu.addAction(name)
            action.setCheckable(True)
            action.setChecked(language == get_language())
            language_group.addAction(action)
            action.triggered.connect(
                lambda checked=False, selected_language=language: (
                    self._select_language(selected_language) if checked else None
                )
            )

        file_row = QHBoxLayout()
        self.open_video_button = QPushButton(_("Ouvrir une vidéo MP4…"))
        self.open_gpx_button = QPushButton(_("Ouvrir une trace GPX…"))
        file_row.addWidget(self.open_video_button)
        file_row.addWidget(self.open_gpx_button)
        root.addLayout(file_row)

        media_row = QHBoxLayout()
        video_column = QVBoxLayout()
        video_column.addWidget(self.video_widget, 1)
        player_controls = QHBoxLayout()
        player_controls.addWidget(self.play_button)
        player_controls.addWidget(self.previous_frame_button)
        player_controls.addWidget(self.next_frame_button)
        player_controls.addWidget(self.position_slider, 1)
        player_controls.addWidget(self.position_label)
        video_column.addLayout(player_controls)
        video_column.addWidget(QLabel(_("Ligne de temps vidéo")))
        video_column.addWidget(self.video_timeline)
        video_markers = QHBoxLayout()
        video_markers.addWidget(self.set_video_start_button)
        video_markers.addWidget(self.set_video_end_button)
        video_column.addLayout(video_markers)
        video_navigation = QHBoxLayout()
        video_navigation.addWidget(self.go_to_video_start_button)
        video_navigation.addWidget(self.go_to_video_end_button)
        video_column.addLayout(video_navigation)
        video_column.addWidget(self.video_path_label)
        video_column.addWidget(self.video_metadata_label)

        track_column = QVBoxLayout()
        track_column.addWidget(self.basemap_checkbox)
        track_column.addWidget(self.map_attribution)
        track_column.addWidget(self.map_navigation_hint)
        track_column.addWidget(self.track_view, 1)
        track_column.addWidget(QLabel(_("Ligne de temps GPX (temps écoulé)")))
        track_column.addWidget(self.gpx_timeline)
        gpx_markers = QHBoxLayout()
        gpx_markers.addWidget(self.set_gpx_start_button)
        gpx_markers.addWidget(self.set_gpx_end_button)
        track_column.addLayout(gpx_markers)
        gpx_navigation = QHBoxLayout()
        gpx_navigation.addWidget(self.go_to_gpx_start_button)
        gpx_navigation.addWidget(self.go_to_gpx_end_button)
        track_column.addLayout(gpx_navigation)
        track_column.addWidget(self.gpx_path_label)
        track_column.addWidget(self.gpx_metadata_label)
        media_row.addLayout(video_column, 3)
        media_row.addLayout(track_column, 2)
        root.addLayout(media_row, 1)
        root.addWidget(self.mapping_context_label)

        range_layout = QFormLayout()
        range_layout.addRow(_("Début vidéo (secondes)"), self.video_start)
        range_layout.addRow(_("Fin vidéo (secondes)"), self.video_end)
        range_layout.addRow(_("Début GPX depuis le premier point"), self.gpx_start)
        range_layout.addRow(_("Fin GPX depuis le premier point"), self.gpx_end)
        precision_layout = QVBoxLayout(self.precision_panel)
        precision_layout.addLayout(range_layout)
        root.addWidget(self.precision_toggle)
        root.addWidget(self.precision_panel)

        ranges_row = QHBoxLayout()
        ranges_row.addWidget(self.range_list, 1)
        range_buttons = QVBoxLayout()
        range_buttons.addWidget(self.new_range_button)
        range_buttons.addWidget(self.remove_range_button)
        range_buttons.addWidget(self.move_up_button)
        range_buttons.addWidget(self.move_down_button)
        range_buttons.addWidget(self.undo_button)
        range_buttons.addWidget(self.redo_button)
        range_buttons.addStretch()
        ranges_row.addLayout(range_buttons)
        root.addLayout(ranges_row)

        action_row = QHBoxLayout()
        action_row.addWidget(self.match_duration_button)
        action_row.addWidget(self.associate_button)
        action_row.addWidget(self.summary_button)
        action_row.addWidget(self.export_button)
        action_row.addWidget(self.export_gpx_button)
        action_row.addWidget(self.export_incyclist_xml_button)
        action_row.addWidget(self.range_summary, 1)
        root.addLayout(action_row)
        root.addWidget(self.preserve_source_settings)
        root.addWidget(self.association_validation_label)
        root.addWidget(self.status_label)
        root.addWidget(self.warnings)
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setWidget(central)
        self.setCentralWidget(self.scroll_area)

    def _select_language(self, language: str) -> None:
        if language == get_language():
            return
        configure_language(language)
        QSettings().setValue("language", language)
        QMessageBox.information(
            self,
            _("Language changed"),
            _("Restart the application to apply the selected language."),
        )

    def _connect_signals(self) -> None:
        self.open_video_button.clicked.connect(self._choose_video)
        self.open_gpx_button.clicked.connect(self._choose_gpx)
        self.play_button.clicked.connect(self._toggle_playback)
        self.previous_frame_button.clicked.connect(lambda: self.step_video_frame(-1))
        self.next_frame_button.clicked.connect(lambda: self.step_video_frame(1))
        self.associate_button.clicked.connect(self._associate_from_controls)
        self.match_duration_button.clicked.connect(self._match_gpx_duration_to_video)
        self.precision_toggle.toggled.connect(self._toggle_precision_panel)
        self.summary_button.clicked.connect(self._show_summary)
        self.export_button.clicked.connect(self._choose_export_destination)
        self.export_gpx_button.clicked.connect(self._choose_gpx_export_destination)
        self.export_incyclist_xml_button.clicked.connect(self._choose_incyclist_xml_inputs)
        self.new_range_button.clicked.connect(self._new_range)
        self.remove_range_button.clicked.connect(self._remove_selected_range)
        self.move_up_button.clicked.connect(lambda: self._move_selected_range(-1))
        self.move_down_button.clicked.connect(lambda: self._move_selected_range(1))
        self.undo_button.clicked.connect(self._undo_range_change)
        self.redo_button.clicked.connect(self._redo_range_change)
        self.range_list.currentRowChanged.connect(self._select_range_row)
        self.set_video_start_button.clicked.connect(lambda: self._set_boundary_from_video("start"))
        self.set_video_end_button.clicked.connect(lambda: self._set_boundary_from_video("end"))
        self.set_gpx_start_button.clicked.connect(lambda: self._set_boundary_from_gpx("start"))
        self.set_gpx_end_button.clicked.connect(lambda: self._set_boundary_from_gpx("end"))
        self.go_to_video_start_button.clicked.connect(
            lambda: self.seek_video(self.video_start.value())
        )
        self.go_to_video_end_button.clicked.connect(lambda: self.seek_video(self.video_end.value()))
        self.go_to_gpx_start_button.clicked.connect(
            lambda: self._seek_gpx_elapsed(self.gpx_start.value())
        )
        self.go_to_gpx_end_button.clicked.connect(
            lambda: self._seek_gpx_elapsed(self.gpx_end.value())
        )
        self.video_timeline.positionSelected.connect(self.seek_video)
        self.gpx_timeline.positionSelected.connect(self._seek_gpx_elapsed)
        self.video_timeline.boundaryMoved.connect(self._move_video_boundary)
        self.gpx_timeline.boundaryMoved.connect(self._move_gpx_boundary)
        for control in (self.video_start, self.video_end, self.gpx_start, self.gpx_end):
            control.valueChanged.connect(self._refresh_edit_preview)
        self.position_slider.sliderMoved.connect(
            lambda milliseconds: self.seek_video(milliseconds / 1000)
        )
        self.player.positionChanged.connect(self._position_changed)
        self.player.durationChanged.connect(self._player_duration_changed)
        self.player.playbackStateChanged.connect(self._playback_state_changed)
        self.player.mediaStatusChanged.connect(self._media_status_changed)
        self.player.errorOccurred.connect(self._media_error)
        self.track_view.pointSelected.connect(self._select_gpx_time)
        self.track_view.mapError.connect(
            lambda message: self.status_label.setText(_("Fond de carte: ") + message)
        )
        self.basemap_checkbox.toggled.connect(self.track_view.set_tiles_enabled)

    def _toggle_precision_panel(self, expanded: bool) -> None:
        self.precision_panel.setVisible(expanded)
        self.precision_toggle.setArrowType(
            Qt.ArrowType.DownArrow if expanded else Qt.ArrowType.RightArrow
        )

    def load_video(self, path: str | Path) -> VideoMetadata:
        source = Path(path).expanduser()
        if source.suffix.lower() != ".mp4":
            raise ValueError("Choisissez un fichier vidéo MP4.")
        metadata = probe_video(source)
        self.video_metadata = metadata
        self._target_video_position_milliseconds = 0
        self.video_path_label.setText(_("Vidéo : ") + str(metadata.path))
        self.video_metadata_label.setText(
            _("Durée : {duration} | Dimensions : {dimensions} | Fréquence : {frame_rate}").format(
                duration=_format_seconds(metadata.duration_seconds),
                dimensions=_format_dimensions(metadata),
                frame_rate=_format_frame_rate(metadata),
            )
        )
        self.player.setSource(QUrl.fromLocalFile(str(metadata.path)))
        logger.info("Vidéo chargée : %s", metadata.path)
        self.position_slider.setValue(0)
        self.position_label.setText(f"00:00.000 / {_format_seconds(metadata.duration_seconds)}")
        self._set_warnings(_("Vidéo"), metadata.warnings)
        self.status_label.setText(_("Vidéo chargée."))
        self._refresh_range_controls()
        return metadata

    def load_gpx(self, path: str | Path) -> GpxDocument:
        document = parse_gpx(path)
        self.gpx_document = document
        self.track_view.set_document(document)
        self.gpx_path_label.setText(_("GPX : ") + str(document.path))
        self.gpx_metadata_label.setText(
            _("Points : {count} | Durée : {duration}").format(
                count=len(document.points),
                duration=_format_gpx_duration(document),
            )
        )
        self.gpx_time_start, self.gpx_time_end = _usable_time_bounds(document)
        logger.info("Trace GPX chargée : %s (%d points)", document.path, len(document.points))
        warnings = list(document.warnings)
        if self.gpx_time_start is None:
            warnings.append(
                "La sélection GPX est désactivée : il faut au moins deux points "
                "horodatés dans un ordre strictement croissant."
            )
        self._set_warnings(_("GPX"), tuple(warnings))
        self.status_label.setText(_("Trace GPX chargée."))
        self._refresh_range_controls()
        return document

    def associate_range(self) -> RangePair:
        if self.range_editor is None or self.gpx_time_start is None:
            raise RangeError("Chargez une vidéo mesurable et une trace GPX horodatée.")
        video_range = self._selected_video_range()
        gpx_range = GpxRange(
            self.gpx_time_start + timedelta(seconds=self.gpx_start.value()),
            self.gpx_time_start + timedelta(seconds=self.gpx_end.value()),
        )
        if self.range_pair is None:
            self.range_pair = self.range_editor.create(video_range, gpx_range)
        else:
            self.range_pair = RangePair(self.range_pair.id, video_range, gpx_range)
            self.range_editor.replace(self.range_pair)
        self._unsaved_changes = True
        self.range_summary.setText(self._summary_text())
        self.summary_button.setEnabled(True)
        self.export_button.setEnabled(True)
        self.export_gpx_button.setEnabled(True)
        self.track_view.set_range_pair(self.range_pair)
        self._update_track_marker(self.player.position())
        self._refresh_range_list()
        self._refresh_edit_preview()
        self.status_label.setText(_("Plages associées."))
        return self.range_pair

    def seek_video(self, seconds: float) -> float:
        """Seek to a video time, clamped to the measured or player duration."""
        if not math.isfinite(seconds):
            raise ValueError("La position vidéo doit être une valeur finie.")
        duration = (
            self.video_metadata.duration_seconds
            if self.video_metadata is not None and self.video_metadata.duration_seconds is not None
            else self.player.duration() / 1000
        )
        clamped = min(max(float(seconds), 0.0), max(float(duration), 0.0))
        self._target_video_position_milliseconds = round(clamped * 1000)
        self.player.setPosition(self._target_video_position_milliseconds)
        self._update_track_marker(self._target_video_position_milliseconds)
        return clamped

    def seek_gpx(self, value: datetime) -> float:
        """Seek the video from an absolute GPX time through the current mapping."""
        video_time = self.video_time_for_gpx(value)
        self._target_video_position_milliseconds = round(video_time * 1000)
        self.player.setPosition(self._target_video_position_milliseconds)
        self._update_track_marker(self._target_video_position_milliseconds)
        return video_time

    def step_video_frame(self, direction: int = 1) -> float:
        """Move exactly one estimated frame, using the measured frame rate."""
        if direction not in (-1, 1):
            raise ValueError("La direction doit être -1 ou 1.")
        frame_rate = None
        if self.video_metadata is not None:
            frame_rate = (
                self.video_metadata.average_frame_rate or self.video_metadata.nominal_frame_rate
            )
        step = 1 / float(frame_rate) if frame_rate is not None else 1 / 30
        return self.seek_video(self._target_video_position_milliseconds / 1000 + direction * step)

    def mapping_for_current_range(self) -> RangeMapping:
        if self.range_editor is None or self.range_pair is None:
            raise RangeError("Aucune plage associée n'est disponible.")
        return self.range_editor.mapping_for_id(self.range_pair.id)

    def mapping_for_navigation(self, video_time: float | None = None) -> RangeMapping:
        if video_time is None:
            video_time = self._target_video_position_milliseconds / 1000
        if (
            self.range_pair is not None
            and self.range_pair.video.start <= video_time <= self.range_pair.video.end
        ):
            return self.mapping_for_current_range()
        return self._global_preview_mapping()

    def _global_preview_mapping(self) -> RangeMapping:
        if (
            self.video_metadata is None
            or self.video_metadata.duration_seconds is None
            or self.gpx_time_start is None
            or self.gpx_time_end is None
        ):
            raise RangeError("Chargez une vidéo mesurable et une trace GPX horodatée.")
        return RangeMapping(
            RangePair(
                "full-preview",
                VideoRange(0.0, self.video_metadata.duration_seconds),
                GpxRange(self.gpx_time_start, self.gpx_time_end),
            )
        )

    def video_time_for_gpx(self, value: datetime) -> float:
        if (
            not self._mapping_is_global_preview
            and self.range_pair is not None
            and self.range_pair.gpx.start <= value <= self.range_pair.gpx.end
        ):
            return self.mapping_for_current_range().gpx_to_video(value)
        return self._global_preview_mapping().gpx_to_video(value)

    def gpx_time_for_video(self, value: float) -> datetime:
        return self.mapping_for_navigation(value).video_to_gpx(value)

    def summary_text(self) -> str:
        if self.range_pair is None or self.video_metadata is None:
            raise RangeError("Associez une plage vidéo et une plage GPX avant le récapitulatif.")
        mapping = self.mapping_for_current_range()
        ranges = self.range_editor.ranges if self.range_editor is not None else ()
        selected_duration = sum(pair.video.duration for pair in ranges)
        encoding = (
            _("Copie sans réencodage ; refusée si l'écart de durée dépasse ±0,50 s.")
            if self.preserve_source_settings.isChecked()
            else _("Réencodage H.264/AAC ; précision à l'image, tolérance de durée ±0,50 s.")
        )
        return _(
            "Vidéo source : {video}\n"
            "Trace source : {gpx}\n"
            "Plages vidéo exportées (ordre de la liste) : {count} "
            "({selected_duration:.3f} s au total)\n"
            "Plage vidéo : {video_start:.3f}–{video_end:.3f} s "
            "({video_duration:.3f} s)\n"
            "Plage GPX : {gpx_start} – {gpx_end} "
            "({gpx_duration:.3f} s)\n"
            "Écart GPX − vidéo : {difference:+.3f} s\n"
            "Mode d'export : {encoding}"
        ).format(
            video=self.video_metadata.path,
            gpx=self.gpx_document.path if self.gpx_document else "—",
            count=len(ranges),
            selected_duration=selected_duration,
            video_start=self.range_pair.video.start,
            video_end=self.range_pair.video.end,
            video_duration=mapping.video_duration,
            gpx_start=_format_datetime(self.range_pair.gpx.start),
            gpx_end=_format_datetime(self.range_pair.gpx.end),
            gpx_duration=mapping.gpx_duration,
            difference=mapping.duration_difference,
            encoding=encoding,
        )

    def export_to(self, destination: str | Path, *, overwrite: bool = False) -> VideoMetadata:
        if self.range_editor is None or not self.range_editor.ranges or self.video_metadata is None:
            raise RangeError("Enregistrez au moins une plage vidéo avant l'export.")
        return export_video_ranges(
            self.video_metadata.path,
            destination,
            tuple(pair.video for pair in self.range_editor.ranges),
            preserve_source_settings=self.preserve_source_settings.isChecked(),
            overwrite=overwrite,
        )

    def export_gpx_to(
        self,
        destination: str | Path,
        *,
        overwrite: bool = False,
    ) -> GpxExportResult:
        if self.range_editor is None or not self.range_editor.ranges or self.gpx_document is None:
            raise RangeError("Enregistrez au moins une plage GPX avant l'export.")
        return export_gpx_ranges(
            self.gpx_document,
            self.range_editor.ranges,
            destination,
            overwrite=overwrite,
        )

    def export_incyclist_xml_to(
        self,
        video_path: str | Path,
        gpx_path: str | Path,
        destination: str | Path,
        *,
        overwrite: bool = False,
        title: str | None = None,
    ) -> IncyclistXmlResult:
        return export_incyclist_xml(
            video_path,
            gpx_path,
            destination,
            overwrite=overwrite,
            title=title,
        )

    def _refresh_range_controls(self) -> None:
        can_select_video = (
            self.video_metadata is not None
            and self.video_metadata.duration_seconds is not None
            and self.video_metadata.duration_seconds > 0
        )
        can_select_gpx = (
            self.gpx_time_start is not None
            and self.gpx_time_end is not None
            and self.gpx_time_end > self.gpx_time_start
        )
        if can_select_video:
            duration = self.video_metadata.duration_seconds
            self.video_start.setRange(0.0, duration)
            self.video_end.setRange(0.0, duration)
            self.video_start.setValue(0.0)
            self.video_end.setValue(min(10.0, duration))
        if can_select_gpx:
            duration = (self.gpx_time_end - self.gpx_time_start).total_seconds()
            self.gpx_start.setRange(0.0, duration)
            self.gpx_end.setRange(0.0, duration)
            self.gpx_start.setValue(0.0)
            self.gpx_end.setValue(min(10.0, duration))
        self.video_start.setEnabled(can_select_video)
        self.video_end.setEnabled(can_select_video)
        self.gpx_start.setEnabled(can_select_gpx)
        self.gpx_end.setEnabled(can_select_gpx)
        self.set_video_start_button.setEnabled(can_select_video)
        self.set_video_end_button.setEnabled(can_select_video)
        self.set_gpx_start_button.setEnabled(can_select_gpx)
        self.set_gpx_end_button.setEnabled(can_select_gpx)
        self.go_to_video_start_button.setEnabled(can_select_video)
        self.go_to_video_end_button.setEnabled(can_select_video)
        can_navigate_gpx = can_select_video and can_select_gpx
        self.go_to_gpx_start_button.setEnabled(can_navigate_gpx)
        self.go_to_gpx_end_button.setEnabled(can_navigate_gpx)
        self.match_duration_button.setEnabled(can_select_video and can_select_gpx)
        if can_select_video and can_select_gpx:
            self.range_editor = RangeEditor(
                video_duration=self.video_metadata.duration_seconds,
                gpx_start=self.gpx_time_start,
                gpx_end=self.gpx_time_end,
            )
            self.range_pair = None
            self.range_summary.setText(_("Aucune plage associée."))
            self.track_view.set_range_pair(None)
            self.range_list.clear()
            self.associate_button.setText(_("Enregistrer l'association"))
            self.associate_button.setEnabled(True)
            self.summary_button.setEnabled(False)
            self.export_button.setEnabled(False)
        else:
            self.range_editor = None
            self.range_pair = None
            self.range_list.clear()
            self.associate_button.setText(_("Enregistrer l'association"))
            self.associate_button.setEnabled(False)
            self.summary_button.setEnabled(False)
            self.export_button.setEnabled(False)
        self._update_track_marker(self.player.position())
        self._refresh_edit_preview()
        self._refresh_range_buttons()

    def _selected_video_range(self) -> VideoRange:
        return VideoRange(self.video_start.value(), self.video_end.value())

    def _refresh_edit_preview(self) -> None:
        if self.range_editor is None or self.gpx_time_start is None:
            self.association_validation_label.setText(_("Chargez les deux médias."))
            self.associate_button.setEnabled(False)
            self._refresh_timelines()
            return

        video_range = self._selected_video_range()
        gpx_range = GpxRange(
            self.gpx_time_start + timedelta(seconds=self.gpx_start.value()),
            self.gpx_time_start + timedelta(seconds=self.gpx_end.value()),
        )
        pair_id = self.range_pair.id if self.range_pair is not None else str(uuid4())
        candidate = RangePair(pair_id, video_range, gpx_range)
        try:
            mapping = self.range_editor.mapping(candidate)
        except RangeError as error:
            video_duration = video_range.duration
            gpx_duration = gpx_range.duration
            self.range_summary.setText(
                _("Vidéo {video:.3f} s · GPX {gpx:.3f} s · écart {difference:+.3f} s").format(
                    video=video_duration,
                    gpx=gpx_duration,
                    difference=gpx_duration - video_duration,
                )
            )
            self.association_validation_label.setText(
                _("Bornes invalides — {error} L'association ne peut pas être enregistrée.").format(
                    error=_(str(error))
                )
            )
            self.associate_button.setEnabled(False)
            self.summary_button.setEnabled(False)
        else:
            if self.range_pair is None:
                state = _("Nouvelle association — non enregistrée")
            elif video_range == self.range_pair.video and gpx_range == self.range_pair.gpx:
                state = _("Association enregistrée sélectionnée")
            else:
                state = _("Modification non enregistrée")
            is_saved_selection = (
                self.range_pair is not None
                and video_range == self.range_pair.video
                and gpx_range == self.range_pair.gpx
            )
            self.range_summary.setText(
                _(
                    "{state}\nVideo {video:.3f} s · "
                    "GPX {gpx:.3f} s · "
                    "GPX − video difference {difference:+.3f} s"
                ).format(
                    state=state,
                    video=mapping.video_duration,
                    gpx=mapping.gpx_duration,
                    difference=mapping.duration_difference,
                )
            )
            self.association_validation_label.setText(
                _(
                    "Bornes valides. Correspondance linéaire entre les bornes ; "
                    "la vidéo conserve sa vitesse normale."
                )
            )
            self.associate_button.setEnabled(True)
            self.summary_button.setEnabled(is_saved_selection)

        self.associate_button.setText(
            _("Mettre à jour l'association")
            if self.range_pair is not None
            else _("Enregistrer l'association")
        )
        self._refresh_timelines()

    def _match_gpx_duration_to_video(self) -> None:
        if self.range_editor is None or not self.gpx_start.isEnabled():
            message = _("Chargez une vidéo mesurable et une trace GPX avant d'aligner les durées.")
            self.association_validation_label.setText(message)
            self.status_label.setText(message)
            return

        video_duration = self.video_end.value() - self.video_start.value()
        if video_duration <= 0:
            message = _(
                "La plage vidéo doit avoir une durée strictement positive avant "
                "de faire correspondre les durées."
            )
            self.association_validation_label.setText(message)
            self.status_label.setText(message)
            return

        target_gpx_end = self.gpx_start.value() + video_duration
        if target_gpx_end > self.gpx_end.maximum():
            available_duration = max(self.gpx_end.maximum() - self.gpx_start.value(), 0.0)
            message = _(
                "Alignement impossible : il ne reste que {available:.3f} s "
                "de GPX après le début choisi, contre {video:.3f} s pour la vidéo. "
                "Aucune borne n'a été modifiée ; avancez le début GPX ou raccourcissez "
                "la plage vidéo."
            ).format(available=available_duration, video=video_duration)
            self.association_validation_label.setText(message)
            self.status_label.setText(message)
            return

        self.gpx_end.setValue(target_gpx_end)
        self.status_label.setText(
            _(
                "Fin GPX ajustée au début choisi pour obtenir {duration:.3f} s. "
                "Vérifiez le brouillon avant de l'enregistrer."
            ).format(duration=video_duration)
        )
        self._refresh_edit_preview()

    def _refresh_timelines(self) -> None:
        video_duration = (
            self.video_metadata.duration_seconds if self.video_metadata is not None else None
        )
        gpx_duration = (
            (self.gpx_time_end - self.gpx_time_start).total_seconds()
            if self.gpx_time_start is not None and self.gpx_time_end is not None
            else None
        )
        video_position = self._target_video_position_milliseconds / 1000
        current_time = self.track_view._current_time
        gpx_position = (
            (current_time - self.gpx_time_start).total_seconds()
            if current_time is not None and self.gpx_time_start is not None
            else 0.0
        )
        pairs = self.range_editor.ranges if self.range_editor is not None else ()
        self.video_timeline.set_state(
            duration=video_duration,
            position=video_position,
            ranges=tuple((pair.id, pair.video.start, pair.video.end) for pair in pairs),
            selected_id=self.range_pair.id if self.range_pair is not None else None,
            draft=(self.video_start.value(), self.video_end.value())
            if self.video_start.isEnabled()
            else None,
        )
        self.gpx_timeline.set_state(
            duration=gpx_duration,
            position=gpx_position,
            ranges=tuple(
                (
                    pair.id,
                    (pair.gpx.start - self.gpx_time_start).total_seconds(),
                    (pair.gpx.end - self.gpx_time_start).total_seconds(),
                )
                for pair in pairs
            )
            if self.gpx_time_start is not None
            else (),
            selected_id=self.range_pair.id if self.range_pair is not None else None,
            draft=(self.gpx_start.value(), self.gpx_end.value())
            if self.gpx_start.isEnabled()
            else None,
        )

    def _set_boundary_from_video(self, boundary: str) -> None:
        value = self._target_video_position_milliseconds / 1000
        (self.video_start if boundary == "start" else self.video_end).setValue(value)

    def _set_boundary_from_gpx(self, boundary: str) -> None:
        if self.track_view._current_time is None or self.gpx_time_start is None:
            return
        value = (self.track_view._current_time - self.gpx_time_start).total_seconds()
        (self.gpx_start if boundary == "start" else self.gpx_end).setValue(value)

    def _seek_gpx_elapsed(self, seconds: float) -> None:
        if self.gpx_time_start is None:
            return
        try:
            self.seek_gpx(self.gpx_time_start + timedelta(seconds=seconds))
        except RangeError as error:
            self.status_label.setText(_(str(error)))

    def _move_video_boundary(self, boundary: str, seconds: float) -> None:
        (self.video_start if boundary == "start" else self.video_end).setValue(seconds)

    def _move_gpx_boundary(self, boundary: str, seconds: float) -> None:
        (self.gpx_start if boundary == "start" else self.gpx_end).setValue(seconds)

    def _summary_text(self) -> str:
        mapping = self.mapping_for_current_range()
        return _("Vidéo {video:.3f} s · GPX {gpx:.3f} s · écart {difference:+.3f} s").format(
            video=mapping.video_duration,
            gpx=mapping.gpx_duration,
            difference=mapping.duration_difference,
        )

    def _set_warnings(self, source: str, warnings: tuple[str, ...]) -> None:
        current = self.warnings.toPlainText().splitlines()
        current = [
            line
            for line in current
            if not line.startswith((_("Vidéo :"), _("GPX :"), "Vidéo :", "GPX :"))
        ]
        if warnings:
            current.extend([f"{source} : {_(warning)}" for warning in warnings])
        self.warnings.setPlainText("\n".join(current))

    def _position_changed(self, position: int) -> None:
        if position != 0 or self._target_video_position_milliseconds == 0:
            self._target_video_position_milliseconds = position
        else:
            position = self._target_video_position_milliseconds
        self.position_slider.setValue(position)
        duration = self.player.duration()
        self.position_label.setText(
            f"{_format_milliseconds(position)} / {_format_milliseconds(duration)}"
        )
        self._update_track_marker(position)

    def _player_duration_changed(self, duration: int) -> None:
        self.position_slider.setRange(0, max(0, duration))

    def _update_track_marker(self, position_milliseconds: int) -> None:
        video_time = position_milliseconds / 1000
        if self.video_metadata is not None and self.video_metadata.duration_seconds is not None:
            video_time = min(video_time, self.video_metadata.duration_seconds)
        try:
            mapping = self.mapping_for_navigation(video_time)
        except RangeError:
            self._mapping_is_global_preview = True
            self.track_view.set_current_time(None, global_preview=True)
            self.mapping_context_label.setText(
                _("Aperçu GPX indisponible : vérifiez la durée vidéo et les horodatages GPX.")
            )
            self._refresh_timelines()
            return
        is_global = self.range_pair is None or mapping.pair.id == "full-preview"
        self._mapping_is_global_preview = is_global
        self.track_view.set_current_time(mapping.video_to_gpx(video_time), global_preview=is_global)
        if self.range_pair is None:
            self.mapping_context_label.setText(
                _("Aperçu global — aucune association sélectionnée.")
            )
        elif is_global:
            self.mapping_context_label.setText(
                _(
                    "Hors de l'association sélectionnée — aperçu global. "
                    "Ce repère n'est pas une synchronisation validée."
                )
            )
        else:
            self.mapping_context_label.setText(
                _("Dans l'association sélectionnée — correspondance linéaire entre ses bornes.")
            )
        self._refresh_timelines()

    def _select_gpx_time(self, value: datetime) -> None:
        try:
            self.seek_gpx(value)
        except RangeError as error:
            self.status_label.setText(_(str(error)))
            return

    def _toggle_playback(self) -> None:
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
        else:
            self.player.play()

    def _playback_state_changed(self, state: QMediaPlayer.PlaybackState) -> None:
        self.play_button.setText(
            _("Pause") if state == QMediaPlayer.PlaybackState.PlayingState else _("Lire")
        )

    def _media_status_changed(self, status: QMediaPlayer.MediaStatus) -> None:
        logger.info(
            "Qt Multimedia status %s for %s",
            status,
            self.player.source().toString(),
        )

    def _media_error(self, error: QMediaPlayer.Error, error_string: str) -> None:
        logger.error(
            "Qt Multimedia error %s (status %s, source %s): %s",
            error,
            self.player.mediaStatus(),
            self.player.source().toString(),
            error_string or self.player.errorString(),
        )
        if error_string:
            self.status_label.setText(_("Erreur de lecture : ") + error_string)

    def _choose_video(self) -> None:
        path = QFileDialog.getOpenFileName(
            self,
            _("Ouvrir une vidéo"),
            "",
            _("Vidéos MP4 (*.mp4);;Tous les fichiers (*)"),
        )[0]
        if not path:
            return
        try:
            self.load_video(path)
        except (OSError, ValueError, VideoProbeError) as error:
            self._show_error(_("Chargement de la vidéo impossible"), error)

    def _choose_gpx(self) -> None:
        path = QFileDialog.getOpenFileName(
            self,
            _("Ouvrir une trace GPX"),
            "",
            _("Traces GPX (*.gpx);;Tous les fichiers (*)"),
        )[0]
        if not path:
            return
        try:
            self.load_gpx(path)
        except (OSError, GpxParseError) as error:
            self._show_error(_("Chargement du GPX impossible"), error)

    def _associate_from_controls(self) -> None:
        try:
            self.associate_range()
        except RangeError as error:
            message = _(str(error))
            self.status_label.setText(message)
            QMessageBox.warning(self, _("Plage invalide"), message)

    def _show_summary(self) -> None:
        try:
            text = self.summary_text()
        except RangeError as error:
            self._show_error(_("Récapitulatif indisponible"), error)
            return
        QMessageBox.information(self, _("Récapitulatif de la plage"), text)

    def _choose_export_destination(self) -> None:
        if (
            self.range_editor is None
            or not self.range_editor.ranges
            or self.video_metadata is None
            or self._export_thread is not None
        ):
            return
        path = QFileDialog.getSaveFileName(
            self,
            _("Exporter les plages vidéo"),
            "video_exportee.mp4",
            _("Vidéo MP4 (*.mp4)"),
        )[0]
        if not path:
            return
        destination = Path(path)
        if destination.suffix.lower() != ".mp4":
            destination = destination.with_suffix(".mp4")
        overwrite = False
        if destination.exists():
            answer = QMessageBox.question(
                self,
                _("Remplacer le fichier ?"),
                _("Le fichier existe déjà :\n{path}\n\nVoulez-vous le remplacer ?").format(
                    path=destination
                ),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
            overwrite = True
        self._start_video_export(destination, overwrite=overwrite)

    def _choose_gpx_export_destination(self) -> None:
        if (
            self.range_editor is None
            or not self.range_editor.ranges
            or self.gpx_document is None
            or self._export_thread is not None
        ):
            return
        path = QFileDialog.getSaveFileName(
            self,
            _("Exporter les plages GPX"),
            "trace_exportee.gpx",
            _("Trace GPX (*.gpx)"),
        )[0]
        if not path:
            return
        destination = Path(path)
        if destination.suffix.lower() != ".gpx":
            destination = destination.with_suffix(".gpx")
        overwrite = False
        if destination.exists():
            answer = QMessageBox.question(
                self,
                _("Remplacer le fichier ?"),
                _("Le fichier existe déjà :\n{path}\n\nVoulez-vous le remplacer ?").format(
                    path=destination
                ),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
            overwrite = True
        logger.info("Début de l'export GPX vers %s", destination)
        try:
            result = self.export_gpx_to(destination, overwrite=overwrite)
        except (OSError, GpxExportError, RangeError) as error:
            logger.exception("Échec de l'export GPX vers %s", destination)
            self._show_error(_("Export GPX impossible"), error)
            return
        logger.info(
            "Export GPX terminé : %s (%d points, %d segments)",
            result.path,
            result.point_count,
            result.segment_count,
        )
        self.status_label.setText(_("Export GPX vérifié : ") + str(result.path))
        QMessageBox.information(
            self,
            _("Export GPX terminé"),
            _(
                "Trace exportée et vérifiée :\n{path}\n"
                "{points} points, {segments} segments\n"
                "Durée recalculée : {duration:.3f} s\n\n"
                "Frontières interpolées : {interpolated} "
                "(interpolation linéaire des coordonnées et de l'altitude uniquement).\n\n"
                "La sortie ne contient que les coordonnées, l'altitude disponible "
                "et les nouveaux horodatages. Métadonnées et extensions sont exclues."
            ).format(
                path=result.path,
                points=result.point_count,
                segments=result.segment_count,
                duration=result.duration_seconds,
                interpolated=result.interpolated_boundary_count,
            ),
        )

    def _choose_incyclist_xml_inputs(self) -> None:
        if self._export_thread is not None:
            return
        video_path = QFileDialog.getOpenFileName(
            self,
            _("Choisir la vidéo MP4 exportée"),
            "",
            _("Vidéo MP4 (*.mp4)"),
        )[0]
        if not video_path:
            return
        gpx_path = QFileDialog.getOpenFileName(
            self,
            _("Choisir la trace GPX exportée"),
            "",
            _("Trace GPX (*.gpx)"),
        )[0]
        if not gpx_path:
            return
        path = QFileDialog.getSaveFileName(
            self,
            _("Créer le fichier XML Incyclist"),
            f"{Path(video_path).stem}.xml",
            _("XML (*.xml)"),
        )[0]
        if not path:
            return
        destination = Path(path)
        if destination.suffix.lower() != ".xml":
            destination = destination.with_suffix(".xml")
        title, accepted = QInputDialog.getText(
            self,
            _("Titre de la sortie"),
            _("Titre à afficher dans le XML Incyclist :"),
            text=Path(video_path).stem,
        )
        if not accepted:
            return
        title = title.strip()
        if not title:
            QMessageBox.warning(
                self,
                _("Titre invalide"),
                _("Le titre de la sortie ne peut pas être vide."),
            )
            return
        overwrite = False
        if destination.exists():
            answer = QMessageBox.question(
                self,
                _("Remplacer le fichier ?"),
                _("Le fichier existe déjà :\n{path}\n\nVoulez-vous le remplacer ?").format(
                    path=destination
                ),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
            overwrite = True
        answer = QMessageBox.question(
            self,
            _("Détection du pays"),
            _(
                "Pour déterminer le pays, la première coordonnée GPX sera transmise "
                "à Nominatim/OpenStreetMap. Continuer ?\n\n"
                "© OpenStreetMap contributors"
            ),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            result = self.export_incyclist_xml_to(
                video_path,
                gpx_path,
                destination,
                overwrite=overwrite,
                title=title,
            )
        except (OSError, IncyclistXmlError, ValueError) as error:
            logger.exception("Échec de la création du XML Incyclist vers %s", destination)
            self._show_error(_("Création du XML Incyclist impossible"), error)
            return
        logger.info("XML Incyclist créé et vérifié : %s", result.path)
        self.status_label.setText(_("XML Incyclist vérifié : ") + str(result.path))
        QMessageBox.information(
            self,
            _("XML Incyclist créé"),
            _(
                "Fichier XML vérifié :\n{path}\n\n"
                "Vidéo : {video}\nGPX : {gpx}\n"
                "Framerate mesuré : {rate:g} i/s\n"
                "Frames : {frames} (1–{frames})\n\n"
                "La compatibilité avec l'importeur Incyclist n'a pas été vérifiée."
            ).format(
                path=result.path,
                video=result.video_path,
                gpx=result.gpx_path,
                rate=result.frame_rate,
                frames=result.frame_count,
            ),
        )

    def _start_video_export(self, destination: Path, *, overwrite: bool) -> None:
        if self.range_editor is None or self.video_metadata is None:
            return
        logger.info("Début de l'export vidéo vers %s", destination)
        self._export_cancel_event = threading.Event()
        self._export_dialog = QProgressDialog(
            _("Préparation de l'export…"),
            _("Annuler l'export"),
            0,
            100,
            self,
        )
        self._export_dialog.setWindowTitle(_("Export vidéo"))
        self._export_dialog.setWindowModality(Qt.WindowModality.WindowModal)
        self._export_dialog.setMinimumDuration(0)
        self._export_dialog.setAutoClose(False)
        self._export_dialog.canceled.connect(self._cancel_video_export)

        self._export_thread = _VideoExportThread(
            self.video_metadata.path,
            destination,
            tuple(pair.video for pair in self.range_editor.ranges),
            self.preserve_source_settings.isChecked(),
            overwrite,
            self._export_cancel_event,
            self,
        )
        self._export_thread.progress.connect(self._video_export_progress)
        self._export_thread.succeeded.connect(self._video_export_succeeded)
        self._export_thread.failed.connect(self._video_export_failed)
        self._export_thread.finished.connect(self._video_export_thread_finished)
        self.export_button.setEnabled(False)
        self.export_gpx_button.setEnabled(False)
        self.export_incyclist_xml_button.setEnabled(False)
        self.status_label.setText(_("Export vidéo en cours…"))
        self._export_dialog.show()
        self._export_thread.start()

    def _video_export_progress(self, value: int, message: str) -> None:
        if self._export_dialog is not None:
            self._export_dialog.setValue(value)
            self._export_dialog.setLabelText(_(message))
        self.status_label.setText(_(message))

    def _cancel_video_export(self) -> None:
        if self._export_cancel_event is not None:
            self._export_cancel_event.set()
        if self._export_dialog is not None:
            self._export_dialog.setLabelText(_("Annulation de l'export…"))
        self.status_label.setText(_("Annulation de l'export vidéo…"))

    def _video_export_succeeded(self, metadata: VideoMetadata) -> None:
        if self._export_dialog is not None:
            self._export_dialog.setValue(100)
            self._export_dialog.close()
        total_selected = (
            sum(pair.video.duration for pair in self.range_editor.ranges)
            if self.range_editor is not None
            else 0.0
        )
        self.status_label.setText(_("Export MP4 vérifié : ") + str(metadata.path))
        logger.info("Export vidéo terminé et vérifié : %s", metadata.path)
        details = _(
            "Vidéo exportée et vérifiée :\n{path}\n"
            "Durée mesurée : {duration}\n"
            "Durée des plages sélectionnées : {selected}"
        ).format(
            path=metadata.path,
            duration=_format_seconds(metadata.duration_seconds),
            selected=_format_seconds(total_selected),
        )
        if self.preserve_source_settings.isChecked():
            details += "\n" + _("Les coupes sont limitées aux images-clés.")
        QMessageBox.information(self, _("Export terminé"), details)

    def _video_export_failed(self, message: str) -> None:
        if self._export_dialog is not None:
            self._export_dialog.close()
        if self._export_cancel_event is not None and self._export_cancel_event.is_set():
            logger.warning("Export vidéo annulé : %s", message)
            self.status_label.setText(_("Export annulé : ") + message)
            return
        logger.error("Échec de l'export vidéo : %s", message)
        self.status_label.setText(_("Échec de l'export : ") + message)
        QMessageBox.critical(self, _("Export impossible"), message)

    def _video_export_thread_finished(self) -> None:
        thread = self._export_thread
        self._export_thread = None
        self._export_cancel_event = None
        if thread is not None:
            thread.deleteLater()
        if self._export_dialog is not None:
            self._export_dialog.close()
            self._export_dialog.deleteLater()
            self._export_dialog = None
        self._refresh_range_buttons()
        self._refresh_edit_preview()

    def save_project(self, path: str | Path) -> Path:
        if self.video_metadata is None or self.gpx_document is None:
            raise ProjectError("Chargez une vidéo et une trace GPX avant d'enregistrer.")
        if self.range_editor is None:
            raise ProjectError("Les sources chargées ne permettent pas de définir des plages.")
        destination = save_project(
            path,
            video_path=self.video_metadata.path,
            gpx_path=self.gpx_document.path,
            ranges=self.range_editor.ranges,
        )
        self._project_path = destination
        self._unsaved_changes = False
        self.status_label.setText(_("Projet enregistré : ") + str(destination))
        return destination

    def open_project(self, path: str | Path) -> None:
        project = load_project(path)
        missing = [p for p in (project.video_path, project.gpx_path) if not p.is_file()]
        if missing:
            names = "\n".join(str(p) for p in missing)
            raise ProjectError(
                _(
                    "Une source du projet est déplacée ou manquante. "
                    "Rechargez-la depuis son nouvel emplacement.\n"
                )
                + names
            )
        self.load_video(project.video_path)
        self.load_gpx(project.gpx_path)
        if self.range_editor is None:
            raise ProjectError("Les sources du projet ne permettent pas de définir des plages.")
        for pair in project.ranges:
            self.range_editor.add(pair)
        self._project_path = Path(path).expanduser().resolve()
        self._unsaved_changes = False
        self.range_pair = None
        self.track_view.set_range_pair(None)
        self._refresh_range_list()
        self.status_label.setText(_("Projet rouvert : ") + str(self._project_path))

    def _choose_project_save(self) -> None:
        initial = str(self._project_path) if self._project_path is not None else "montage.gpv.json"
        path = QFileDialog.getSaveFileName(
            self,
            _("Enregistrer le projet"),
            initial,
            _("Projet GPX Tagged Video (*.gpv.json *.json)"),
        )[0]
        if not path:
            return
        destination = Path(path)
        if destination.suffix.lower() != ".json":
            destination = destination.with_suffix(".gpv.json")
        try:
            self.save_project(destination)
        except ProjectError as error:
            self._show_error(_("Enregistrement impossible"), error)

    def _choose_project_open(self) -> None:
        path = QFileDialog.getOpenFileName(
            self,
            _("Ouvrir un projet"),
            "",
            _("Projet GPX Tagged Video (*.gpv.json *.json)"),
        )[0]
        if not path:
            return
        try:
            self.open_project(path)
        except (ProjectError, OSError, ValueError, VideoProbeError, GpxParseError) as error:
            self._show_error(_("Ouverture du projet impossible"), error)

    def _refresh_range_list(self) -> None:
        self.range_list.blockSignals(True)
        self.range_list.clear()
        if self.range_editor is not None:
            for index, pair in enumerate(self.range_editor.ranges, start=1):
                video = f"{pair.video.start:.3f}–{pair.video.end:.3f} s"
                gpx_start = (
                    (pair.gpx.start - self.gpx_time_start).total_seconds()
                    if self.gpx_time_start is not None
                    else 0.0
                )
                gpx_end = (
                    (pair.gpx.end - self.gpx_time_start).total_seconds()
                    if self.gpx_time_start is not None
                    else 0.0
                )
                gpx = f"{gpx_start:.3f}–{gpx_end:.3f} s"
                mapping = self.range_editor.mapping_for_id(pair.id)
                item = QListWidgetItem(
                    _(
                        "{index}. Vidéo {video} ({video_duration:.3f} s) | "
                        "GPX {gpx} ({gpx_duration:.3f} s) | "
                        "Δ {difference:+.3f} s"
                    ).format(
                        index=index,
                        video=video,
                        video_duration=mapping.video_duration,
                        gpx=gpx,
                        gpx_duration=mapping.gpx_duration,
                        difference=mapping.duration_difference,
                    )
                )
                item.setToolTip(
                    _(
                        "Vidéo : {video} ({video_duration:.3f} s)\n"
                        "GPX écoulé : {gpx} ({gpx_duration:.3f} s)\n"
                        "Horodatages GPX : {gpx_start} – {gpx_end}\n"
                        "Écart GPX − vidéo : {difference:+.3f} s"
                    ).format(
                        video=video,
                        video_duration=mapping.video_duration,
                        gpx=gpx,
                        gpx_duration=mapping.gpx_duration,
                        gpx_start=_format_datetime(pair.gpx.start),
                        gpx_end=_format_datetime(pair.gpx.end),
                        difference=mapping.duration_difference,
                    )
                )
                item.setData(Qt.ItemDataRole.UserRole, pair.id)
                self.range_list.addItem(item)
        self.range_list.blockSignals(False)
        if self.range_pair is not None:
            for row, pair in enumerate(self.range_editor.ranges if self.range_editor else ()):
                if pair.id == self.range_pair.id:
                    self.range_list.setCurrentRow(row)
                    break
        self._refresh_range_buttons()
        self._refresh_timelines()

    def _refresh_range_buttons(self) -> None:
        count = self.range_list.count()
        row = self.range_list.currentRow()
        self.remove_range_button.setEnabled(row >= 0)
        self.move_up_button.setEnabled(row > 0)
        self.move_down_button.setEnabled(row >= 0 and row + 1 < count)
        self.undo_button.setEnabled(self.range_editor is not None and self.range_editor.can_undo)
        self.redo_button.setEnabled(self.range_editor is not None and self.range_editor.can_redo)
        has_ranges = self.range_editor is not None and bool(self.range_editor.ranges)
        export_available = has_ranges and self._export_thread is None
        self.export_button.setEnabled(export_available)
        self.export_gpx_button.setEnabled(export_available and self.gpx_document is not None)
        self.export_incyclist_xml_button.setEnabled(self._export_thread is None)

    def _new_range(self) -> None:
        previous_range = (
            self.range_editor.ranges[-1]
            if self.range_editor is not None and self.range_editor.ranges
            else None
        )
        self.range_pair = None
        self.range_list.clearSelection()
        self.range_list.setCurrentRow(-1)
        self.track_view.set_range_pair(None)
        self.summary_button.setEnabled(False)
        if previous_range is not None:
            video_duration = (
                self.video_metadata.duration_seconds if self.video_metadata is not None else None
            )
            if video_duration is None:
                video_duration = previous_range.video.end
            video_start = previous_range.video.end
            video_end = min(video_start + previous_range.video.duration, video_duration)
            self.video_start.setValue(video_start)
            self.video_end.setValue(video_end)
            if self.gpx_time_start is not None and self.gpx_time_end is not None:
                gpx_duration = (self.gpx_time_end - self.gpx_time_start).total_seconds()
                gpx_start = (previous_range.gpx.end - self.gpx_time_start).total_seconds()
                gpx_end = min(gpx_start + previous_range.gpx.duration, gpx_duration)
                self.gpx_start.setValue(gpx_start)
                self.gpx_end.setValue(gpx_end)
            self.status_label.setText(
                _(
                    "Nouvelle plage : début calé sur la fin de la précédente ; "
                    "durée précédente reprise dans les limites disponibles."
                )
            )
        else:
            self.status_label.setText(_("Nouvelle plage : définissez les bornes, puis associez."))
        self._update_track_marker(self.player.position())
        self._refresh_edit_preview()
        self._refresh_range_buttons()

    def _selected_range_id(self) -> str | None:
        item = self.range_list.currentItem()
        if item is None:
            return None
        value = item.data(Qt.ItemDataRole.UserRole)
        return value if isinstance(value, str) else None

    def _select_range_row(self, row: int) -> None:
        if row < 0 or self.range_editor is None:
            return
        if row >= len(self.range_editor.ranges):
            return
        pair = self.range_editor.ranges[row]
        self.range_pair = pair
        self.video_start.setValue(pair.video.start)
        self.video_end.setValue(pair.video.end)
        if self.gpx_time_start is not None:
            self.gpx_start.setValue((pair.gpx.start - self.gpx_time_start).total_seconds())
            self.gpx_end.setValue((pair.gpx.end - self.gpx_time_start).total_seconds())
        self.range_summary.setText(self._summary_text())
        self.summary_button.setEnabled(True)
        self.export_button.setEnabled(True)
        self.track_view.set_range_pair(pair)
        self._update_track_marker(self.player.position())
        self._refresh_range_buttons()
        self._refresh_edit_preview()

    def _remove_selected_range(self) -> None:
        range_id = self._selected_range_id()
        if range_id is None or self.range_editor is None:
            return
        self.range_editor.remove(range_id)
        self._unsaved_changes = True
        self.range_pair = None
        self.track_view.set_range_pair(None)
        self.range_summary.setText(_("Aucune plage sélectionnée."))
        self.summary_button.setEnabled(False)
        self.export_button.setEnabled(False)
        self._refresh_range_list()
        self._update_track_marker(self.player.position())
        self._refresh_edit_preview()
        self.status_label.setText(_("Plage supprimée."))

    def _move_selected_range(self, offset: int) -> None:
        range_id = self._selected_range_id()
        if range_id is None or self.range_editor is None:
            return
        ids = [pair.id for pair in self.range_editor.ranges]
        row = ids.index(range_id)
        target = row + offset
        if target < 0 or target >= len(ids):
            return
        ids[row], ids[target] = ids[target], ids[row]
        self.range_editor.reorder(ids)
        self._unsaved_changes = True
        self._refresh_range_list()
        self.range_list.setCurrentRow(target)
        self.status_label.setText(_("Ordre des plages modifié."))

    def _undo_range_change(self) -> None:
        if self.range_editor is not None and self.range_editor.undo():
            self._unsaved_changes = True
            self.range_pair = None
            self.track_view.set_range_pair(None)
            self._refresh_range_list()
            self._update_track_marker(self.player.position())
            self._refresh_edit_preview()
            self.status_label.setText(_("Modification annulée."))

    def _redo_range_change(self) -> None:
        if self.range_editor is not None and self.range_editor.redo():
            self._unsaved_changes = True
            self.range_pair = None
            self.track_view.set_range_pair(None)
            self._refresh_range_list()
            self._update_track_marker(self.player.position())
            self._refresh_edit_preview()
            self.status_label.setText(_("Modification rétablie."))

    def closeEvent(self, event) -> None:
        if self._export_thread is not None:
            QMessageBox.information(
                self,
                _("Export en cours"),
                _("Attendez la fin de l'export ou annulez-le avant de fermer l'application."),
            )
            event.ignore()
            return
        if (
            self.isVisible()
            and self._unsaved_changes
            and QGuiApplication.platformName() != "offscreen"
        ):
            answer = QMessageBox.question(
                self,
                _("Modifications non enregistrées"),
                _(
                    "Le montage contient des modifications non enregistrées.\n"
                    "Quitter l'application ?"
                ),
                QMessageBox.StandardButton.Save
                | QMessageBox.StandardButton.Discard
                | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel,
            )
            if answer == QMessageBox.StandardButton.Cancel:
                event.ignore()
                return
            if answer == QMessageBox.StandardButton.Save:
                self._choose_project_save()
                if self._unsaved_changes:
                    event.ignore()
                    return
        super().closeEvent(event)

    def _show_error(self, title: str, error: Exception) -> None:
        message = _(str(error))
        self.status_label.setText(message)
        QMessageBox.critical(self, title, message)


def _usable_time_bounds(document: GpxDocument) -> tuple[datetime | None, datetime | None]:
    points = document.points
    if len(points) < 2 or any(point.time is None for point in points):
        return None, None
    times = [point.time for point in points if point.time is not None]
    if any(current <= previous for previous, current in pairwise(times)):
        return None, None
    return times[0], times[-1]


def _format_seconds(value: float | None) -> str:
    if value is None:
        return "indisponible"
    return _format_milliseconds(round(value * 1000))


def _format_milliseconds(value: int) -> str:
    milliseconds = max(0, value)
    seconds, remainder = divmod(milliseconds, 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours:02}:{minutes:02}:{seconds:02}.{remainder:03}"
    return f"{minutes:02}:{seconds:02}.{remainder:03}"


def _format_dimensions(metadata: VideoMetadata) -> str:
    if metadata.width is None or metadata.height is None:
        return "indisponibles"
    return f"{metadata.width} × {metadata.height}"


def _format_frame_rate(metadata: VideoMetadata) -> str:
    rate = metadata.average_frame_rate or metadata.nominal_frame_rate
    if rate is None:
        return "indisponible"
    return f"{float(rate):.3f} i/s"


def _format_gpx_duration(document: GpxDocument) -> str:
    start, end = _usable_time_bounds(document)
    if start is None or end is None:
        return "indisponible"
    return _format_seconds((end - start).total_seconds())


def _format_datetime(value: datetime) -> str:
    return value.isoformat(timespec="seconds").replace("+00:00", "Z")


def _to_screen_world(
    x: float,
    y: float,
    center: QPointF,
    scale: float,
    screen_center: QPointF,
) -> tuple[float, float]:
    return (
        screen_center.x() + (x - center.x()) * scale,
        screen_center.y() + (y - center.y()) * scale,
    )
