import logging
import os
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import Mock

import pytest
from PySide6.QtCore import (
    QEvent,
    QEventLoop,
    QPoint,
    QPointF,
    QRectF,
    Qt,
    QTimer,
    qInstallMessageHandler,
    qWarning,
)
from PySide6.QtGui import QMouseEvent, QPixmap, QWheelEvent
from PySide6.QtMultimedia import QMediaPlayer
from PySide6.QtWidgets import QMessageBox

from gpx_video_editor import __version__
from gpx_video_editor.app import configure_logging, create_main_window
from gpx_video_editor.editor_window import _configure_video_backend
from gpx_video_editor.gpx_io import parse_gpx
from gpx_video_editor.incyclist_xml import IncyclistXmlResult
from gpx_video_editor.media_probe import probe_video
from gpx_video_editor.project_io import ProjectError


def create_video(path: Path) -> Path:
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


def create_gpx(path: Path) -> Path:
    start = datetime(2025, 1, 1, tzinfo=UTC)
    points = "\n".join(
        f'<trkpt lat="45.{index:06d}" lon="6.{index:06d}">'
        f"<time>{(start + timedelta(milliseconds=index * 500)).isoformat()}</time>"
        "</trkpt>"
        for index in range(5)
    )
    path.write_text(
        f"<gpx><trk><trkseg>{points}</trkseg></trk></gpx>",
        encoding="utf-8",
    )
    return path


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


def test_package_imports():
    assert __version__ == "0.1.0"


def test_minimal_window_can_be_created(qapp):
    assert qapp is not None
    window = create_main_window()
    assert window.windowTitle() == "GPX Tagged Video"
    assert not window.preserve_source_settings.isChecked()
    language_menu = next(
        action.menu() for action in window.menuBar().actions() if action.text() == "Language"
    )
    assert [action.text() for action in language_menu.actions()] == [
        "English",
        "Français",
        "Español",
        "Deutsch",
    ]
    assert language_menu.actions()[0].isChecked()
    window.close()


def test_playback_speed_controls_cycle_and_reverse_can_be_paused(qapp):
    assert qapp is not None
    window = create_main_window()
    player = Mock()
    player.playbackState.return_value = QMediaPlayer.PlaybackState.PausedState
    player.duration.return_value = 2000
    window.player = player

    for speed in (2, 4, 8, 1):
        window.fast_forward_button.click()
        assert player.setPlaybackRate.call_args.args == (float(speed),)

    window.fast_forward_button.click()
    window.play_button.click()
    assert player.setPlaybackRate.call_args.args == (1.0,)

    window.reverse_playback_button.click()
    assert window._reverse_timer.isActive()
    assert window.reverse_playback_button.isChecked()
    window._target_video_position_milliseconds = 1000
    window.seek_video = Mock(
        side_effect=lambda seconds: setattr(
            window, "_target_video_position_milliseconds", round(seconds * 1000)
        )
    )
    window._step_reverse_playback()
    first_reverse_position = 1000 - window._reverse_timer.interval()
    assert window.seek_video.call_args.args[0] == pytest.approx(first_reverse_position / 1000)
    assert window._reverse_seek_pending
    assert not window._reverse_timer.isActive()
    window._position_changed(first_reverse_position)
    assert not window._reverse_seek_pending
    assert window._reverse_timer.isActive()
    for speed in (2, 4, 8, 1):
        window.fast_rewind_button.click()
        assert window._reverse_speed == speed

    window.seek_video.reset_mock()
    window._target_video_position_milliseconds = 1000
    window.fast_rewind_button.click()
    window._step_reverse_playback()
    assert window.seek_video.call_args.args[0] == pytest.approx(
        (1000 - window._reverse_timer.interval() * 2) / 1000
    )
    assert window._reverse_seek_pending
    window._position_changed(1000 - window._reverse_timer.interval() * 2)

    play_calls = player.play.call_count
    window.play_button.click()
    assert not window._reverse_timer.isActive()
    assert not window.reverse_playback_button.isChecked()
    assert player.play.call_count == play_calls

    window.fast_rewind_button.click()
    window._target_video_position_milliseconds = 0
    window._step_reverse_playback()
    assert not window._reverse_timer.isActive()
    assert not window.reverse_playback_button.isChecked()
    window.close()


