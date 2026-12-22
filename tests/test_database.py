"""Automated tests for local SQLite schema, repository CRUD, and CSV export."""

from __future__ import annotations

import csv
import sqlite3
from datetime import datetime
from pathlib import Path

import numpy as np
import pytest

from app.core.models import RenderStatus
from app.core.statistics import build_point_cloud_stats
from app.database.repository import UploadRepository


def _sample_stats(name: str = "Road_Design_Charholi.ply", fmt_ext: str = ".ply"):
    return build_point_cloud_stats(
        file_path=Path(f"{Path(name).stem}{fmt_ext}"),
        file_size_bytes=232_595_706,
        min_vals=np.array([386956.814, 2060363.915, 569.620]),
        max_vals=np.array([387570.243, 2062024.875, 627.960]),
        valid_count=8_614_648,
        skipped_invalid_points=0,
        has_rgb=True,
        uploaded_at=datetime.fromisoformat("2026-12-22T14:30:00+05:30"),
    )


def test_insert_update_in_place_and_restart(tmp_path: Path) -> None:
    db_path = tmp_path / "pc.db"
    repo = UploadRepository(db_path=db_path)
    repo.initialize()
    assert db_path.exists()

    stats = _sample_stats()
    row_id, action = repo.save_or_update(stats, RenderStatus.NOT_RENDERED)
    assert action == "inserted"
    assert row_id == 1

    # Status change updates the same row instead of inserting a duplicate (Decision #3)
    updated_id, update_action = repo.save_or_update(stats, RenderStatus.RENDERED, existing_id=row_id)
    assert update_action == "updated"
    assert updated_id == row_id

    # Simulate app restart with fresh repository instance
    repo2 = UploadRepository(db_path=db_path)
    records = repo2.list_uploads()
    assert len(records) == 1
    rec = records[0]
    assert rec.file_name == "Road_Design_Charholi.ply"
    assert rec.file_format == "PLY"
    assert rec.file_size_bytes == 232_595_706
    assert rec.total_points == 8_614_648
    assert rec.bbox_length == pytest.approx(1660.960)
    assert rec.bbox_width == pytest.approx(613.429)
    assert rec.bbox_height == pytest.approx(58.340)
    assert rec.has_rgb is True
    assert rec.rendering_status == "Rendered"


def test_missing_existing_id_falls_back_to_insert(tmp_path: Path) -> None:
    repo = UploadRepository(db_path=tmp_path / "pc.db")
    row_id, action = repo.save_or_update(_sample_stats(), RenderStatus.RENDERED, existing_id=999)
    assert action == "inserted"
    assert row_id == 1


def test_check_constraints_and_sql_injection_safety(tmp_path: Path) -> None:
    db_path = tmp_path / "pc.db"
    repo = UploadRepository(db_path=db_path)
    repo.initialize()

    # Uppercase-without-dot constraint rejects '.ply'
    conn = sqlite3.connect(str(db_path))
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO uploads (file_name, file_format, file_size_bytes, uploaded_at, "
            "total_points, x_min, x_max, y_min, y_max, z_min, z_max, "
            "bbox_length, bbox_width, bbox_height, has_rgb, rendering_status, saved_at) "
            "VALUES ('bad', '.ply', 1, 't', 1, 0,0,0,0,0,0, 0,0,0, 1, 'Not rendered', 't')"
        )
    conn.close()

    evil = build_point_cloud_stats(
        file_path=Path("road'; DROP TABLE uploads; --.las"),
        file_size_bytes=100,
        min_vals=np.array([0.0, 0.0, 0.0]),
        max_vals=np.array([1.0, 2.0, 3.0]),
        valid_count=10,
        skipped_invalid_points=0,
        has_rgb=False,
    )
    row_id, action = repo.save_or_update(evil, RenderStatus.NOT_RENDERED)
    assert action == "inserted"
    fetched = repo.get_upload(row_id)
    assert fetched is not None
    assert fetched.file_name == "road'; DROP TABLE uploads; --.las"
    assert fetched.file_format == "LAS"
    assert fetched.has_rgb is False


def test_csv_export_utf8_bom(tmp_path: Path) -> None:
    repo = UploadRepository(db_path=tmp_path / "pc.db")
    repo.save_or_update(_sample_stats(), RenderStatus.RENDERED)
    csv_path = tmp_path / "export.csv"
    count = repo.export_csv(csv_path)
    assert count == 1
    assert csv_path.read_bytes().startswith(b"\xef\xbb\xbf")
    with csv_path.open("r", encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 1
    assert rows[0]["file_format"] == "PLY"
    assert rows[0]["total_points"] == "8614648"
    assert rows[0]["rendering_status"] == "Rendered"
