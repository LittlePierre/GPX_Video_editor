from gpx_video_editor import __version__
from gpx_video_editor.app import create_main_window


def test_package_imports():
    assert __version__ == "0.1.0"


def test_minimal_window_can_be_created(qapp):
    window = create_main_window()
    assert window.windowTitle() == "GPX Tagged Video"
    window.close()
