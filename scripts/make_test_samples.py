"""Generate small LAS, LAZ, PCD, and edge-case test samples from the main PLY.

Never modifies the source file ``data/Road_Design_Charholi.ply``.
All outputs are written to ``data/test_samples/`` (gitignored).
"""

from __future__ import annotations

import struct
from pathlib import Path

import laspy
import numpy as np
import open3d as o3d

from app.loaders.ply_loader import _parse_ply_header

SOURCE_PLY = Path("data/Road_Design_Charholi.ply")
OUT_DIR = Path("data/test_samples")
SUBSET_COUNT = 50_000


def _make_geokey_vlr(proj_linear_unit_code: int) -> laspy.VLR:
    """Create a minimal GeoTIFF GeoKeyDirectoryTag VLR specifying linear units."""
    # Header: KeyDirectoryVersion=1, KeyRevision=1, MinorRevision=0, NumberOfKeys=1
    # Key entry: ProjLinearUnitsGeoKey (3076), TIFFTagLocation=0, Count=1, Value_Offset=code
    payload = struct.pack("<HHHHHHHH", 1, 1, 0, 1, 3076, 0, 1, proj_linear_unit_code)
    vlr = laspy.VLR(user_id="LASF_Projection", record_id=34735, description="GeoKeyDirectoryTag")
    vlr.record_data = payload
    return vlr


def _read_ply_subset(source: Path, count: int) -> tuple[np.ndarray, np.ndarray]:
    """Read the first ``count`` vertices from the sample binary PLY."""
    header = _parse_ply_header(source)
    dtype = np.dtype([
        ("x", "<f8"),
        ("y", "<f8"),
        ("z", "<f8"),
        ("red", "<u1"),
        ("green", "<u1"),
        ("blue", "<u1"),
    ])
    with source.open("rb") as fh:
        fh.seek(header.header_end)
        data = np.fromfile(fh, dtype=dtype, count=count)
    xyz = np.column_stack((data["x"], data["y"], data["z"]))
    rgb = np.column_stack((data["red"], data["green"], data["blue"]))
    return xyz, rgb


def _write_binary_ply(path: Path, xyz: np.ndarray, rgb: np.ndarray) -> None:
    header = (
        "ply\n"
        "format binary_little_endian 1.0\n"
        f"element vertex {xyz.shape[0]}\n"
        "property double x\n"
        "property double y\n"
        "property double z\n"
        "property uchar red\n"
        "property uchar green\n"
        "property uchar blue\n"
        "end_header\n"
    ).encode("ascii")
    dtype = np.dtype([
        ("x", "<f8"),
        ("y", "<f8"),
        ("z", "<f8"),
        ("red", "<u1"),
        ("green", "<u1"),
        ("blue", "<u1"),
    ])
    arr = np.empty(xyz.shape[0], dtype=dtype)
    arr["x"] = xyz[:, 0]
    arr["y"] = xyz[:, 1]
    arr["z"] = xyz[:, 2]
    arr["red"] = rgb[:, 0]
    arr["green"] = rgb[:, 1]
    arr["blue"] = rgb[:, 2]
    with path.open("wb") as fh:
        fh.write(header)
        arr.tofile(fh)


def _create_las(
    path: Path,
    xyz: np.ndarray,
    rgb: np.ndarray | None,
    *,
    scale_16bit: bool = True,
    unit_code: int | None = None,
) -> None:
    point_format = 2 if rgb is not None else 0
    header = laspy.LasHeader(point_format=point_format, version="1.2")
    header.scales = np.array([0.001, 0.001, 0.001])
    header.offsets = np.floor(xyz.min(axis=0))
    if unit_code is not None:
        header.vlrs.append(_make_geokey_vlr(unit_code))

    las = laspy.LasData(header)
    las.x = xyz[:, 0]
    las.y = xyz[:, 1]
    las.z = xyz[:, 2]
    if rgb is not None:
        factor = 257 if scale_16bit else 1
        las.red = (rgb[:, 0].astype(np.uint16)) * factor
        las.green = (rgb[:, 1].astype(np.uint16)) * factor
        las.blue = (rgb[:, 2].astype(np.uint16)) * factor
    las.write(str(path))


def main() -> int:
    if not SOURCE_PLY.exists():
        raise FileNotFoundError(f"Source sample not found: {SOURCE_PLY}")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    xyz, rgb = _read_ply_subset(SOURCE_PLY, SUBSET_COUNT)
    print(f"Read {xyz.shape[0]:,} vertices from {SOURCE_PLY}")

    # 1. Reference PLY subset
    _write_binary_ply(OUT_DIR / "sample_subset.ply", xyz, rgb)

    # 2. LAS with 16-bit RGB + explicit metres GeoKey (9001)
    _create_las(OUT_DIR / "sample_subset.las", xyz, rgb, scale_16bit=True, unit_code=9001)

    # 3. LAS with 8-bit RGB range and no unit VLR (verifies 'm (assumed)')
    _create_las(OUT_DIR / "sample_subset_8bit_assumed.las", xyz, rgb, scale_16bit=False, unit_code=None)

    # 4. LAZ (compressed via lazrs) with 16-bit RGB + explicit feet GeoKey (9002)
    _create_las(OUT_DIR / "sample_subset.laz", xyz, rgb, scale_16bit=True, unit_code=9002)

    # 5. LAS without RGB channels (point format 0)
    _create_las(OUT_DIR / "sample_subset_no_rgb.las", xyz, None, unit_code=None)

    # 6. Binary PCD via Open3D (with RGB)
    pcd = o3d.geometry.PointCloud()
    pcd.points = o3d.utility.Vector3dVector(xyz)
    pcd.colors = o3d.utility.Vector3dVector(rgb.astype(np.float64) / 255.0)
    o3d.io.write_point_cloud(str(OUT_DIR / "sample_subset.pcd"), pcd, write_ascii=False)

    # 7. PLY with 2 injected NaN/Inf points (tests Decision #5)
    xyz_nan = np.vstack([xyz[:1000], [[np.nan, 0.0, 0.0], [1.0, np.inf, 2.0]]])
    rgb_nan = np.vstack([rgb[:1000], [[255, 0, 0], [0, 255, 0]]])
    _write_binary_ply(OUT_DIR / "sample_subset_with_nan.ply", xyz_nan, rgb_nan)

    for p in sorted(OUT_DIR.iterdir()):
        print(f"  created {p.name:<34} {p.stat().st_size:>10,} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
