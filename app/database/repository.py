"""Parameterised SQLite repository for saved point cloud upload records.

Intentionally contains zero Qt/VTK imports so persistence can be tested
independently from the desktop UI.
"""

from __future__ import annotations

import csv
import logging
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from app.core.models import PointCloudStats, RenderStatus
from app.database.paths import get_database_path, get_schema_path

logger = logging.getLogger(__name__)

CSV_COLUMNS: tuple[str, ...] = (
    "id",
    "file_name",
    "file_format",
    "file_size_bytes",
    "uploaded_at",
    "total_points",
    "x_min",
    "x_max",
    "y_min",
    "y_max",
    "z_min",
    "z_max",
    "bbox_length",
    "bbox_width",
    "bbox_height",
    "has_rgb",
    "rendering_status",
    "saved_at",
)


@dataclass(frozen=True, slots=True)
class UploadRecord:
    """Immutable row model representing one record in the ``uploads`` table."""

    id: int
    file_name: str
    file_format: str
    file_size_bytes: int
    uploaded_at: str
    total_points: int
    x_min: float
    x_max: float
    y_min: float
    y_max: float
    z_min: float
    z_max: float
    bbox_length: float
    bbox_width: float
    bbox_height: float
    has_rgb: bool
    rendering_status: str
    saved_at: str

    def as_csv_row(self) -> tuple[object, ...]:
        """Return values ordered identically to ``CSV_COLUMNS``."""
        return (
            self.id,
            self.file_name,
            self.file_format,
            self.file_size_bytes,
            self.uploaded_at,
            self.total_points,
            self.x_min,
            self.x_max,
            self.y_min,
            self.y_max,
            self.z_min,
            self.z_max,
            self.bbox_length,
            self.bbox_width,
            self.bbox_height,
            1 if self.has_rgb else 0,
            self.rendering_status,
            self.saved_at,
        )


def _row_to_record(row: sqlite3.Row) -> UploadRecord:
    return UploadRecord(
        id=int(row["id"]),
        file_name=str(row["file_name"]),
        file_format=str(row["file_format"]),
        file_size_bytes=int(row["file_size_bytes"]),
        uploaded_at=str(row["uploaded_at"]),
        total_points=int(row["total_points"]),
        x_min=float(row["x_min"]),
        x_max=float(row["x_max"]),
        y_min=float(row["y_min"]),
        y_max=float(row["y_max"]),
        z_min=float(row["z_min"]),
        z_max=float(row["z_max"]),
        bbox_length=float(row["bbox_length"]),
        bbox_width=float(row["bbox_width"]),
        bbox_height=float(row["bbox_height"]),
        has_rgb=bool(row["has_rgb"]),
        rendering_status=str(row["rendering_status"]),
        saved_at=str(row["saved_at"]),
    )


