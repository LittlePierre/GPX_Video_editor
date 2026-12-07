import sys

from PySide6.QtWidgets import QApplication

from gpx_video_editor.editor_window import EditorWindow


def create_main_window() -> EditorWindow:
    return EditorWindow()


def main() -> int:
    application = QApplication(sys.argv)
    window = create_main_window()
    window.show()
    return application.exec()


if __name__ == "__main__":
    raise SystemExit(main())
