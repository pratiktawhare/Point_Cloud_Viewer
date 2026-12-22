"""Full-resolution point cloud statistics and bounding-box helpers."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import numpy as np

from app.core.exceptions import EmptyPointCloudError
from app.core.models import PointCloudStats


def compute_origin_center(min_vals: np.ndarray, max_vals: np.ndarray) -> np.ndarray:
    """Compute the float64 bounding-box center to use as the local rendering origin.

    Using the bbox center halves the maximum coordinate magnitude relative to the
    bbox minimum, maximizing float32 precision after subtracting the offset.
    """
    min_arr = np.asarray(min_vals, dtype=np.float64)
    max_arr = np.asarray(max_vals, dtype=np.float64)
    return ((min_arr + max_arr) * 0.5).astype(np.float64, copy=False)


def compute_bounds_from_world_xyz(xyz_f64: np.ndarray) -> tuple[np.ndarray, np.ndarray, int, int]:
    """Compute exact float64 min/max bounds over finite rows of an ``(N, 3)`` array.

    Returns ``(min_vals, max_vals, valid_count, skipped_invalid_count)``.
    Raises ``EmptyPointCloudError`` if no finite points exist.
    """
    arr = np.asarray(xyz_f64, dtype=np.float64)
    if arr.ndim != 2 or arr.shape[1] != 3:
        raise ValueError(f"Expected (N, 3) array, got {arr.shape}")

    finite_mask = np.isfinite(arr).all(axis=1)
    valid_count = int(np.count_nonzero(finite_mask))
    skipped = int(arr.shape[0] - valid_count)
    if valid_count == 0:
        raise EmptyPointCloudError("The file contains no valid (finite) 3D points.")

    valid_pts = arr if skipped == 0 else arr[finite_mask]
    min_vals = valid_pts.min(axis=0)
    max_vals = valid_pts.max(axis=0)
    return min_vals, max_vals, valid_count, skipped


def build_point_cloud_stats(
    *,
    file_path: Path,
    file_size_bytes: int,
    min_vals: np.ndarray,
    max_vals: np.ndarray,
    valid_count: int,
    skipped_invalid_points: int,
    has_rgb: bool,
    unit_label: str = "m (assumed)",
    unit_assumed: bool = True,
    uploaded_at: datetime | None = None,
) -> PointCloudStats:
    """Build a ``PointCloudStats`` instance from full-resolution float64 bounds.

    Bounding box conventions:
    - ``bbox_length`` = longer horizontal extent: ``max(x_extent, y_extent)``
    - ``bbox_width``  = shorter horizontal extent: ``min(x_extent, y_extent)``
    - ``bbox_height`` = vertical extent: ``z_extent``
    """
    if valid_count <= 0:
        raise EmptyPointCloudError("The file contains no valid (finite) 3D points.")

    x_min, y_min, z_min = (float(min_vals[0]), float(min_vals[1]), float(min_vals[2]))
    x_max, y_max, z_max = (float(max_vals[0]), float(max_vals[1]), float(max_vals[2]))

    x_extent = x_max - x_min
    y_extent = y_max - y_min
    z_extent = z_max - z_min

    timestamp = uploaded_at if uploaded_at is not None else datetime.now().astimezone()
    fmt = file_path.suffix.lstrip(".").upper()

    return PointCloudStats(
        file_name=file_path.name,
        file_path=str(file_path.resolve()),
        file_format=fmt,
        file_size_bytes=int(file_size_bytes),
        uploaded_at=timestamp,
        total_points=int(valid_count),
        skipped_invalid_points=int(skipped_invalid_points),
        x_min=x_min,
        x_max=x_max,
        y_min=y_min,
        y_max=y_max,
        z_min=z_min,
        z_max=z_max,
        bbox_length=max(x_extent, y_extent),
        bbox_width=min(x_extent, y_extent),
        bbox_height=z_extent,
        has_rgb=bool(has_rgb),
        unit_label=unit_label,
        unit_assumed=unit_assumed,
    )


def format_file_size(num_bytes: int) -> str:
    """Format a byte count into a concise human-readable string."""
    size = float(max(0, num_bytes))
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024.0 or unit == "TB":
            return f"{int(size)} {unit}" if unit == "B" else f"{size:.2f} {unit}"
        size /= 1024.0
    return f"{num_bytes} B"
