"""Pure-Python data models for loaded point clouds and computed statistics.

These classes intentionally avoid Qt, PyVista, and VTK imports so that loaders,
statistics, database code, and CLI tools remain lightweight and independently testable.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum

import numpy as np

SUPPORTED_EXTENSIONS: tuple[str, ...] = (".ply", ".las", ".laz", ".pcd")


class RenderStatus(str, Enum):
    """Lifecycle states of point cloud rendering displayed in UI and stored in SQLite."""

    NOT_RENDERED = "Not rendered"
    RENDERING = "Rendering"
    RENDERED = "Rendered"
    FAILED = "Failed"


@dataclass(frozen=True, slots=True)
class PointCloudStats:
    """Full-resolution statistics computed across all valid (finite) points."""

    file_name: str
    file_path: str
    file_format: str  # Uppercase without dot: PLY, LAS, LAZ, PCD
    file_size_bytes: int
    uploaded_at: datetime  # Timezone-aware timestamp
    total_points: int  # Valid finite points only
    skipped_invalid_points: int  # Excluded NaN/Inf points
    x_min: float
    x_max: float
    y_min: float
    y_max: float
    z_min: float
    z_max: float
    bbox_length: float  # Longer horizontal extent: max(dx, dy)
    bbox_width: float  # Shorter horizontal extent: min(dx, dy)
    bbox_height: float  # Vertical extent: dz
    has_rgb: bool
    unit_label: str = "m (assumed)"
    unit_assumed: bool = True

    @property
    def x_extent(self) -> float:
        """Horizontal extent along X in world units."""
        return self.x_max - self.x_min

    @property
    def y_extent(self) -> float:
        """Horizontal extent along Y in world units."""
        return self.y_max - self.y_min

    @property
    def z_extent(self) -> float:
        """Vertical extent along Z in world units."""
        return self.z_max - self.z_min

    @property
    def uploaded_at_iso(self) -> str:
        """Return ISO 8601 timestamp string including timezone offset."""
        return self.uploaded_at.isoformat(timespec="seconds")


@dataclass(slots=True)
class PointCloudData:
    """In-memory representation of a loaded point cloud optimized for 8 GB RAM.

    Coordinates are stored as origin-shifted ``float32`` values so large UTM-scale
    numbers (e.g., Y ≈ 2,062,000) never suffer float32 quantization jitter during
    GPU rendering. Exact world coordinates are recovered via ``local + origin`` in
    ``float64``.
    """

    positions: np.ndarray  # Shape (N, 3), dtype float32, C-contiguous
    colors: np.ndarray | None  # Shape (N, 3), dtype uint8, C-contiguous, or None
    origin: np.ndarray  # Shape (3,), dtype float64 (world bbox center)
    stats: PointCloudStats
    rendering_status: RenderStatus = field(default=RenderStatus.NOT_RENDERED)

    def __post_init__(self) -> None:
        if self.positions.ndim != 2 or self.positions.shape[1] != 3:
            raise ValueError(f"positions must have shape (N, 3), got {self.positions.shape}")
        if self.positions.dtype != np.float32:
            raise ValueError(f"positions must have dtype float32, got {self.positions.dtype}")
        if self.origin.shape != (3,) or self.origin.dtype != np.float64:
            raise ValueError(
                f"origin must have shape (3,) and dtype float64, got {self.origin.shape}, {self.origin.dtype}"
            )
        if self.colors is not None:
            if self.colors.shape != self.positions.shape:
                raise ValueError(
                    f"colors shape {self.colors.shape} must match positions shape {self.positions.shape}"
                )
            if self.colors.dtype != np.uint8:
                raise ValueError(f"colors must have dtype uint8, got {self.colors.dtype}")

    def world_coordinates(self, local_points: np.ndarray) -> np.ndarray:
        """Convert origin-shifted local coordinates back to double-precision world coordinates."""
        return np.asarray(local_points, dtype=np.float64) + self.origin

    @property
    def array_memory_bytes(self) -> int:
        """Total bytes occupied by the NumPy position, color, and origin buffers."""
        total = int(self.positions.nbytes) + int(self.origin.nbytes)
        if self.colors is not None:
            total += int(self.colors.nbytes)
        return total

    def release(self) -> None:
        """Release large array buffers to allow prompt garbage collection."""
        empty_pos = np.empty((0, 3), dtype=np.float32)
        self.positions = empty_pos
        self.colors = None