def test_incyclist_xml_prompts_for_default_title_and_country_consent(qapp, tmp_path, monkeypatch):
    assert qapp is not None
    video_path = tmp_path / "sortie par défaut.mp4"
    gpx_path = tmp_path / "trace.gpx"
    destination = tmp_path / "sortie.xml"
    window = create_main_window()
    open_dialog = Mock(side_effect=[(str(video_path), ""), (str(gpx_path), "")])
    save_dialog = Mock(return_value=(str(destination), ""))
    title_dialog = Mock(return_value=(video_path.stem, True))
    question_dialog = Mock(return_value=QMessageBox.StandardButton.Yes)
    monkeypatch.setattr("gpx_video_editor.editor_window.QFileDialog.getOpenFileName", open_dialog)
    monkeypatch.setattr("gpx_video_editor.editor_window.QFileDialog.getSaveFileName", save_dialog)
    monkeypatch.setattr("gpx_video_editor.editor_window.QInputDialog.getText", title_dialog)
    monkeypatch.setattr("gpx_video_editor.editor_window.QMessageBox.question", question_dialog)
    monkeypatch.setattr("gpx_video_editor.editor_window.QMessageBox.information", Mock())
    result = IncyclistXmlResult(
        destination,
        video_path,
        gpx_path,
        frame_rate=30,
        frame_count=1,
        identifier="efa11fe6-d218-4b30-b142-56983c724356",
    )
    export_mock = Mock(return_value=result)
    monkeypatch.setattr(window, "export_incyclist_xml_to", export_mock)

    window._choose_incyclist_xml_inputs()

    assert title_dialog.call_args.kwargs["text"] == "sortie par défaut"
    assert "Nominatim/OpenStreetMap" in question_dialog.call_args.args[2]
    export_mock.assert_called_once_with(
        str(video_path),
        str(gpx_path),
        destination,
        overwrite=False,
        title="sortie par défaut",
    )
    window.close()


def test_logging_is_saved_to_file_and_console_only_shows_errors(tmp_path, capsys):
    root_logger = logging.getLogger()
    original_handlers = set(root_logger.handlers)
    original_level = root_logger.level
    original_qt_handler = qInstallMessageHandler(None)
    try:
        log_path = configure_logging(tmp_path)
        logging.getLogger("gpx_video_editor.test").info("info visible in console")
        qWarning("Qt warning saved to file")
        logging.getLogger("gpx_video_editor.test").error("console error")
        for handler in root_logger.handlers:
            handler.flush()

        console = capsys.readouterr()
        log_contents = log_path.read_text(encoding="utf-8")
        assert "console error" in console.err
        assert "info visible in console" in console.err
        assert "Qt warning saved to file" in console.err
        assert "info visible in console" in log_contents
        assert "Qt warning saved to file" in log_contents
        assert "console error" in log_contents
    finally:
        qInstallMessageHandler(original_qt_handler)
        for handler in set(root_logger.handlers) - original_handlers:
            root_logger.removeHandler(handler)
            handler.close()
        root_logger.setLevel(original_level)


def test_linux_video_backend_disables_hardware_decoding_unless_configured(monkeypatch):
    monkeypatch.setattr("gpx_video_editor.editor_window.sys.platform", "linux")
    monkeypatch.delenv("QT_FFMPEG_DECODING_HW_DEVICE_TYPES", raising=False)

    _configure_video_backend()

    assert os.environ["QT_FFMPEG_DECODING_HW_DEVICE_TYPES"] == ","

    monkeypatch.setenv("QT_FFMPEG_DECODING_HW_DEVICE_TYPES", "vaapi")
    _configure_video_backend()

    assert os.environ["QT_FFMPEG_DECODING_HW_DEVICE_TYPES"] == "vaapi"


