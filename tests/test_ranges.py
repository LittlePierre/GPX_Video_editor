from datetime import UTC, datetime, timedelta

import pytest

from gpx_video_editor.ranges import (
    GpxRange,
    RangeEditor,
    RangeError,
    RangePair,
    VideoRange,
)

GPX_START = datetime(2025, 1, 1, 10, 0, tzinfo=UTC)
GPX_END = datetime(2025, 1, 1, 10, 1, tzinfo=UTC)


def make_pair(
    pair_id: str,
    video_start: float,
    video_end: float,
    gpx_start: datetime,
    gpx_end: datetime,
) -> RangePair:
    return RangePair(
        pair_id,
        VideoRange(video_start, video_end),
        GpxRange(gpx_start, gpx_end),
    )


def test_rejects_video_inversion_and_out_of_bounds():
    editor = RangeEditor(video_duration=100, gpx_start=GPX_START, gpx_end=GPX_END)

    with pytest.raises(RangeError, match="strictement inférieur"):
        editor.create(
            VideoRange(20, 20),
            GpxRange(GPX_START, GPX_START + timedelta(seconds=10)),
        )
    with pytest.raises(RangeError, match="0 et 100"):
        editor.create(
            VideoRange(90, 101),
            GpxRange(GPX_START, GPX_START + timedelta(seconds=10)),
        )


def test_rejects_gpx_inversion_and_out_of_bounds():
    editor = RangeEditor(video_duration=100, gpx_start=GPX_START, gpx_end=GPX_END)

    with pytest.raises(RangeError, match="strictement antérieur"):
        editor.create(VideoRange(10, 20), GpxRange(GPX_END, GPX_START))
    with pytest.raises(RangeError, match="postérieure"):
        editor.create(
            VideoRange(10, 20),
            GpxRange(GPX_END - timedelta(seconds=10), GPX_END + timedelta(seconds=1)),
        )


def test_rejects_video_and_gpx_overlaps():
    editor = RangeEditor(video_duration=100, gpx_start=GPX_START, gpx_end=GPX_END)
    first = editor.create(
        VideoRange(10, 30),
        GpxRange(GPX_START, GPX_START + timedelta(seconds=20)),
    )

    with pytest.raises(RangeError, match="vidéo chevauche"):
        editor.create(
            VideoRange(20, 40),
            GpxRange(GPX_START + timedelta(seconds=30), GPX_START + timedelta(seconds=40)),
        )

    with pytest.raises(RangeError, match="GPX chevauche"):
        editor.create(
            VideoRange(40, 50),
            GpxRange(GPX_START + timedelta(seconds=10), GPX_START + timedelta(seconds=25)),
        )

    assert editor.ranges == (first,)


def test_rejects_duplicate_ids_without_changing_ranges():
    editor = RangeEditor(video_duration=100, gpx_start=GPX_START, gpx_end=GPX_END)
    first = editor.create(
        VideoRange(10, 20),
        GpxRange(GPX_START, GPX_START + timedelta(seconds=10)),
    )

    with pytest.raises(RangeError, match="possède déjà l'identifiant"):
        editor.add(
            make_pair(
                first.id,
                30,
                40,
                GPX_START + timedelta(seconds=20),
                GPX_START + timedelta(seconds=30),
            )
        )

    assert editor.ranges == (first,)


def test_supports_several_separate_pairs_reordering_and_mapping():
    editor = RangeEditor(video_duration=100, gpx_start=GPX_START, gpx_end=GPX_END)
    first = editor.create(
        VideoRange(10, 20),
        GpxRange(GPX_START, GPX_START + timedelta(seconds=10)),
    )
    second = editor.create(
        VideoRange(50, 60),
        GpxRange(GPX_START + timedelta(seconds=30), GPX_START + timedelta(seconds=50)),
    )

    mapping = editor.mapping_for_id(first.id)
    assert mapping.video_duration == 10
    assert mapping.gpx_duration == 10
    assert mapping.duration_difference == 0
    assert mapping.video_to_gpx(15) == GPX_START + timedelta(seconds=5)
    assert mapping.gpx_to_video(GPX_START + timedelta(seconds=7)) == pytest.approx(17)

    mapping = editor.mapping_for_id(second.id)
    assert mapping.duration_difference == 10
    assert mapping.absolute_duration_difference == 10
    assert mapping.video_to_gpx(55) == GPX_START + timedelta(seconds=40)

    editor.reorder([second.id, first.id])
    assert tuple(pair.id for pair in editor.ranges) == (second.id, first.id)


def test_replace_remove_reorder_and_history():
    editor = RangeEditor(video_duration=100, gpx_start=GPX_START, gpx_end=GPX_END)
    first = editor.create(
        VideoRange(10, 20),
        GpxRange(GPX_START, GPX_START + timedelta(seconds=10)),
    )
    second = editor.create(
        VideoRange(30, 40),
        GpxRange(GPX_START + timedelta(seconds=20), GPX_START + timedelta(seconds=30)),
    )

    replacement = make_pair(
        first.id,
        12,
        22,
        GPX_START + timedelta(seconds=1),
        GPX_START + timedelta(seconds=11),
    )
    editor.replace(replacement)
    assert editor.ranges[0] == replacement

    editor.remove(second.id)
    assert editor.ranges == (replacement,)
    assert editor.undo()
    assert editor.ranges == (replacement, second)
    assert editor.undo()
    assert editor.ranges == (first, second)
    assert editor.redo()
    assert editor.ranges == (replacement, second)


def test_mapping_rejects_positions_outside_pair():
    editor = RangeEditor(video_duration=100, gpx_start=GPX_START, gpx_end=GPX_END)
    pair = editor.create(
        VideoRange(10, 20),
        GpxRange(GPX_START, GPX_START + timedelta(seconds=10)),
    )
    mapping = editor.mapping(pair)

    with pytest.raises(RangeError, match="appartenir"):
        mapping.video_to_gpx(21)
    with pytest.raises(RangeError, match="appartenir"):
        mapping.gpx_to_video(GPX_END)
