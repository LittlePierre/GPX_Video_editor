from __future__ import annotations

from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPen
from PySide6.QtWidgets import QWidget

from gpx_video_editor.i18n import _


class RangeTimeline(QWidget):
    positionSelected = Signal(float)
    boundaryMoved = Signal(str, float)

    def __init__(self, source_name: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._source_name = source_name
        self._duration = 0.0
        self._position = 0.0
        self._ranges: tuple[tuple[str, float, float], ...] = ()
        self._selected_id: str | None = None
        self._draft: tuple[float, float] | None = None
        self._drag_boundary: str | None = None
        self.setMinimumHeight(72)
        self.setMaximumHeight(76)
        self.setMouseTracking(True)
        self.setToolTip(
            _(
                "Ligne de temps {source} graduée. "
                "Cliquez pour naviguer ; glissez les poignées D/F pour ajuster les bornes."
            ).format(source=source_name.lower())
        )

    def set_state(
        self,
        *,
        duration: float | None,
        position: float | None,
        ranges: tuple[tuple[str, float, float], ...],
        selected_id: str | None,
        draft: tuple[float, float] | None,
    ) -> None:
        self._duration = max(float(duration or 0.0), 0.0)
        self._position = min(max(float(position or 0.0), 0.0), self._duration)
        self._ranges = ranges
        self._selected_id = selected_id
        self._draft = draft
        self.setEnabled(self._duration > 0)
        self.update()

    def paintEvent(self, event) -> None:
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(self.palette().text().color())
        painter.drawText(
            8,
            14,
            _("Position courante : ") + _format_seconds(self._position),
        )
        if self._duration <= 0:
            return

        left, right = 12.0, max(float(self.width()) - 12.0, 13.0)
        axis_y = 32.0
        painter.setPen(QPen(QColor("#718096"), 1))
        painter.drawLine(QPointF(left, axis_y), QPointF(right, axis_y))
        for index in range(5):
            ratio = index / 4
            x = left + (right - left) * ratio
            painter.drawLine(QPointF(x, axis_y - 4), QPointF(x, axis_y + 5))
            if index in (0, 2, 4):
                label = _format_seconds(self._duration * ratio)
                painter.drawText(
                    int(x - 34),
                    68,
                    68,
                    14,
                    Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
                    label,
                )

        for index, (range_id, start, end) in enumerate(self._ranges, start=1):
            is_selected = range_id == self._selected_id
            color = QColor("#c05621" if is_selected else "#4a5568")
            x1, x2 = self._x_for_time(start), self._x_for_time(end)
            painter.setPen(QPen(color, 2 if is_selected else 1))
            painter.setBrush(color)
            painter.drawRect(x1, axis_y - 7, max(x2 - x1, 2.0), 14)
            painter.setPen(color)
            painter.drawText(int((x1 + x2) / 2 - 12), 22, str(index))

        if self._draft is not None:
            x1, x2 = (self._x_for_time(value) for value in self._draft)
            painter.setPen(QPen(QColor("#6b46c1"), 2, Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(x1, axis_y - 10, max(x2 - x1, 2.0), 20)
            for label, value in zip(("D", "F"), self._draft, strict=True):
                x = self._x_for_time(value)
                painter.setPen(QPen(QColor("#553c9a"), 2))
                painter.setBrush(QColor("#faf5ff"))
                painter.drawEllipse(QPointF(x, axis_y), 6, 6)
                painter.drawText(
                    int(x - 5),
                    52,
                    10,
                    12,
                    Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
                    label,
                )

        cursor_x = self._x_for_time(self._position)
        painter.setPen(QPen(QColor("#2b6cb0"), 2))
        painter.drawLine(QPointF(cursor_x, 17), QPointF(cursor_x, 47))
        painter.setBrush(QColor("#2b6cb0"))
        painter.drawEllipse(QPointF(cursor_x, axis_y), 3, 3)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            boundary = self._boundary_at(event.position())
            if boundary is not None:
                self._drag_boundary = boundary
                self.setCursor(Qt.CursorShape.SizeHorCursor)
                event.accept()
                return
            self.positionSelected.emit(self._time_for_x(event.position().x()))
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag_boundary is not None:
            self.boundaryMoved.emit(
                self._drag_boundary,
                self._time_for_x(event.position().x()),
            )
            event.accept()
            return
        if self._boundary_at(event.position()) is not None:
            self.setCursor(Qt.CursorShape.SizeHorCursor)
        else:
            self.unsetCursor()
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_boundary = None
            self.unsetCursor()
        super().mouseReleaseEvent(event)

    def _boundary_at(self, position: QPointF) -> str | None:
        if self._draft is None or abs(position.y() - 32.0) > 12:
            return None
        for boundary, value in zip(("start", "end"), self._draft, strict=True):
            if abs(self._x_for_time(value) - position.x()) <= 9:
                return boundary
        return None

    def _x_for_time(self, value: float) -> float:
        left, right = 12.0, max(float(self.width()) - 12.0, 13.0)
        return left + min(max(value / self._duration, 0.0), 1.0) * (right - left)

    def _time_for_x(self, x: float) -> float:
        left, right = 12.0, max(float(self.width()) - 12.0, 13.0)
        ratio = min(max((x - left) / (right - left), 0.0), 1.0)
        return ratio * self._duration


def _format_seconds(value: float) -> str:
    milliseconds = max(0, round(value * 1000))
    seconds, remainder = divmod(milliseconds, 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours:02}:{minutes:02}:{seconds:02}.{remainder:03}"
    return f"{minutes:02}:{seconds:02}.{remainder:03}"
