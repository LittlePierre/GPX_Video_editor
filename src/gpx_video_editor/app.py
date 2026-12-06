import sys

from PySide6.QtWidgets import QApplication, QMainWindow


def create_main_window() -> QMainWindow:
    window = QMainWindow()
    window.setWindowTitle("GPX Tagged Video")
    window.resize(960, 640)
    return window


def main() -> int:
    application = QApplication(sys.argv)
    window = create_main_window()
    window.show()
    return application.exec()


if __name__ == "__main__":
    raise SystemExit(main())
