import logging
import os
import sys
from pathlib import Path
from typing import TextIO

from PySide6.QtCore import (
    QMessageLogContext,
    QSettings,
    QStandardPaths,
    QtMsgType,
    qInstallMessageHandler,
)
from PySide6.QtWidgets import QApplication

from gpx_video_editor.editor_window import EditorWindow, _configure_video_backend
from gpx_video_editor.i18n import SUPPORTED_LANGUAGES, configure_language

logger = logging.getLogger(__name__)


def configure_logging(log_directory: Path, *, console_stream: TextIO | None = None) -> Path:
    log_directory.mkdir(parents=True, exist_ok=True)
    log_path = log_directory / "gpx-video-editor.log"
    formatter = logging.Formatter(
        "%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    file_handler = logging.FileHandler(log_path, encoding="utf-8")
    file_handler.setLevel(logging.INFO)
    file_handler.setFormatter(formatter)
    console_handler = logging.StreamHandler(console_stream)
    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(formatter)
    root_logger = logging.getLogger()
    for handler in root_logger.handlers.copy():
        if handler.get_name() in {"gpx-video-editor-file", "gpx-video-editor-console"}:
            logging.getLogger().removeHandler(handler)
            handler.close()
    file_handler.set_name("gpx-video-editor-file")
    console_handler.set_name("gpx-video-editor-console")
    root_logger.setLevel(logging.INFO)
    root_logger.addHandler(file_handler)
    root_logger.addHandler(console_handler)
    qInstallMessageHandler(_qt_message_handler)
    return log_path


def _redirect_native_stderr(native_log_path: Path) -> None:
    with native_log_path.open("a", encoding="utf-8") as log_file:
        os.dup2(log_file.fileno(), sys.stderr.fileno())


def _qt_message_handler(
    message_type: QtMsgType,
    context: QMessageLogContext,
    message: str,
) -> None:
    level = {
        QtMsgType.QtDebugMsg: logging.DEBUG,
        QtMsgType.QtInfoMsg: logging.INFO,
        QtMsgType.QtWarningMsg: logging.WARNING,
        QtMsgType.QtCriticalMsg: logging.ERROR,
        QtMsgType.QtFatalMsg: logging.CRITICAL,
    }.get(message_type, logging.ERROR)
    category = context.category or "default"
    logging.getLogger(f"qt.{category}").log(level, "%s", message)


def create_main_window() -> EditorWindow:
    return EditorWindow()


def main() -> int:
    _configure_video_backend()
    application = QApplication(sys.argv)
    application.setApplicationName("gpx-video-editor")
    application.setOrganizationName("gpx-video-editor")
    settings = QSettings()
    language = settings.value("language", "en", type=str)
    if language not in SUPPORTED_LANGUAGES:
        language = "en"
        settings.setValue("language", language)
    configure_language(language)
    log_directory = QStandardPaths.writableLocation(
        QStandardPaths.StandardLocation.AppLocalDataLocation
    )
    if not log_directory:
        raise RuntimeError("Qt n'a pas fourni de dossier pour enregistrer les journaux.")
    console_stream = os.fdopen(
        os.dup(sys.stderr.fileno()),
        "w",
        encoding="utf-8",
        errors="replace",
    )
    log_path = configure_logging(Path(log_directory), console_stream=console_stream)
    native_log_path = log_path.with_name("gpx-video-editor-native.log")
    _redirect_native_stderr(native_log_path)
    logger.info(
        "Journaux enregistrés dans %s ; sortie native dans %s",
        log_path,
        native_log_path,
    )
    window = create_main_window()
    window.show()
    return application.exec()


if __name__ == "__main__":
    raise SystemExit(main())