def test_media_errors_are_logged_with_context(qapp, caplog):
    assert qapp is not None
    window = create_main_window()

    with caplog.at_level(logging.ERROR, logger="gpx_video_editor.editor_window"):
        window._media_error(QMediaPlayer.Error.FormatError, "decoding failed")

    assert "Qt Multimedia error" in caplog.text
    assert "decoding failed" in caplog.text
    assert "Playback error: decoding failed" == window.status_label.text()
    window.close()


def test_loads_media_associates_range_and_maps_both_directions(qapp, tmp_path):
    assert qapp is not None
    video_path = create_video(tmp_path / "sortie vidéo.mp4")
    gpx_path = create_gpx(tmp_path / "trace.gpx")
    window = create_main_window()

    video = window.load_video(video_path)
    gpx = window.load_gpx(gpx_path)
    window.video_start.setValue(0.2)
    window.video_end.setValue(1.2)
    window.gpx_start.setValue(0.2)
    window.gpx_end.setValue(1.2)
    pair = window.associate_range()

    assert video.path == video_path.resolve()
    assert gpx.path == gpx_path.resolve()
    assert window.track_view._document == gpx
    assert window.associate_button.isEnabled()
    assert window.range_pair == pair
    assert window.mapping_for_current_range().video_duration == pytest.approx(1.0)
    assert window.gpx_time_for_video(0.7) == pair.gpx.start + timedelta(seconds=0.5)
    assert window.video_time_for_gpx(pair.gpx.start + timedelta(seconds=0.5)) == pytest.approx(0.7)
    assert "GPX − video difference" in window.summary_text()
    window.close()


def test_video_export_runs_in_background_and_publishes_verified_output(qapp, tmp_path, monkeypatch):
    video_path = create_video(tmp_path / "export-en-arrière-plan.mp4")
    gpx_path = create_gpx(tmp_path / "export-en-arrière-plan.gpx")
    window = create_main_window()
    window.load_video(video_path)
    window.load_gpx(gpx_path)
    window.video_start.setValue(0.2)
    window.video_end.setValue(1.2)
    window.gpx_start.setValue(0.2)
    window.gpx_end.setValue(1.2)
    window.associate_range()
    monkeypatch.setattr(
        "gpx_video_editor.editor_window.QMessageBox.information",
        lambda *_args, **_kwargs: None,
    )
    destination = tmp_path / "export-asynchrone.mp4"

    window._start_video_export(destination, overwrite=False)

    assert not window.export_button.isEnabled()
    loop = QEventLoop()

    def finish_when_done():
        if window._export_thread is None:
            loop.quit()
        else:
            QTimer.singleShot(10, finish_when_done)

    QTimer.singleShot(0, finish_when_done)
    QTimer.singleShot(10_000, loop.quit)
    loop.exec()
    qapp.processEvents()

    assert window._export_thread is None
    assert destination.is_file()
    assert probe_video(destination).codec_name == "h264"
    assert "Verified MP4 export" in window.status_label.text()
    window.close()


def test_navigation_can_seek_and_step_by_frame(qapp, tmp_path):
    assert qapp is not None
    video_path = create_video(tmp_path / "navigation.mp4")
    gpx_path = create_gpx(tmp_path / "navigation.gpx")
    window = create_main_window()

    window.load_video(video_path)
    window.load_gpx(gpx_path)
    window.video_start.setValue(0.2)
    window.video_end.setValue(1.2)
    window.gpx_start.setValue(0.2)
    window.gpx_end.setValue(1.2)
    pair = window.associate_range()

    assert window.seek_video(0.2) == pytest.approx(0.2)
    assert window.seek_video(-1) == pytest.approx(0.0)
    assert window.seek_video(99) <= window.video_metadata.duration_seconds
    assert window.seek_gpx(pair.gpx.start) == pytest.approx(0.2)
    assert window._target_video_position_milliseconds == 200

    frame_step = window.step_video_frame(1)
    assert frame_step == pytest.approx(0.3)
    assert window.step_video_frame(-1) == pytest.approx(0.2)
    window.close()


