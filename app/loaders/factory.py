"""Format dispatch factory for point cloud loaders."""

from __future__ import annotations

from pathlib import Path

from app.core.exceptions import UnsupportedFormatError
from app.core.models import SUPPORTED_EXTENSIONS, PointCloudData
from app.loaders.base import (
    DEFAULT_CHUNK_SIZE,
    BasePointCloudLoader,
    CancelCheck,
    ProgressCallback,
)
from app.loaders.las_loader import LasLoader
from app.loaders.pcd_loader import PcdLoader
from app.loaders.ply_loader import PlyLoader

_LOADERS: dict[str, BasePointCloudLoader] = {
    ".ply": PlyLoader(),
    ".las": LasLoader(),
    ".laz": LasLoader(),
    ".pcd": PcdLoader(),
}


def get_loader(file_path: str | Path) -> BasePointCloudLoader:
    """Return the appropriate loader instance for the file's extension."""
    path = Path(file_path)
    ext = path.suffix.lower()
    loader = _LOADERS.get(ext)
    if loader is None:
        supported = ", ".join(SUPPORTED_EXTENSIONS)
        raise UnsupportedFormatError(
            f"Unsupported file format '{ext or '<none>'}'. Supported formats: {supported}."
        )
    return loader


def load_point_cloud(
    file_path: str | Path,
    progress_callback: ProgressCallback | None = None,
    cancel_check: CancelCheck | None = None,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
) -> PointCloudData:
    """Load any supported point cloud file (`.ply`, `.las`, `.laz`, `.pcd`)."""
    path = Path(file_path)
    loader = get_loader(path)
    return loader.load(
        path,
        progress_callback=progress_callback,
        cancel_check=cancel_check,
        chunk_size=chunk_size,
    )
