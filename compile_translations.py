from pathlib import Path

from pythongettext.msgfmt import Msgfmt

PROJECT_ROOT = Path(__file__).resolve().parent


def main() -> None:
    catalogs = PROJECT_ROOT.glob("src/gpx_video_editor/locale/*/LC_MESSAGES/gpx_video_editor.po")
    for catalog in catalogs:
        catalog.with_suffix(".mo").write_bytes(Msgfmt(str(catalog)).get())


if __name__ == "__main__":
    main()