def test_full_trace_marker_is_available_before_associating_a_range(qapp, tmp_path):
    video_path = create_video(tmp_path / "aperçu-complet.mp4")
    gpx_path = create_gpx(tmp_path / "aperçu-complet.gpx")
    window = create_main_window()
    window.load_video(video_path)
    document = window.load_gpx(gpx_path)
    qapp.processEvents()

    assert window.range_pair is None
    assert window.track_view._current_time == document.points[0].time
    window.seek_video(0.5)
    assert window.track_view._current_time == document.points[0].time + timedelta(seconds=0.5)
    window._position_changed(0)
    assert window.track_view._current_time == document.points[0].time + timedelta(seconds=0.5)
    window._select_gpx_time(document.points[3].time)
    assert window._target_video_position_milliseconds == 1500
    window.close()


def test_selected_range_falls_back_to_global_preview_outside_its_bounds(qapp, tmp_path):
    assert qapp is not None
    video_path = create_video(tmp_path / "aperçu-hors-plage.mp4")
    gpx_path = create_gpx(tmp_path / "aperçu-hors-plage.gpx")
    window = create_main_window()
    document = window.load_gpx(gpx_path)
    window.load_video(video_path)
    window.video_start.setValue(0.25)
    window.video_end.setValue(0.75)
    window.gpx_start.setValue(0.5)
    window.gpx_end.setValue(1.5)
    pair = window.associate_range()

    window.seek_video(1.5)

    assert window.track_view._current_time == document.points[0].time + timedelta(seconds=1.5)
    assert window.track_view._global_preview
    assert "full preview" in window.mapping_context_label.text().lower()
    assert window.mapping_for_navigation().pair.id == "full-preview"

    window.gpx_timeline.positionSelected.emit(1.8)
    assert window._target_video_position_milliseconds == 1800
    assert window.track_view._global_preview

    window.seek_video(0.5)
    assert window.track_view._current_time == document.points[0].time + timedelta(seconds=1.0)
    assert not window.track_view._global_preview
    assert window.mapping_for_navigation().pair.id == pair.id
    window.close()


def test_source_mark_buttons_only_set_their_own_media_boundary(qapp, tmp_path):
    assert qapp is not None
    video_path = create_video(tmp_path / "repères.mp4")
    gpx_path = create_gpx(tmp_path / "repères.gpx")
    window = create_main_window()
    window.load_video(video_path)
    window.load_gpx(gpx_path)
    window.gpx_start.setValue(0.2)

    window.seek_video(1.2)
    window.set_video_start_button.click()

    assert window.video_start.value() == pytest.approx(1.2)
    assert window.gpx_start.value() == pytest.approx(0.2)

    window.seek_video(1.5)
    window.set_gpx_end_button.click()

    assert window.gpx_end.value() == pytest.approx(1.5)
    assert window._target_video_position_milliseconds == 1500
    window.close()


def test_go_to_marker_buttons_seek_to_video_and_gpx_boundaries(qapp, tmp_path):
    assert qapp is not None
    video_path = create_video(tmp_path / "navigation.mp4")
    gpx_path = create_gpx(tmp_path / "navigation.gpx")
    window = create_main_window()
    document = window.load_gpx(gpx_path)
    window.load_video(video_path)
    window.video_start.setValue(0.2)
    window.video_end.setValue(1.2)
    window.gpx_start.setValue(0.5)
    window.gpx_end.setValue(1.5)
    window.associate_range()
    window.seek_video(0.5)

    window.go_to_video_start_button.click()
    assert window._target_video_position_milliseconds == 200
    window.go_to_video_end_button.click()
    assert window._target_video_position_milliseconds == 1200
    window.go_to_gpx_start_button.click()
    assert window._target_video_position_milliseconds == 200
    assert window.track_view._current_time == document.points[1].time
    window.go_to_gpx_end_button.click()
    assert window._target_video_position_milliseconds == 1200
    assert window.track_view._current_time == document.points[3].time
    window.close()


