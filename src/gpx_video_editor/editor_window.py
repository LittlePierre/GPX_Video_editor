import math
from datetime import datetime, timedelta
from itertools import pairwise
from pathlib import Path

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import (
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSlider,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from gpx_video_editor.gpx_io import GpxDocument, GpxParseError, GpxPoint, parse_gpx
from gpx_video_editor.media_probe import VideoMetadata, VideoProbeError, probe_video
from gpx_video_editor.ranges import (
    GpxRange,
    RangeEditor,
    RangeError,
    RangeMapping,
    RangePair,
    VideoRange,
)
from gpx_video_editor.video_export import VideoExportError, export_video_range


class TrackView(QWidget):
    pointSelected = Signal(object)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(320, 240)
        self.setMouseTracking(True)
        self._document: GpxDocument | None = None
        self._current_time: datetime | None = None
        self._projected_points: list[tuple[float, float, GpxPoint]] = []

    def set_document(self, document: GpxDocument | None) -> None:
        self._document = document
        self._current_time = None
        self.update()

    def set_current_time(self, value: datetime | None) -> None:
        self._current_time = value
        self.update()

    def paintEvent(self, event) -> None:
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), self.palette().base())
        self._projected_points = []
        if self._document is None:
            painter.setPen(self.palette().text().color())
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Chargez une trace GPX")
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
                "Aucune coordonnée valide à afficher",
            )
            return

        reference_latitude = sum(point.latitude for point in coordinates) / len(coordinates)
        longitude_scale = max(abs(math.cos(math.radians(reference_latitude))), 1e-6)
        projected = [
            (point.longitude * longitude_scale, point.latitude, point) for point in coordinates
        ]
        min_x = min(point[0] for point in projected)
        max_x = max(point[0] for point in projected)
        min_y = min(point[1] for point in projected)
        max_y = max(point[1] for point in projected)

        bounds = self.rect().adjusted(16, 16, -16, -16)
        span_x = max(max_x - min_x, 1e-9)
        span_y = max(max_y - min_y, 1e-9)
        scale = min(bounds.width() / span_x, bounds.height() / span_y)
        center_x = (min_x + max_x) / 2
        center_y = (min_y + max_y) / 2

        def to_screen(x: float, y: float) -> tuple[float, float]:
            return (
                bounds.center().x() + (x - center_x) * scale,
                bounds.center().y() - (y - center_y) * scale,
            )

        self._projected_points = [(*to_screen(x, y), point) for x, y, point in projected]
        coordinate_lookup = {id(point): (x, y) for x, y, point in self._projected_points}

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

        first = self._projected_points[0]
        last = self._projected_points[-1]
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#2b6cb0"))
        painter.drawEllipse(int(first[0]) - 4, int(first[1]) - 4, 8, 8)
        painter.setBrush(QColor("#c53030"))
        painter.drawEllipse(int(last[0]) - 4, int(last[1]) - 4, 8, 8)

        if self._current_time is not None:
            timed_points = [
                (abs((point.time - self._current_time).total_seconds()), x, y)
                for x, y, point in self._projected_points
                if point.time is not None
            ]
            if timed_points:
                _, x, y = min(timed_points)
                painter.setPen(QPen(QColor("#1a202c"), 2))
                painter.setBrush(QColor("#f6e05e"))
                painter.drawEllipse(int(x) - 6, int(y) - 6, 12, 12)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._projected_points:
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


class EditorWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("GPX Tagged Video")
        self.resize(1120, 760)

        self.video_metadata: VideoMetadata | None = None
        self.gpx_document: GpxDocument | None = None
        self.range_editor: RangeEditor | None = None
        self.range_pair: RangePair | None = None
        self.gpx_time_start: datetime | None = None
        self.gpx_time_end: datetime | None = None

        self.player = QMediaPlayer(self)
        self.audio_output = QAudioOutput(self)
        self.player.setAudioOutput(self.audio_output)
        self.video_widget = QVideoWidget(self)
        self.player.setVideoOutput(self.video_widget)

        self.video_path_label = QLabel("Vidéo : non chargée")
        self.gpx_path_label = QLabel("GPX : non chargé")
        self.video_metadata_label = QLabel("Durée : — | Dimensions : — | Fréquence : —")
        self.gpx_metadata_label = QLabel("Points : — | Durée : —")
        self.status_label = QLabel("Chargez une vidéo MP4 et une trace GPX.")
        self.warnings = QTextEdit()
        self.warnings.setReadOnly(True)
        self.warnings.setMaximumHeight(90)
        self.warnings.setPlaceholderText("Les avertissements de fichiers apparaîtront ici.")
        self.track_view = TrackView()

        self.play_button = QPushButton("Lire")
        self.position_slider = QSlider(Qt.Orientation.Horizontal)
        self.position_label = QLabel("00:00.000 / 00:00.000")

        self.video_start = self._time_spin_box()
        self.video_end = self._time_spin_box()
        self.gpx_start = self._time_spin_box()
        self.gpx_end = self._time_spin_box()
        self.associate_button = QPushButton("Associer les plages")
        self.summary_button = QPushButton("Récapitulatif")
        self.export_button = QPushButton("Exporter la vidéo MP4")
        self.range_summary = QLabel("Aucune plage associée.")
        self.summary_button.setEnabled(False)
        self.export_button.setEnabled(False)
        self.associate_button.setEnabled(False)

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
        file_row = QHBoxLayout()
        self.open_video_button = QPushButton("Ouvrir une vidéo MP4…")
        self.open_gpx_button = QPushButton("Ouvrir une trace GPX…")
        file_row.addWidget(self.open_video_button)
        file_row.addWidget(self.open_gpx_button)
        root.addLayout(file_row)

        media_row = QHBoxLayout()
        video_column = QVBoxLayout()
        video_column.addWidget(self.video_widget, 1)
        player_controls = QHBoxLayout()
        player_controls.addWidget(self.play_button)
        player_controls.addWidget(self.position_slider, 1)
        player_controls.addWidget(self.position_label)
        video_column.addLayout(player_controls)
        video_column.addWidget(self.video_path_label)
        video_column.addWidget(self.video_metadata_label)

        track_column = QVBoxLayout()
        track_column.addWidget(QLabel("Trace GPX (affichage local, sans fond de carte)"))
        track_column.addWidget(self.track_view, 1)
        track_column.addWidget(self.gpx_path_label)
        track_column.addWidget(self.gpx_metadata_label)
        media_row.addLayout(video_column, 3)
        media_row.addLayout(track_column, 2)
        root.addLayout(media_row, 1)

        range_layout = QFormLayout()
        range_layout.addRow("Début vidéo (secondes)", self.video_start)
        range_layout.addRow("Fin vidéo (secondes)", self.video_end)
        range_layout.addRow("Début GPX depuis le premier point", self.gpx_start)
        range_layout.addRow("Fin GPX depuis le premier point", self.gpx_end)
        root.addLayout(range_layout)

        action_row = QHBoxLayout()
        action_row.addWidget(self.associate_button)
        action_row.addWidget(self.summary_button)
        action_row.addWidget(self.export_button)
        action_row.addWidget(self.range_summary, 1)
        root.addLayout(action_row)
        root.addWidget(self.status_label)
        root.addWidget(self.warnings)
        self.setCentralWidget(central)

    def _connect_signals(self) -> None:
        self.open_video_button.clicked.connect(self._choose_video)
        self.open_gpx_button.clicked.connect(self._choose_gpx)
        self.play_button.clicked.connect(self._toggle_playback)
        self.associate_button.clicked.connect(self._associate_from_controls)
        self.summary_button.clicked.connect(self._show_summary)
        self.export_button.clicked.connect(self._choose_export_destination)
        self.position_slider.sliderMoved.connect(self.player.setPosition)
        self.player.positionChanged.connect(self._position_changed)
        self.player.durationChanged.connect(self._player_duration_changed)
        self.player.playbackStateChanged.connect(self._playback_state_changed)
        self.player.errorOccurred.connect(self._media_error)
        self.track_view.pointSelected.connect(self._select_gpx_time)

    def load_video(self, path: str | Path) -> VideoMetadata:
        source = Path(path).expanduser()
        if source.suffix.lower() != ".mp4":
            raise ValueError("Choisissez un fichier vidéo MP4.")
        metadata = probe_video(source)
        self.video_metadata = metadata
        self.video_path_label.setText(f"Vidéo : {metadata.path}")
        self.video_metadata_label.setText(
            "Durée : "
            f"{_format_seconds(metadata.duration_seconds)} | "
            f"Dimensions : {_format_dimensions(metadata)} | "
            f"Fréquence : {_format_frame_rate(metadata)}"
        )
        self.player.setSource(QUrl.fromLocalFile(str(metadata.path)))
        self.position_slider.setValue(0)
        self.position_label.setText(f"00:00.000 / {_format_seconds(metadata.duration_seconds)}")
        self._set_warnings("Vidéo", metadata.warnings)
        self.status_label.setText("Vidéo chargée.")
        self._refresh_range_controls()
        return metadata

    def load_gpx(self, path: str | Path) -> GpxDocument:
        document = parse_gpx(path)
        self.gpx_document = document
        self.track_view.set_document(document)
        self.gpx_path_label.setText(f"GPX : {document.path}")
        self.gpx_metadata_label.setText(
            f"Points : {len(document.points)} | Durée : {_format_gpx_duration(document)}"
        )
        self.gpx_time_start, self.gpx_time_end = _usable_time_bounds(document)
        warnings = list(document.warnings)
        if self.gpx_time_start is None:
            warnings.append(
                "La sélection GPX est désactivée : il faut au moins deux points "
                "horodatés dans un ordre strictement croissant."
            )
        self._set_warnings("GPX", tuple(warnings))
        self.status_label.setText("Trace GPX chargée.")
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
        self.range_summary.setText(self._summary_text())
        self.summary_button.setEnabled(True)
        self.export_button.setEnabled(True)
        self._update_track_marker(self.player.position())
        self.status_label.setText("Plages associées.")
        return self.range_pair

    def mapping_for_current_range(self) -> RangeMapping:
        if self.range_editor is None or self.range_pair is None:
            raise RangeError("Aucune plage associée n'est disponible.")
        return self.range_editor.mapping_for_id(self.range_pair.id)

    def video_time_for_gpx(self, value: datetime) -> float:
        return self.mapping_for_current_range().gpx_to_video(value)

    def gpx_time_for_video(self, value: float) -> datetime:
        return self.mapping_for_current_range().video_to_gpx(value)

    def summary_text(self) -> str:
        if self.range_pair is None or self.video_metadata is None:
            raise RangeError("Associez une plage vidéo et une plage GPX avant le récapitulatif.")
        mapping = self.mapping_for_current_range()
        return (
            f"Vidéo source : {self.video_metadata.path}\n"
            f"Trace source : {self.gpx_document.path if self.gpx_document else '—'}\n"
            f"Plage vidéo : {self.range_pair.video.start:.3f}–"
            f"{self.range_pair.video.end:.3f} s "
            f"({mapping.video_duration:.3f} s)\n"
            f"Plage GPX : {_format_datetime(self.range_pair.gpx.start)} – "
            f"{_format_datetime(self.range_pair.gpx.end)} "
            f"({mapping.gpx_duration:.3f} s)\n"
            f"Écart GPX − vidéo : {mapping.duration_difference:+.3f} s\n"
            "La première sortie est un MP4 réencodé en H.264 ; "
            f"la tolérance de durée est ±0,50 s."
        )

    def export_to(self, destination: str | Path, *, overwrite: bool = False) -> VideoMetadata:
        if self.range_pair is None or self.video_metadata is None:
            raise RangeError("Associez une plage avant l'export.")
        result = export_video_range(
            self.video_metadata.path,
            destination,
            start_seconds=self.range_pair.video.start,
            end_seconds=self.range_pair.video.end,
            overwrite=overwrite,
        )
        self.status_label.setText(f"Export MP4 vérifié : {result.path}")
        return result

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
        if can_select_video and can_select_gpx:
            self.range_editor = RangeEditor(
                video_duration=self.video_metadata.duration_seconds,
                gpx_start=self.gpx_time_start,
                gpx_end=self.gpx_time_end,
            )
            self.range_pair = None
            self.range_summary.setText("Aucune plage associée.")
            self.associate_button.setEnabled(True)
            self.summary_button.setEnabled(False)
            self.export_button.setEnabled(False)
        else:
            self.range_editor = None
            self.range_pair = None
            self.associate_button.setEnabled(False)
            self.summary_button.setEnabled(False)
            self.export_button.setEnabled(False)

    def _selected_video_range(self) -> VideoRange:
        return VideoRange(self.video_start.value(), self.video_end.value())

    def _summary_text(self) -> str:
        mapping = self.mapping_for_current_range()
        return (
            f"Vidéo {mapping.video_duration:.3f} s · "
            f"GPX {mapping.gpx_duration:.3f} s · "
            f"écart {mapping.duration_difference:+.3f} s"
        )

    def _set_warnings(self, source: str, warnings: tuple[str, ...]) -> None:
        current = self.warnings.toPlainText().splitlines()
        current = [line for line in current if not line.startswith(("Vidéo :", "GPX :"))]
        if warnings:
            current.extend([f"{source} : {warning}" for warning in warnings])
        self.warnings.setPlainText("\n".join(current))

    def _position_changed(self, position: int) -> None:
        self.position_slider.setValue(position)
        duration = self.player.duration()
        self.position_label.setText(
            f"{_format_milliseconds(position)} / {_format_milliseconds(duration)}"
        )
        self._update_track_marker(position)

    def _player_duration_changed(self, duration: int) -> None:
        self.position_slider.setRange(0, max(0, duration))

    def _update_track_marker(self, position_milliseconds: int) -> None:
        if self.range_pair is None:
            self.track_view.set_current_time(None)
            return
        video_time = position_milliseconds / 1000
        if self.range_pair.video.start <= video_time <= self.range_pair.video.end:
            self.track_view.set_current_time(self.gpx_time_for_video(video_time))
        else:
            self.track_view.set_current_time(None)

    def _select_gpx_time(self, value: datetime) -> None:
        if self.range_pair is None:
            self.status_label.setText("Associez une plage avant de naviguer depuis la trace.")
            return
        try:
            video_time = self.video_time_for_gpx(value)
        except RangeError as error:
            self.status_label.setText(str(error))
            return
        self.player.setPosition(round(video_time * 1000))

    def _toggle_playback(self) -> None:
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
        else:
            self.player.play()

    def _playback_state_changed(self, state: QMediaPlayer.PlaybackState) -> None:
        self.play_button.setText(
            "Pause" if state == QMediaPlayer.PlaybackState.PlayingState else "Lire"
        )

    def _media_error(self, error, error_string: str) -> None:
        del error
        if error_string:
            self.status_label.setText(f"Erreur de lecture : {error_string}")

    def _choose_video(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Ouvrir une vidéo",
            "",
            "Vidéos MP4 (*.mp4);;Tous les fichiers (*)",
        )
        if not path:
            return
        try:
            self.load_video(path)
        except (OSError, ValueError, VideoProbeError) as error:
            self._show_error("Chargement de la vidéo impossible", error)

    def _choose_gpx(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Ouvrir une trace GPX",
            "",
            "Traces GPX (*.gpx);;Tous les fichiers (*)",
        )
        if not path:
            return
        try:
            self.load_gpx(path)
        except (OSError, GpxParseError) as error:
            self._show_error("Chargement du GPX impossible", error)

    def _associate_from_controls(self) -> None:
        try:
            self.associate_range()
        except RangeError as error:
            self.status_label.setText(str(error))
            QMessageBox.warning(self, "Plage invalide", str(error))

    def _show_summary(self) -> None:
        try:
            text = self.summary_text()
        except RangeError as error:
            self._show_error("Récapitulatif indisponible", error)
            return
        QMessageBox.information(self, "Récapitulatif de la plage", text)

    def _choose_export_destination(self) -> None:
        if self.range_pair is None:
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Exporter la plage vidéo",
            "video_exportee.mp4",
            "Vidéo MP4 (*.mp4)",
        )
        if not path:
            return
        destination = Path(path)
        if destination.suffix.lower() != ".mp4":
            destination = destination.with_suffix(".mp4")
        overwrite = False
        if destination.exists():
            answer = QMessageBox.question(
                self,
                "Remplacer le fichier ?",
                f"Le fichier existe déjà :\n{destination}\n\nVoulez-vous le remplacer ?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
            overwrite = True
        try:
            result = self.export_to(destination, overwrite=overwrite)
        except (FileNotFoundError, FileExistsError, RangeError, VideoExportError) as error:
            self._show_error("Export impossible", error)
            return
        QMessageBox.information(
            self,
            "Export terminé",
            f"Vidéo exportée et vérifiée :\n{result.path}\n"
            f"Durée mesurée : {_format_seconds(result.duration_seconds)}",
        )

    def _show_error(self, title: str, error: Exception) -> None:
        self.status_label.setText(str(error))
        QMessageBox.critical(self, title, str(error))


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
