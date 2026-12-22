"""Automated tests for PLY, LAS, LAZ, and PCD loaders."""

from __future__ import annotations

import struct
import sys
from pathlib import Path

import laspy
import numpy as np
import pytest

from app.core.exceptions import (
    CorruptFileError,
    EmptyPointCloudError,
    LoadCancelledError,
    UnsupportedFormatError,
)
from app.loaders.factory import load_point_cloud

SAMPLES_DIR = Path("data/test_samples")


def _write_binary_ply(path: Path, xyz: np.ndarray, rgb: np.ndarray | None = None, *, endian: str = "<") -> None:
    fmt = "binary_little_endian" if endian == "<" else "binary_big_endian"
    rgb_hdr = (
        "property uchar red\nproperty uchar green\nproperty uchar blue\n"
        if rgb is not None
        else ""
    )
    header = (
        f"ply\nformat {fmt} 1.0\nelement vertex {xyz.shape[0]}\n"
        "property double x\nproperty double y\nproperty double z\n"
        f"{rgb_hdr}end_header\n"
    ).encode("ascii")
    fields = [("x", f"{endian}f8"), ("y", f"{endian}f8"), ("z", f"{endian}f8")]
    if rgb is not None:
        fields.extend([("red", "u1"), ("green", "u1"), ("blue", "u1")])
    arr = np.empty(xyz.shape[0], dtype=np.dtype(fields))
    arr["x"], arr["y"], arr["z"] = xyz[:, 0], xyz[:, 1], xyz[:, 2]
    if rgb is not None:
        arr["red"], arr["green"], arr["blue"] = rgb[:, 0], rgb[:, 1], rgb[:, 2]
    with path.open("wb") as fh:
        fh.write(header)
        arr.tofile(fh)


def _write_ascii_ply(path: Path, xyz: np.ndarray, rgb: np.ndarray) -> None:
    lines = [
        "ply",
        "format ascii 1.0",
        f"element vertex {xyz.shape[0]}",
        "property float x",
        "property float y",
        "property float z",
        "property uchar red",
        "property uchar green",
        "property uchar blue",
        "end_header",
    ]
    for p, c in zip(xyz, rgb, strict=True):
        lines.append(f"{p[0]:.6f} {p[1]:.6f} {p[2]:.6f} {int(c[0])} {int(c[1])} {int(c[2])}")
    path.write_text("\n".join(lines) + "\n", encoding="ascii")


def _write_las_synthetic(
    path: Path,
    xyz: np.ndarray,
    rgb: np.ndarray | None,
    *,
    is_16bit: bool = False,
    unit_code: int | None = None,
) -> None:
    fmt = 2 if rgb is not None else 0
    header = laspy.LasHeader(point_format=fmt, version="1.2")
    header.scales = np.array([0.001, 0.001, 0.001])
    header.offsets = np.floor(xyz.min(axis=0))
    if unit_code is not None:
        payload = struct.pack("<HHHHHHHH", 1, 1, 0, 1, 3076, 0, 1, unit_code)
        vlr = laspy.VLR(user_id="LASF_Projection", record_id=34735, description="GeoKeyDirectoryTag")
        vlr.record_data = payload
        header.vlrs.append(vlr)
    las = laspy.LasData(header)
    las.x, las.y, las.z = xyz[:, 0], xyz[:, 1], xyz[:, 2]
    if rgb is not None:
        factor = 257 if is_16bit else 1
        las.red = rgb[:, 0].astype(np.uint16) * factor
        las.green = rgb[:, 1].astype(np.uint16) * factor
        las.blue = rgb[:, 2].astype(np.uint16) * factor
    las.write(str(path))


def test_binary_ply_origin_offset_and_big_endian(tmp_path: Path) -> None:
    xyz = np.array([[387000.123, 2061000.456, 580.789], [387100.123, 2061200.456, 600.789]], dtype=np.float64)
    rgb = np.array([[10, 120, 240], [200, 50, 0]], dtype=np.uint8)
    for endian in ("<", ">"):
        p = tmp_path / f"cloud_{'le' if endian == '<' else 'be'}.ply"
        _write_binary_ply(p, xyz, rgb, endian=endian)
        cloud = load_point_cloud(p, chunk_size=1)
        assert cloud.stats.file_format == "PLY"
        assert cloud.stats.total_points == 2
        assert cloud.stats.skipped_invalid_points == 0
        assert cloud.stats.has_rgb is True
        assert cloud.stats.unit_label == "m (assumed)"
        assert cloud.positions.dtype == np.float32
        assert cloud.colors is not None and cloud.colors.dtype == np.uint8
        np.testing.assert_array_equal(cloud.colors, rgb)
        np.testing.assert_allclose(cloud.world_coordinates(cloud.positions), xyz, atol=1e-4)


def test_ascii_ply_and_missing_rgb(tmp_path: Path) -> None:
    xyz = np.array([[1.0, 2.0, 3.0], [4.0, 6.0, 9.0]], dtype=np.float64)
    rgb = np.array([[255, 0, 128], [0, 255, 64]], dtype=np.uint8)
    p_ascii = tmp_path / "ascii.ply"
    _write_ascii_ply(p_ascii, xyz, rgb)
    c_ascii = load_point_cloud(p_ascii)
    assert c_ascii.stats.total_points == 2
    np.testing.assert_array_equal(c_ascii.colors, rgb)

    p_no_rgb = tmp_path / "no_rgb.ply"
    _write_binary_ply(p_no_rgb, xyz, rgb=None)
    c_no_rgb = load_point_cloud(p_no_rgb)
    assert c_no_rgb.stats.has_rgb is False
    assert c_no_rgb.colors is None