def test_invalid_edit_keeps_draft_visible_and_disables_saving(qapp, tmp_path):
    assert qapp is not None
    video_path = create_video(tmp_path / "édition.mp4")
    gpx_path = create_gpx(tmp_path / "édition.gpx")
    window = create_main_window()
    window.load_video(video_path)
    window.load_gpx(gpx_path)
    window.video_start.setValue(0.2)
    window.video_end.setValue(1.2)
    window.gpx_start.setValue(0.2)
    window.gpx_end.setValue(1.2)
    pair = window.associate_range()
    window.range_list.setCurrentRow(0)

    window.video_start.setValue(1.5)

    assert window.range_pair == pair
    assert window.video_start.value() == 1.5
    assert not window.associate_button.isEnabled()
    assert "Invalid boundaries" in window.association_validation_label.text()
    assert window.range_editor.ranges[0] == pair
    window.close()


def test_duration_match_preserves_gpx_start_until_association_is_saved(qapp, tmp_path):
    assert qapp is not None
    window = create_main_window()
    window.load_video(create_video(tmp_path / "alignement.mp4"))
    window.load_gpx(create_gpx(tmp_path / "alignement.gpx"))
    window.video_start.setValue(0.25)
    window.video_end.setValue(0.95)
    window.gpx_start.setValue(0.8)
    window.gpx_end.setValue(1.8)

    window.match_duration_button.click()

    assert window.gpx_start.value() == pytest.approx(0.8)
    assert window.gpx_end.value() == pytest.approx(1.5)
    assert window.range_editor.ranges == ()

    pair = window.associate_range()
    assert pair.video.duration == pytest.approx(pair.gpx.duration)
    window.close()


def test_duration_match_reports_insufficient_gpx_without_clamping_the_draft(qapp, tmp_path):
    assert qapp is not None
    window = create_main_window()
    window.load_video(create_video(tmp_path / "alignement-limite.mp4"))
    window.load_gpx(create_gpx(tmp_path / "alignement-limite.gpx"))
    window.video_start.setValue(0.25)
    window.video_end.setValue(0.95)
    window.gpx_start.setValue(1.8)
    window.gpx_end.setValue(1.9)

    window.match_duration_button.click()

    assert window.gpx_start.value() == pytest.approx(1.8)
    assert window.gpx_end.value() == pytest.approx(1.9)
    assert "Cannot match durations" in window.association_validation_label.text()
    assert "No boundaries were changed" in window.association_validation_label.text()
    window.close()


def test_track_marker_can_be_dragged_to_seek_video(qapp, tmp_path):
    video_path = create_video(tmp_path / "marqueur.mp4")
    gpx_path = create_gpx(tmp_path / "marqueur.gpx")
    window = create_main_window()
    window.resize(1100, 750)
    window.show()
    window.load_video(video_path)
    window.load_gpx(gpx_path)
    window.video_start.setValue(0.2)
    window.video_end.setValue(1.2)
    window.gpx_start.setValue(0.2)
    window.gpx_end.setValue(1.2)
    pair = window.associate_range()
    window.seek_gpx(pair.gpx.start + timedelta(seconds=0.25))
    qapp.processEvents()

    view = window.track_view
    marker = view._position_for_time(pair.gpx.start + timedelta(seconds=0.25))
    target = next(
        (x, y)
        for x, y, point in view._projected_points
        if point.time == pair.gpx.start + timedelta(seconds=0.8)
    )
    assert marker is not None
    press = mouse_event(
        QEvent.Type.MouseButtonPress,
        QPointF(*marker),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
    )
    move = mouse_event(
        QEvent.Type.MouseMove,
        QPointF(*target),
        Qt.MouseButton.NoButton,
        Qt.MouseButton.LeftButton,
    )
    release = mouse_event(
        QEvent.Type.MouseButtonRelease,
        QPointF(*target),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.NoButton,
    )
    view.mousePressEvent(press)
    view.mouseMoveEvent(move)
    view.mouseReleaseEvent(release)

    assert window._target_video_position_milliseconds == 1000
    assert view._current_time == pair.gpx.start + timedelta(seconds=0.8)
    window.close()


