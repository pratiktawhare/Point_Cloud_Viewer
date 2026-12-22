"""Abstract base class and shared utilities for point cloud file loaders."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable
from pathlib import Path

import numpy as np

from app.core.exceptions import CorruptFileError, EmptyPointCloudError, LoadCancelledError
from app.core.models import PointCloudData

ProgressCallback = Callable[[int, str], None]
CancelCheck = Callable[[], bool]

DEFAULT_CHUNK_SIZE = 500_000


def emit_progress(callback: ProgressCallback | None, percent: int, message: str) -> None:
    """Safely report loading progress clamped to ``[0, 100]``."""
    if callback is not None:
        callback(max(0, min(100, int(percent))), message)


def check_cancelled(cancel_check: CancelCheck | None) -> None:
    """Raise ``LoadCancelledError`` if the caller requested cancellation."""
    if cancel_check is not None and cancel_check():
        raise LoadCancelledError("Point cloud loading was cancelled by the user.")


def validate_file(file_path: Path) -> int:
    """Verify the target file exists, is a regular file, and is non-empty.

    Returns the file size in bytes.
    """
    if not file_path.exists():
        raise FileNotFoundError(f"File not found: {file_path}")
    if not file_path.is_file():
        raise CorruptFileError(f"Path is not a regular file: {file_path}")
    file_size = file_path.stat().st_size
    if file_size == 0:
        raise EmptyPointCloudError(f"File is empty (0 bytes): {file_path.name}")
    return file_size


def scale_rgb_to_uint8(r: np.ndarray, g: np.ndarray, b: np.ndarray, is_16bit: bool) -> np.ndarray:
    """Pack R, G, B channel arrays into a contiguous ``(N, 3)`` ``uint8`` array.

    For 16-bit integer channels (0..65535), shifts right by 8 bits to preserve
    linear scaling into 0..255 with minimal arithmetic overhead.
    """
    n = r.shape[0]
    out = np.empty((n, 3), dtype=np.uint8)
    if is_16bit:
        np.copyto(out[:, 0], np.right_shift(r.astype(np.uint16, copy=False), 8), casting="unsafe")
        np.copyto(out[:, 1], np.right_shift(g.astype(np.uint16, copy=False), 8), casting="unsafe")
        np.copyto(out[:, 2], np.right_shift(b.astype(np.uint16, copy=False), 8), casting="unsafe")
    else:
        np.copyto(out[:, 0], r, casting="unsafe")
        np.copyto(out[:, 1], g, casting="unsafe")
        np.copyto(out[:, 2], b, casting="unsafe")
    return out


class BasePointCloudLoader(ABC):
    """Common interface implemented by all point cloud format loaders."""

    supported_extensions: tuple[str, ...] = ()

    @abstractmethod
    def load(
        self,
        file_path: Path,
        progress_callback: ProgressCallback | None = None,
        cancel_check: CancelCheck | None = None,
        chunk_size: int = DEFAULT_CHUNK_SIZE,
    ) -> PointCloudData:
        """Load a point cloud file into origin-shifted ``float32`` positions and ``uint8`` RGB."""
