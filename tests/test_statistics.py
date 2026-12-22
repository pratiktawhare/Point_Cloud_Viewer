"""Automated tests for full-resolution statistics, bbox rules, and origin offsets."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from app.core.exceptions import EmptyPointCloudError
from app.core.statistics import (
    build_point_cloud_stats,
    compute_bounds_from_world_xyz,
    compute_origin_center,
    format_file_size,
)


def test_bounds_and_nan_exclusion() -> None:
    pts = np.array(
        [
            [386956.814, 2060363.915, 569.620],
            [387570.243, 2062024.875, 627.960],
            [np.nan, 2061000.0, 600.0],
            [387000.0, -np.inf, 600.0],
        ],
        dtype=np.float64,
    )
    min_vals, max_vals, valid_count, skipped = compute_bounds_from_world_xyz(pts)
    assert valid_count == 2
    assert skipped == 2
    np.testing.assert_allclose(min_vals, [386956.814, 2060363.915, 569.620])
    np.testing.assert_allclose(max_vals, [387570.243, 2062024.875, 627.960])

    origin = compute_origin_center(min_vals, max_vals)
    assert origin.dtype == np.float64
    np.testing.assert_allclose(origin, [387263.5285, 2061194.395, 598.790])


def test_all_invalid_raises_empty() -> None:
    pts = np.array([[np.nan, 0.0, 0.0], [0.0, np.inf, 0.0]], dtype=np.float64)
    with pytest.raises(EmptyPointCloudError):
        compute_bounds_from_world_xyz(pts)


def test_bbox_length_is_longer_horizontal_extent() -> None:
    # Case 1: Y extent > X extent
    stats_y = build_point_cloud_stats(
        file_path=Path("survey_y.ply"),
        file_size_bytes=1234,
        min_vals=np.array([0.0, 0.0, 10.0]),
        max_vals=np.array([613.429, 1660.960, 68.340]),
        valid_count=100,
        skipped_invalid_points=0,
        has_rgb=True,
    )
    assert stats_y.bbox_length == pytest.approx(1660.960)
    assert stats_y.bbox_width == pytest.approx(613.429)
    assert stats_y.bbox_height == pytest.approx(58.340)
    assert stats_y.file_format == "PLY"

    # Case 2: X extent > Y extent (Length must still be the longer horizontal axis)
    stats_x = build_point_cloud_stats(
        file_path=Path("survey_x.las"),
        file_size_bytes=2000,
        min_vals=np.array([10.0, 20.0, 0.0]),
        max_vals=np.array([510.0, 120.0, 30.0]),
        valid_count=50,
        skipped_invalid_points=1,
        has_rgb=False,
        unit_label="ft",
        unit_assumed=False,
    )
    assert stats_x.bbox_length == pytest.approx(500.0)
    assert stats_x.bbox_width == pytest.approx(100.0)
    assert stats_x.bbox_height == pytest.approx(30.0)
    assert stats_x.unit_label == "ft"
    assert stats_x.unit_assumed is False


def test_origin_offset_preserves_submillimeter_float32_precision() -> None:
    # Without origin offset, Y around 2,061,000 has float32 ULP of ~0.125 m (125 mm jitter!).
    world = np.array([[387000.123, 2061000.456, 580.789], [387000.124, 2061000.457, 580.790]], dtype=np.float64)
    origin = compute_origin_center(world.min(axis=0), world.max(axis=0))
    local_f32 = (world - origin).astype(np.float32)
    reconstructed = local_f32.astype(np.float64) + origin
    np.testing.assert_allclose(reconstructed, world, atol=1e-6)


def test_format_file_size() -> None:
    assert format_file_size(512) == "512 B"
    assert format_file_size(1024) == "1.00 KB"
    assert format_file_size(232_595_706) == "221.82 MB"