def test_track_view_supports_zoom_and_pan_and_osm_is_opt_in(qapp):
    assert qapp is not None
    window = create_main_window()
    view = window.track_view
    assert not window.basemap_checkbox.isChecked()
    assert not view._tiles_enabled
    assert "ODbL" in window.map_attribution.text()

    view._view_center = QPointF(100, 100)
    view._view_scale = 10
    wheel = QWheelEvent(
        QPointF(200, 150),
        QPointF(200, 150),
        QPoint(),
        QPoint(0, 120),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.ScrollUpdate,
        False,
    )
    view.wheelEvent(wheel)
    assert view._view_scale == pytest.approx(12)

    center_before = QPointF(view._view_center)
    press = mouse_event(
        QEvent.Type.MouseButtonPress,
        QPointF(200, 150),
        Qt.MouseButton.RightButton,
        Qt.MouseButton.RightButton,
    )
    move = mouse_event(
        QEvent.Type.MouseMove,
        QPointF(220, 160),
        Qt.MouseButton.NoButton,
        Qt.MouseButton.RightButton,
    )
    release = mouse_event(
        QEvent.Type.MouseButtonRelease,
        QPointF(220, 160),
        Qt.MouseButton.RightButton,
        Qt.MouseButton.NoButton,
    )
    view.mousePressEvent(press)
    view.mouseMoveEvent(move)
    view.mouseReleaseEvent(release)
    assert view._view_center != center_before
    window.close()


def test_track_view_projects_northward_points_above_southward_points(qapp, tmp_path):
    assert qapp is not None
    window = create_main_window()
    window.resize(320, 240)
    window.track_view.resize(320, 240)
    window.load_gpx(create_gpx(tmp_path / "orientation.gpx"))
    window.show()
    window.scroll_area.ensureWidgetVisible(window.track_view)
    qapp.processEvents()

    projected_y = {point.latitude: y for _, y, point in window.track_view._projected_points}

    assert projected_y[45.000004] < projected_y[45.0]
    window.close()


def test_project_round_trip_keeps_two_ranges_in_chosen_order(qapp, tmp_path):
    assert qapp is not None
    video_path = create_video(tmp_path / "projet.mp4")
    gpx_path = create_gpx(tmp_path / "projet.gpx")
    window = create_main_window()
    window.load_video(video_path)
    window.load_gpx(gpx_path)

    window.video_start.setValue(0.0)
    window.video_end.setValue(0.5)
    window.gpx_start.setValue(0.0)
    window.gpx_end.setValue(0.5)
    first = window.associate_range()

    window._new_range()
    window.video_start.setValue(1.0)
    window.video_end.setValue(1.5)
    window.gpx_start.setValue(1.0)
    window.gpx_end.setValue(1.5)
    second = window.associate_range()

    window._move_selected_range(-1)
    project_path = tmp_path / "deux plages.gpv.json"
    window.save_project(project_path)
    reopened = create_main_window()
    reopened.open_project(project_path)

    assert tuple(pair.id for pair in reopened.range_editor.ranges) == (second.id, first.id)
    assert reopened.range_editor.ranges[0].video.start == 1.0
    assert not reopened._unsaved_changes
    window.close()
    reopened.close()