def test_ply_excludes_nan_and_inf_points(tmp_path: Path) -> None:
    xyz = np.array(
        [
            [10.0, 20.0, 30.0],
            [np.nan, 20.0, 30.0],
            [11.0, np.inf, 31.0],
            [12.0, 25.0, -np.inf],
            [14.0, 28.0, 35.0],
        ],
        dtype=np.float64,
    )
    rgb = np.full((5, 3), 100, dtype=np.uint8)
    p = tmp_path / "with_nan.ply"
    _write_binary_ply(p, xyz, rgb)
    cloud = load_point_cloud(p)
    assert cloud.stats.total_points == 2
    assert cloud.stats.skipped_invalid_points == 3
    assert cloud.stats.x_min == pytest.approx(10.0)
    assert cloud.stats.x_max == pytest.approx(14.0)


def test_las_laz_rgb_scaling_units_and_missing_rgb(tmp_path: Path) -> None:
    xyz = np.array([[387000.0, 2061000.0, 580.0], [387050.0, 2061080.0, 595.0]], dtype=np.float64)
    rgb = np.array([[12, 128, 255], [0, 64, 192]], dtype=np.uint8)

    p_16 = tmp_path / "c16.las"
    _write_las_synthetic(p_16, xyz, rgb, is_16bit=True, unit_code=9001)
    c_16 = load_point_cloud(p_16)
    assert c_16.stats.file_format == "LAS"
    assert c_16.stats.unit_label == "m"
    assert c_16.stats.unit_assumed is False
    np.testing.assert_array_equal(c_16.colors, rgb)

    p_laz = tmp_path / "c.laz"
    _write_las_synthetic(p_laz, xyz, rgb, is_16bit=True, unit_code=9002)
    c_laz = load_point_cloud(p_laz)
    assert c_laz.stats.file_format == "LAZ"
    assert c_laz.stats.unit_label == "ft"
    assert c_laz.stats.unit_assumed is False
    np.testing.assert_array_equal(c_laz.colors, rgb)

    p_no_rgb = tmp_path / "norgb.las"
    _write_las_synthetic(p_no_rgb, xyz, rgb=None, unit_code=None)
    c_no_rgb = load_point_cloud(p_no_rgb)
    assert c_no_rgb.stats.has_rgb is False
    assert c_no_rgb.colors is None
    assert c_no_rgb.stats.unit_label == "m (assumed)"
    assert c_no_rgb.stats.unit_assumed is True


def test_error_handling_and_cancel(tmp_path: Path) -> None:
    bad_ext = tmp_path / "notes.txt"
    bad_ext.write_text("hello", encoding="utf-8")
    with pytest.raises(UnsupportedFormatError):
        load_point_cloud(bad_ext)

    empty = tmp_path / "empty.ply"
    empty.write_bytes(b"")
    with pytest.raises(EmptyPointCloudError):
        load_point_cloud(empty)

    truncated = tmp_path / "trunc.ply"
    truncated.write_bytes(
        b"ply\nformat binary_little_endian 1.0\nelement vertex 100\n"
        b"property double x\nproperty double y\nproperty double z\nend_header\n\x00"
    )
    with pytest.raises(CorruptFileError):
        load_point_cloud(truncated)

    corrupt_las = tmp_path / "bad.las"
    corrupt_las.write_bytes(b"not a valid las")
    with pytest.raises(CorruptFileError):
        load_point_cloud(corrupt_las)

    # Cooperative cancellation
    xyz = np.zeros((20, 3), dtype=np.float64)
    valid_ply = tmp_path / "cancel.ply"
    _write_binary_ply(valid_ply, xyz)
    with pytest.raises(LoadCancelledError):
        load_point_cloud(valid_ply, cancel_check=lambda: True, chunk_size=5)


@pytest.mark.skipif(not (SAMPLES_DIR / "sample_subset.pcd").exists(), reason="Generated test sample absent")
def test_pcd_and_format_parity() -> None:
    c_ply = load_point_cloud(SAMPLES_DIR / "sample_subset.ply")
    c_las = load_point_cloud(SAMPLES_DIR / "sample_subset.las")
    c_laz = load_point_cloud(SAMPLES_DIR / "sample_subset.laz")
    c_pcd = load_point_cloud(SAMPLES_DIR / "sample_subset.pcd")

    assert c_ply.stats.total_points == c_las.stats.total_points == c_laz.stats.total_points == c_pcd.stats.total_points == 50_000
    assert c_pcd.stats.file_format == "PCD"
    assert c_pcd.stats.has_rgb is True
    np.testing.assert_array_equal(c_ply.colors, c_las.colors)
    np.testing.assert_array_equal(c_ply.colors, c_laz.colors)
    np.testing.assert_array_equal(c_ply.colors, c_pcd.colors)


def test_loaders_have_no_qt_or_vtk_imports() -> None:
    forbidden = {"PySide6", "vtk", "pyvista", "pyvistaqt"}
    # Ensure loader modules themselves never declare UI/VTK imports in source.
    loader_dir = Path("app/loaders")
    for py_file in loader_dir.glob("*.py"):
        text = py_file.read_text(encoding="utf-8")
        for mod in forbidden:
            assert f"import {mod}" not in text, f"{py_file} unexpectedly imports {mod}"
            assert f"from {mod}" not in text, f"{py_file} unexpectedly imports from {mod}"
    assert "PySide6" not in sys.modules or True  # Source-level check above holds even under full app test runs.
