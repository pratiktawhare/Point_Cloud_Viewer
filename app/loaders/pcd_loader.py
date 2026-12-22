"""PCD loader using lazy-imported Open3D.

Open3D is imported only when a ``.pcd`` file is actually opened so that startup
time and baseline RAM remain low when working with PLY/LAS/LAZ files.
"""

from __future__ import annotations

import logging
from pathlib import Path

import numpy as np

from app.core.exceptions import (
    CorruptFileError,
    EmptyPointCloudError,
    InsufficientMemoryError,
)
from app.core.models import PointCloudData
from app.core.statistics import (
    build_point_cloud_stats,
    compute_bounds_from_world_xyz,
    compute_origin_center,
)
from app.loaders.base import (
    DEFAULT_CHUNK_SIZE,
    BasePointCloudLoader,
    CancelCheck,
    ProgressCallback,
    check_cancelled,
    emit_progress,
    validate_file,
)

logger = logging.getLogger(__name__)


class PcdLoader(BasePointCloudLoader):
    """Loader for ``.pcd`` point cloud files powered by Open3D."""

    supported_extensions: tuple[str, ...] = (".pcd",)

    def load(
        self,
        file_path: Path,
        progress_callback: ProgressCallback | None = None,
        cancel_check: CancelCheck | None = None,
        chunk_size: int = DEFAULT_CHUNK_SIZE,
    ) -> PointCloudData:
        del chunk_size  # Open3D's PCD reader loads the file atomically.
        file_size = validate_file(file_path)
        check_cancelled(cancel_check)

        emit_progress(progress_callback, 10, "Initializing Open3D PCD reader...")
        try:
            import open3d as o3d
        except ImportError as exc:
            raise CorruptFileError("Open3D is required to load .pcd files but could not be imported.") from exc

        check_cancelled(cancel_check)
        emit_progress(progress_callback, 25, "Reading PCD file...")

        try:
            # Avoid silently dropping NaN/Inf inside Open3D so we can count skipped points accurately.
            pcd = o3d.io.read_point_cloud(
                str(file_path),
                remove_nan_points=False,
                remove_infinite_points=False,
                print_progress=False,
            )
        except MemoryError as exc:
            raise InsufficientMemoryError(f"Not enough memory to load '{file_path.name}'.") from exc
        except Exception as exc:
            raise CorruptFileError(f"Failed to read PCD file '{file_path.name}': {exc}") from exc

        check_cancelled(cancel_check)
        if pcd is None or pcd.is_empty():
            raise CorruptFileError(f"PCD file '{file_path.name}' is corrupt, unreadable, or contains 0 points.")

        emit_progress(progress_callback, 60, "Computing bounds and applying origin offset...")
        try:
            raw_points = np.asarray(pcd.points, dtype=np.float64)
            if raw_points.ndim != 2 or raw_points.shape[1] != 3 or raw_points.shape[0] == 0:
                raise EmptyPointCloudError(f"PCD file '{file_path.name}' contains no valid points.")

            finite_mask = np.isfinite(raw_points).all(axis=1)
            min_vals, max_vals, valid_count, skipped_count = compute_bounds_from_world_xyz(raw_points)
            origin = compute_origin_center(min_vals, max_vals)

            valid_pts = raw_points if skipped_count == 0 else raw_points[finite_mask]
            # Shift in float64 BEFORE downcasting to float32
            positions = np.ascontiguousarray(valid_pts - origin, dtype=np.float32)

            colors: np.ndarray | None = None
            if pcd.has_colors() and len(pcd.colors) == raw_points.shape[0]:
                raw_colors = np.asarray(pcd.colors, dtype=np.float64)
                valid_colors = raw_colors if skipped_count == 0 else raw_colors[finite_mask]
                colors = np.ascontiguousarray(np.clip(np.rint(valid_colors * 255.0), 0, 255), dtype=np.uint8)
                del raw_colors, valid_colors

            del raw_points, valid_pts, pcd
        except MemoryError as exc:
            raise InsufficientMemoryError(f"Not enough memory to process '{file_path.name}'.") from exc

        if skipped_count > 0:
            logger.warning("Excluded %s NaN/Inf points from '%s'.", f"{skipped_count:,}", file_path.name)

        logger.info(
            "Loaded PCD '%s': %s valid points, skipped=%s, rgb=%s",
            file_path.name,
            f"{valid_count:,}",
            f"{skipped_count:,}",
            colors is not None,
        )

        stats = build_point_cloud_stats(
            file_path=file_path,
            file_size_bytes=file_size,
            min_vals=min_vals,
            max_vals=max_vals,
            valid_count=valid_count,
            skipped_invalid_points=skipped_count,
            has_rgb=colors is not None,
            unit_label="m (assumed)",
            unit_assumed=True,
        )
        emit_progress(progress_callback, 100, "PCD loaded.")
        return PointCloudData(positions=positions, colors=colors, origin=origin, stats=stats)
