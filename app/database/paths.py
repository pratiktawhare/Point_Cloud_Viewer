"""Path helpers for the local SQLite database and bundled schema."""

from __future__ import annotations

from pathlib import Path

from app.core.logging_config import get_app_data_dir
from app.core.resources import get_resource_path

DB_FILE_NAME = "pointcloud.db"


def get_database_path() -> Path:
    """Return ``%LOCALAPPDATA%\\PointCloudViewer\\pointcloud.db`` on Windows."""
    return get_app_data_dir() / DB_FILE_NAME


def get_schema_path() -> Path:
    """Return the path to ``schema.sql`` (compatible with PyInstaller frozen builds)."""
    return get_resource_path("app", "database", "schema.sql")