class UploadRepository:
    """Manages local SQLite initialization, insert/update, listing, and CSV export."""

    def __init__(self, db_path: Path | None = None, schema_path: Path | None = None) -> None:
        self._db_path = Path(db_path) if db_path is not None else get_database_path()
        self._schema_path = Path(schema_path) if schema_path is not None else get_schema_path()
        self._initialized = False

    @property
    def db_path(self) -> Path:
        return self._db_path

    def _connect(self) -> sqlite3.Connection:
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self._db_path), timeout=5.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    def initialize(self) -> None:
        """Create the database and ``uploads`` table from ``schema.sql`` if needed."""
        if not self._schema_path.exists():
            raise FileNotFoundError(f"Database schema file not found: {self._schema_path}")
        schema_sql = self._schema_path.read_text(encoding="utf-8")
        with closing(self._connect()) as conn:
            with conn:
                conn.executescript(schema_sql)
        self._initialized = True
        logger.info("Initialized SQLite database at '%s'.", self._db_path)

    def _ensure_initialized(self) -> None:
        if not self._initialized or not self._db_path.exists():
            self.initialize()

    def save_or_update(
        self,
        stats: PointCloudStats,
        rendering_status: RenderStatus | str,
        *,
        existing_id: int | None = None,
    ) -> tuple[int, str]:
        """Insert a new upload record, or update ``rendering_status`` for ``existing_id``.

        Returns ``(row_id, action)`` where ``action`` is ``"inserted"`` or ``"updated"``.
        """
        self._ensure_initialized()
        status_text = rendering_status.value if isinstance(rendering_status, RenderStatus) else str(rendering_status)
        saved_at = datetime.now().astimezone().isoformat(timespec="seconds")

        with closing(self._connect()) as conn:
            with conn:
                if existing_id is not None:
                    cur = conn.execute(
                        """
                        UPDATE uploads
                           SET rendering_status = ?,
                               saved_at = ?
                         WHERE id = ?
                        """,
                        (status_text, saved_at, int(existing_id)),
                    )
                    if cur.rowcount > 0:
                        logger.info(
                            "Updated upload record #%d (%s) -> rendering_status='%s'.",
                            existing_id,
                            stats.file_name,
                            status_text,
                        )
                        return int(existing_id), "updated"
                    # Row was deleted externally; fall through to clean INSERT.
                    logger.warning("Record #%d no longer exists; inserting a fresh row.", existing_id)

                cur = conn.execute(
                    """
                    INSERT INTO uploads (
                        file_name,
                        file_format,
                        file_size_bytes,
                        uploaded_at,
                        total_points,
                        x_min,
                        x_max,
                        y_min,
                        y_max,
                        z_min,
                        z_max,
                        bbox_length,
                        bbox_width,
                        bbox_height,
                        has_rgb,
                        rendering_status,
                        saved_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        stats.file_name,
                        stats.file_format.upper().lstrip("."),
                        int(stats.file_size_bytes),
                        stats.uploaded_at_iso,
                        int(stats.total_points),
                        float(stats.x_min),
                        float(stats.x_max),
                        float(stats.y_min),
                        float(stats.y_max),
                        float(stats.z_min),
                        float(stats.z_max),
                        float(stats.bbox_length),
                        float(stats.bbox_width),
                        float(stats.bbox_height),
                        1 if stats.has_rgb else 0,
                        status_text,
                        saved_at,
                    ),
                )
                row_id = int(cur.lastrowid)
                logger.info(
                    "Inserted upload record #%d (%s, %s, status='%s').",
                    row_id,
                    stats.file_name,
                    stats.file_format,
                    status_text,
                )
                return row_id, "inserted"

    def get_upload(self, row_id: int) -> UploadRecord | None:
        """Fetch a single upload record by primary key."""
        self._ensure_initialized()
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT * FROM uploads WHERE id = ?",
                (int(row_id),),
            ).fetchone()
        return _row_to_record(row) if row is not None else None

    def list_uploads(self, limit: int | None = None) -> list[UploadRecord]:
        """Return saved upload records ordered newest first."""
        self._ensure_initialized()
        with closing(self._connect()) as conn:
            if limit is not None:
                rows = conn.execute(
                    "SELECT * FROM uploads ORDER BY saved_at DESC, id DESC LIMIT ?",
                    (int(limit),),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM uploads ORDER BY saved_at DESC, id DESC"
                ).fetchall()
        return [_row_to_record(row) for row in rows]

    def export_csv(self, output_path: Path) -> int:
        """Export all saved records to a UTF-8 (BOM) CSV file for Excel compatibility.

        Returns the number of exported data rows.
        """
        records = self.list_uploads()
        output_path.parent.mkdir(parents=True, exist_ok=True)
        with output_path.open("w", newline="", encoding="utf-8-sig") as fh:
            writer = csv.writer(fh)
            writer.writerow(CSV_COLUMNS)
            for rec in records:
                writer.writerow(rec.as_csv_row())
        logger.info("Exported %d upload record(s) to '%s'.", len(records), output_path)
        return len(records)

