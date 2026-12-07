from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent, QPixmap

from gpx_video_editor.timeline import RangeTimeline


def mouse_event(
    event_type: QEvent.Type,
    position: QPointF,
    button: Qt.MouseButton,
    buttons: Qt.MouseButton,
) -> QMouseEvent:
    return QMouseEvent(
        event_type,
        position,
        position,
        position,
        button,
        buttons,
        Qt.KeyboardModifier.NoModifier,
    )


def test_timeline_click_seeks_and_drag_moves_an_independent_boundary(qapp):
    assert qapp is not None
    timeline = RangeTimeline("vidéo")
    timeline.resize(400, 76)
    timeline.set_state(
        duration=100,
        position=50,
        ranges=(("saved", 20, 80),),
        selected_id="saved",
        draft=(20, 80),
    )
    timeline.show()
    qapp.processEvents()
    timeline.render(QPixmap(timeline.size()))
    selected_positions = []
    moved_boundaries = []
    timeline.positionSelected.connect(selected_positions.append)
    timeline.boundaryMoved.connect(
        lambda boundary, value: moved_boundaries.append((boundary, value))
    )

    timeline.mousePressEvent(
        mouse_event(
            QEvent.Type.MouseButtonPress,
            QPointF(200, 55),
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton,
        )
    )
    assert selected_positions == [50]

    timeline.mousePressEvent(
        mouse_event(
            QEvent.Type.MouseButtonPress,
            QPointF(87.2, 32),
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton,
        )
    )
    timeline.mouseMoveEvent(
        mouse_event(
            QEvent.Type.MouseMove,
            QPointF(124.8, 32),
            Qt.MouseButton.NoButton,
            Qt.MouseButton.LeftButton,
        )
    )
    timeline.mouseReleaseEvent(
        mouse_event(
            QEvent.Type.MouseButtonRelease,
            QPointF(124.8, 32),
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.NoButton,
        )
    )

    assert moved_boundaries[-1][0] == "start"
    assert moved_boundaries[-1][1] == 30