def test_new_range_starts_at_previous_end_and_reuses_available_duration(qapp, tmp_path):
    assert qapp is not None
    video_path = create_video(tmp_path / "plages.mp4")
    gpx_path = create_gpx(tmp_path / "plages.gpx")
    window = create_main_window()
    window.load_video(video_path)
    window.load_gpx(gpx_path)
    window.video_start.setValue(0.2)
    window.video_end.setValue(0.8)
    window.gpx_start.setValue(0.1)
    window.gpx_end.setValue(0.7)
    window.associate_range()

    window._new_range()

    assert window.video_start.value() == pytest.approx(0.8)
    assert window.video_end.value() == pytest.approx(1.4)
    assert window.gpx_start.value() == pytest.approx(0.7)
    assert window.gpx_end.value() == pytest.approx(1.3)
    assert window.export_button.isEnabled()
    assert window.export_gpx_button.isEnabled()
    window.close()


def test_window_exports_selected_gpx_ranges(qapp, tmp_path):
    assert qapp is not None
    video_path = create_video(tmp_path / "export-gpx.mp4")
    gpx_path = create_gpx(tmp_path / "export-gpx.gpx")
    window = create_main_window()
    window.load_video(video_path)
    window.load_gpx(gpx_path)
    window.video_start.setValue(0.2)
    window.video_end.setValue(1.2)
    window.gpx_start.setValue(0.5)
    window.gpx_end.setValue(1.5)
    window.associate_range()
    destination = tmp_path / "export-gpx-result.gpx"

    result = window.export_gpx_to(destination)

    exported = parse_gpx(destination)
    assert result.path == destination.resolve()
    assert result.point_count == len(exported.points)
    assert result.duration_seconds == pytest.approx(1.0)
    assert exported.metadata is None
    assert all(not point.extension_xml for point in exported.points)
    window.close()


def test_project_reports_moved_source(qapp, tmp_path):
    assert qapp is not None
    window = create_main_window()
    video_path = create_video(tmp_path / "source.mp4")
    gpx_path = create_gpx(tmp_path / "source.gpx")
    window.load_video(video_path)
    window.load_gpx(gpx_path)
    project_path = tmp_path / "source.gpv.json"
    window.save_project(project_path)
    video_path.unlink()

    with pytest.raises(ProjectError, match="moved or is missing"):
        window.open_project(project_path)
    window.close()


def test_tile_rendering_preserves_fractional_edges_and_uses_cached_parent(qapp, monkeypatch):
    assert qapp is not None
    window = create_main_window()
    view = window.track_view
    view.resize(320, 240)
    view._view_center = QPointF(128, 128)
    view._view_scale = 2.5
    view._tiles[(0, 0, 0)] = QPixmap(256, 256)
    requested = []
    monkeypatch.setattr(view, "_request_tile", requested.append)
    painter = Mock()
    bounds = view.rect().adjusted(16, 16, -16, -16)

    view._paint_tiles(painter, bounds)

    calls = painter.drawPixmap.call_args_list
    assert len(calls) == 4
    assert all(isinstance(call.args[0], QRectF) for call in calls)
    assert all(call.args[0].height() > 0 for call in calls)
    assert calls[0].args[0].y() < calls[2].args[0].y()
    source_rectangles = {
        (call.args[2].x(), call.args[2].y(), call.args[2].width(), call.args[2].height())
        for call in calls
    }
    assert source_rectangles == {
        (0.0, 0.0, 128.0, 128.0),
        (128.0, 0.0, 128.0, 128.0),
        (0.0, 128.0, 128.0, 128.0),
        (128.0, 128.0, 128.0, 128.0),
    }
    destinations = [call.args[0] for call in calls]
    top_y = min(rect.y() for rect in destinations)
    top_row = sorted(
        (rect for rect in destinations if rect.y() == top_y), key=lambda rect: rect.x()
    )
    assert top_row[0].right() == top_row[1].left()
    assert set(requested) == {(1, 0, 0), (1, 1, 0), (1, 0, 1), (1, 1, 1)}
    window.close()
