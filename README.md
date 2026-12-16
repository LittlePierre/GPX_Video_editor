# GPX Tagged Video

Local desktop application for synchronizing a video and a GPX track.
The parsing, editing, and MP4 export stages are implemented.

## AppImage

No Python or virtual environment setup is required when using the AppImage.
Download the x86_64 AppImage from the
[GitHub Releases page](https://github.com/LittlePierre/GPX_Video_editor/releases),
under **Assets**, or download the `gpx-video-editor-appimage` artifact from a
successful run in [GitHub Actions](https://github.com/LittlePierre/GPX_Video_editor/actions/workflows/appimage.yml).
For a development build, open the workflow run, scroll to **Artifacts**, and
download `gpx-video-editor-appimage`; GitHub artifacts expire and may not be
available after the retention period. Tagged releases attach the AppImage
directly to the GitHub Release page.

Open a terminal in the directory containing the downloaded file, then make it
executable and start the application:

```bash
chmod +x gpx-video-editor-x86_64.AppImage
./gpx-video-editor-x86_64.AppImage
```

Pushing a tag (for example, `0.1.0` or `v0.1.0`) creates a GitHub Release with
generated release notes and the AppImage attached. The build bundles the
application and FFmpeg runtime dependencies.

## Short Tutorial

* 1 - Choose your language and restart the application.
* 2 - Open an MP4 video.
* 3 - Open a GPX track.
* 4 - Start playing the video to allow the software to decode it.
    * Use `Fast forward` and `Fast rewind` to cycle through 2x, 4x, 8x, then
      1x; `Reverse playback` plays backwards. `Play` pauses playback
      and resumes at normal forward speed.

* 5 - Create areas:
    * First area:
        * Pause the video at the start of the ride and mark that point as the start of the video.
        * Mark this point as the start of the video area with the `Set video start` button.
        * Find the matching point in the GPX track timeline and mark it with `Set GPX start`.
        * Find the end of the video area and mark it with `Set video end`.
        * You can use the `Match durations` button in the lower part of the interface.
            * This aligns the duration of the GPX area with the video area.
        * Alternatively, you can use the fine adjustment settings, but this is not recommended.
        * When you have finished the first area, save it with the `Save ranges` button.
        * Use the `Go to video start/end` and `Go to GPX start/end` buttons to jump back to the current draft boundaries.
    * Following areas:
        * Click the `New range` button to add a new range.
        * Repeat until you have finished.
* 7 - Export the new video.
* 8 - Export the new GPX track (personal information such as heart rate, power, cadence, and speed will be removed).
* 9 - Create the Incyclist XML file and have fun.

## Manual installation / development

### Requirements

Install these prerequisites before the first launch:

- Python 3.12 or newer, including the `venv` module. The setup script creates
  `.venv` and installs the pinned Python dependencies from `pyproject.toml`.
- `ffmpeg` and `ffprobe` on `PATH`. On Ubuntu/Debian, both are provided by the
  `ffmpeg` package.
- A graphical desktop session. The application uses Qt Multimedia for video
  playback; Qt WebEngine is not installed.
- On Ubuntu/Debian, Qt also needs `libxcb-cursor0` for the XCB platform plugin
  and `libegl1` for EGL support.
- An internet connection for the initial Python dependency installation.

On Ubuntu/Debian, install the system packages with:

```bash
sudo apt update
sudo apt install ffmpeg libegl1 libxcb-cursor0 python3 python3-venv
python3 --version
```

This installs the distribution's default Python and venv support. That
interpreter must be version 3.12 or newer. If it is older, install Python 3.12
or newer and its matching venv package instead; for example, where those
packages are available:

```bash
sudo apt install python3.12 python3.12-venv
```

`setup_venv.sh` prefers `python3.12` when present, otherwise it uses `python3`.
Install the matching `pythonX.Y-venv` package for whichever interpreter it will
use (`python3-venv` for the distribution's default `python3`, or for example
`python3.12-venv` if it will use `python3.12`).
You do not need to install `python3-pip`: the setup script installs/updates pip
inside `.venv`. GNU gettext and build tools are not required; translation
compilation and Python dependency installation are handled by the setup script.
On the first `./run_app.sh` launch, the script runs `setup_venv.sh` automatically
if `.venv` has not been installed yet, then compiles the translations and starts
the application. After installing the system prerequisites above, you can go
straight to `./run_app.sh`.

### Local installation

For a normal first launch, just run 
```bash
./run_app.sh
```
it creates `.venv` and installs
the Python dependencies if needed, compiles the translations, and launches the
application. You do not need to run the setup and translation scripts separately.

### Environment setup
To install the environment without starting the application, run:

```bash
./setup_venv.sh
```

The script creates `.venv` if necessary, updates `pip`, and installs the project in
editable mode with the development dependencies.
On Ubuntu/Debian, if creating or repairing the virtual environment fails, install
`python3-venv` (or the package matching your Python version, such as
`python3.12-venv`), then rerun the script.

### Run the application and tests

From the repository root, use the `.venv` executables directly:

```bash
./run_app.sh
.venv/bin/gpx-video-editor
.venv/bin/python -m gpx_video_editor  # alternative way to run the application
.venv/bin/python -m pytest           # automated tests
.venv/bin/python -m pytest tests/test_app.py  # interface tests
.venv/bin/python -m pytest tests/test_timeline.py  # timelines
.venv/bin/ruff check .               # lint
.venv/bin/ruff format --check .      # check formatting
.venv/bin/python -m build            # build distributions
ffmpeg -version
ffprobe -version
ffmpeg -L               # inspect licenses enabled in this build
```

`run_app.sh` recompiles translations before launching the application. If you launch
it directly with `.venv/bin/gpx-video-editor` or `python -m gpx_video_editor`,
rerun `./compile_translations.sh` after any modification to the `.po` files.

The Qt tests automatically select the `offscreen` backend and do not require a
graphical display. The application itself requires a graphical Qt session.

You can also activate the environment before using the usual commands:

```bash
source .venv/bin/activate
gpx-video-editor
python -m pytest
```

Application and Qt logs are stored in `gpx-video-editor.log` under the Qt local data
directory (on Linux: `~/.local/share/gpx-video-editor/gpx-video-editor.log`). The
path is also displayed in the console at startup; INFO-level messages and above are
printed in the console. Native FFmpeg messages are separated in
`gpx-video-editor-native.log` in the same location.

## Video analysis

The `gpx_video_editor.media_probe.probe_video(path)` service uses `ffprobe` to read
the codec, resolution, frame rates, and frame count if available. Duration is
calculated from video PTS and packet durations, without decoding the video or relying
on the container duration. Missing metadata is reported in `VideoMetadata.warnings`;
a missing path or unreadable file produces an explicit error.

Focused tests run with `.venv/bin/python -m pytest tests/test_media_probe.py`. They
include the local sample and create temporary synthetic media for edge cases.

## GPX track analysis

The `gpx_video_editor.gpx_io.parse_gpx(path)` service reads tracks, segments, and
points without depending on an XML prefix. It exposes coordinates, elevations,
timestamps, and recognized extensions (speed, heart rate, cadence, and power) while
preserving the XML representation of point extensions. Data issues, such as points
without timestamps, duplicate or decreasing timestamps, invalid coordinates, and
empty segments, are added to the document warnings.

Focused tests run with `.venv/bin/python -m pytest tests/test_gpx_io.py`. They cover
both example tracks, prefixed namespaces, unknown extensions, paths with accented
characters, and invalid synthetic GPX files.

## Range model

The `gpx_video_editor.ranges` module provides typed structures for video ranges, GPX
ranges, and their association. `RangeEditor` validates bounds, media limits,
overlaps, and applies undo/redo to creations, modifications, deletions, and
reordering. `RangeMapping` linearly links video and GPX bounds and exposes their
duration difference.

## First vertical workflow

Run `.venv/bin/gpx-video-editor`, open an MP4 video and a GPX track, then set the
bounds in seconds in the selection fields. GPX times are relative to the first point.
"Associate ranges" validates the bounds; the summary shows both durations and their
difference. The video and track are displayed side by side, with an offline-capable
GPX plot. Before a range is associated, the marker follows the linear match between
the full video duration and the track duration; after association, it follows the
selected range.

"Export MP4 video" assembles all saved ranges in list order. By default, export
re-encodes to H.264/AAC to cut frame-accurately (duration tolerance of +/-0.50 s).
Check "Keep original video settings" to copy streams without re-encoding: codecs and
settings are preserved, but cuts are limited to keyframes. In copy mode, every
segment is measured: if the keyframes produce a difference greater than +/-0.50 s,
export is rejected with instructions to choose re-encoding, preventing a long
unselected passage from being included. Export is verified with ffprobe and a full
decode before publication; progress is displayed and the operation can be cancelled.
Source files are not modified, and an existing destination file requires confirmation.

"Export GPX" writes only coordinates, available elevation, and new timestamps
recalculated from video durations. Every range and source segment remain separate;
boundaries are linearly interpolated only within a source segment. The file contains
no metadata, names, extensions, heart rate, power, cadence, or speed. Sources are
never replaced; an existing export requires confirmation.

"Create Incyclist XML" requests an already exported MP4 and GPX, then creates the XML
control file next to the chosen location. Relative paths point to the selected files;
the framerate and frame count come from the verified video, with frames numbered
starting at 1. The first valid GPX coordinate is sent to Nominatim/OpenStreetMap to
determine the ISO 3166-1 alpha-2 country code (for example `FR`); the application asks
for confirmation before sending it. See the [Nominatim usage policy](https://operations.osmfoundation.org/policies/nominatim/)
and the [OpenStreetMap attribution guidance](https://www.openstreetmap.org/copyright).
The title is requested and defaults to the video filename. The `<id>` is written as a
hyphenated UUID. The reverse-geocoding endpoint can be changed without an application
update by setting
`GPX_TAGGED_VIDEO_NOMINATIM_REVERSE_URL` to another compatible reverse-geocoding URL.
A supplied XML template can be used through the Python API, and its
`informations` elements are preserved; the interface creates a neutral template to
avoid retaining metadata from a sample route. The output is verified before publication
and an existing XML requires confirmation. Compatibility with the Incyclist importer
has not been verified.

## Multi-range editing

The "New range" button adds an association from the current video and GPX bounds.
The list lets you select, edit, delete, and reorder ranges. The "Undo" and "Redo"
buttons cover these operations.

The "File" menu lets you save a `.gpv.json` project and reopen it. The project
preserves source paths, IDs, and bounds in output order. If a source has been moved
or deleted, the application indicates the path to restore. Closing with unsaved
changes requires confirmation.

## Synchronized navigation

The timeline lets you move playback, and the "Previous frame" and "Next frame"
buttons advance by one frame according to the measured frame rate, with a fallback
duration of 30 fps if the rate is unavailable. Positions are limited to the video
bounds.

After association, clicking a GPX point moves the player according to the range's
linear mapping when the point is within its bounds. Outside the selected association,
the overall preview between the full video and GPX durations continues navigation
without artificially extending the edited synchronization. The current context is
shown below the views; the marker remains visible and uses a distinct style in overall
preview mode. Retained points are highlighted in orange and the complete track remains
visible.

The current marker can be dragged along the track to move the video. The wheel zooms
around the cursor; right-click or middle-click pans the view. The "Show OpenStreetMap"
checkbox explicitly enables network requests to the public tile service; it is
disabled by default. Only tiles for the displayed area are requested, not the GPX
file, but the provider can infer the requested area. Tiles are cached locally. OSM
data is free under certain conditions, but the public server is not a guaranteed free
API: it has no SLA, may throttle or reject requests, and imposes its
[tile usage policy](https://operations.osmfoundation.org/policies/tiles/).
For large-scale distribution, choose an appropriate provider or host your own tiles.
Attribution: © OpenStreetMap contributors, data under the ODbL 1.0 license (this is
not a "rights-free" license: attribution and share-alike obligations may apply). The
track remains visible if the network or tile service is unavailable. Tiles are drawn
with fractional coordinates to stay aligned with the track projection; during a zoom
change, a cached parent tile provides a provisional background until the requested
tile arrives.

On Linux, Qt FFmpeg hardware video decoding is disabled by default to avoid surface
synchronization errors reported by some drivers (especially VAAPI). The private Qt
setting `QT_FFMPEG_DECODING_HW_DEVICE_TYPES` can be set before launch to explicitly
select hardware devices. To obtain detailed FFmpeg and Qt Multimedia diagnostic traces:

```bash
QT_FFMPEG_DEBUG=1 QT_LOGGING_RULES="*.ffmpeg.*=true" gpx-video-editor
```

## Range detection and association

The video and GPX timelines are graduated and navigable. The "Set video start/end"
and "Set GPX start/end" actions set only the bound for the relevant media; the bounds
of both sources remain independent. The D/F handles on each timeline can also move
bounds, while the precise numeric fields remain available in the collapsible
"Fine-tuning" panel.

Saved ranges are marked on both timelines. The range currently being prepared or the
adjusted bounds of an existing association appear as a distinct overlay. The interface
shows both durations, the GPX minus video difference, and validation errors without
clearing entered values; an invalid range cannot be saved. The action distinguishes
"Save association" from "Update association." A new range is explicitly announced as
unsaved. Durations may differ: mapping is linear between the bounds, and the video
retains normal speed.

The "Match durations" button is optional: it keeps the video bounds and the current
GPX start, then adjusts the draft GPX end to equal the video duration. It does not
save the association. If the track does not contain enough GPX duration after the
selected start, the bounds remain unchanged and the interface explains how to correct
the selection. Equal durations alone do not guarantee that video and GPX events start
at the same time.


## Languages

The interface starts in English by default. The "Language" menu lets you choose
English, French, Spanish, or German; restart the application to apply the change.
The choice is retained in the application settings.

Translations are maintained in `src/gpx_video_editor/locale/*/LC_MESSAGES/*.po`.
The standard `gettext` module is used at runtime. `python-gettext`, installed in
`.venv` with the development dependencies, compiles the catalogs without requiring
GNU gettext (`msgfmt`) on the system. `setup_venv.sh` compiles the catalogs for a
fresh installation, and `run_app.sh` recompiles them at every launch so that the
latest changes in the `.po` files are applied. French remains the interface source
text, so it does not need to be translated again as French strings. To compile
manually after editing a `.po` file (with `.venv` already set up):

```bash
./compile_translations.sh
```

## Main dependency licenses

- PySide6 Addons and Essentials: LGPLv3/GPLv3 or commercial Qt license; verify obligations before redistribution.
- lxml: BSD-3-Clause.
- pytest: MIT.
- Ruff: MIT.
- FFmpeg: license depends on build options; inspect `ffmpeg -L` for the installation in use.

## Screenshot 
<img width="1920" height="1160" alt="image" src="https://github.com/user-attachments/assets/747821af-77bd-4853-9ac4-6835d8a9d4f9" />

