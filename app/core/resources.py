"""Resource path resolution compatible with source runs and PyInstaller builds."""

from __future__ import annotations

import sys
from pathlib import Path


def get_project_root() -> Path:
    """Return the application root directory (``_MEIPASS`` when frozen by PyInstaller)."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)  # type: ignore[attr-defined]
    return Path(__file__).resolve().parents[2]


def get_resource_path(*relative_parts: str) -> Path:
    """Resolve a bundled static asset path relative to the project root."""
    return get_project_root().joinpath(*relative_parts)
