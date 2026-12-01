"""Boundary previews preserve metric extent and bottom-up orientation."""

import pytest
from PIL import Image

from amode_manual_trial.road_boundaries import road_boundary_segments


def test_white_mask_has_exact_outer_extent(tmp_path) -> None:
    path = tmp_path / 'mask.png'
    Image.new('L', (2, 2), 255).save(path)
    segments = road_boundary_segments(path)
    assert len(segments) == 4
    coordinates = [point for segment in segments for point in segment]
    assert min(p[0] for p in coordinates) == 0
    assert min(p[1] for p in coordinates) == 0
    assert max(p[0] for p in coordinates) == pytest.approx(2.440)
    assert max(p[1] for p in coordinates) == pytest.approx(2.225)


def test_top_left_free_pixel_stays_at_top_left(tmp_path) -> None:
    path = tmp_path / 'mask.png'
    image = Image.new('L', (488, 445), 0)
    image.putpixel((0, 0), 255)
    image.save(path)
    segments = road_boundary_segments(path)
    coordinates = [point for segment in segments for point in segment]
    assert len(segments) == 4
    assert min(p[0] for p in coordinates) == 0
    assert max(p[0] for p in coordinates) == pytest.approx(0.005)
    assert min(p[1] for p in coordinates) == pytest.approx(2.220)
    assert max(p[1] for p in coordinates) == pytest.approx(2.225)


def test_adjacent_free_cells_do_not_have_an_internal_boundary(tmp_path) -> None:
    path = tmp_path / 'mask.png'
    image = Image.new('L', (488, 445), 0)
    image.putpixel((4, 4), 255)
    image.putpixel((5, 4), 255)
    image.save(path)
    segments = road_boundary_segments(path)
    assert len(segments) == 4
    assert not any(a[0] == b[0] == 0.025 for a, b in segments)


def test_black_mask_has_no_road_boundary(tmp_path) -> None:
    path = tmp_path / 'mask.png'
    Image.new('L', (2, 2), 0).save(path)
    assert road_boundary_segments(path) == []
