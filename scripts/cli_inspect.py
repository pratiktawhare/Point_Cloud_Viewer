"""CLI verification tool for Phase 1: inspect point clouds, timing, and peak RAM.

Usage:
    uv run python scripts/cli_inspect.py data/Road_Design_Charholi.ply
    uv run python scripts/cli_inspect.py --all-samples
"""

from __future__ import annotations

import argparse
import gc
import sys
import time
import tracemalloc
from pathlib import Path

import psutil

from app.core.logging_config import setup_logging
from app.core.statistics import format_file_size
from app.loaders.factory import load_point_cloud

# Reference numbers from specification (for verification comparison only — NEVER used by app).
_CHARHOLI_EXPECTED = {
    "file_size_bytes": 232_595_706,
    "total_points": 8_614_648,
    "x_min": 386956.814,
    "x_max": 387570.243,
    "y_min": 2060363.915,
    "y_max": 2062024.875,
    "z_min": 569.620,
    "z_max": 627.960,
    "bbox_length": 1660.960,
    "bbox_width": 613.429,
    "bbox_height": 58.340,
}


def inspect_file(path: Path, verify_charholi: bool = False) -> None:
    """Load one file, print stats + load time + peak RAM, then release memory."""
    proc = psutil.Process()
    gc.collect()
    rss_before_mb = proc.memory_info().rss / (1024 * 1024)

    tracemalloc.start()
    t0 = time.perf_counter()
    cloud = load_point_cloud(path)
    elapsed_s = time.perf_counter() - t0
    _curr_py, peak_py_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    rss_after_mb = proc.memory_info().rss / (1024 * 1024)
    s = cloud.stats
    array_mb = cloud.array_memory_bytes / (1024 * 1024)
    peak_py_mb = peak_py_bytes / (1024 * 1024)

    print("=" * 72)
    print(f"File:           {s.file_name} ({s.file_format})")
    print(f"File size:      {s.file_size_bytes:,} bytes ({format_file_size(s.file_size_bytes)})")
    print(f"Valid points:   {s.total_points:,}")
    print(f"Skipped NaN/Inf:{s.skipped_invalid_points:,}")
    print(f"RGB available:  {s.has_rgb} (colors dtype: {cloud.colors.dtype if cloud.colors is not None else 'None'})")
    print(f"Units:          {s.unit_label} (assumed={s.unit_assumed})")
    print(f"Origin offset:  ({cloud.origin[0]:.3f}, {cloud.origin[1]:.3f}, {cloud.origin[2]:.3f}) [float64]")
    print(f"X range:        {s.x_min:.3f} to {s.x_max:.3f} (extent {s.x_extent:.3f} {s.unit_label})")
    print(f"Y range:        {s.y_min:.3f} to {s.y_max:.3f} (extent {s.y_extent:.3f} {s.unit_label})")
    print(f"Z range:        {s.z_min:.3f} to {s.z_max:.3f} (extent {s.z_extent:.3f} {s.unit_label})")
    print(f"BBox L/W/H:     {s.bbox_length:.3f} / {s.bbox_width:.3f} / {s.bbox_height:.3f} {s.unit_label}")
    print(f"Local pos range:min={cloud.positions.min(axis=0)}, max={cloud.positions.max(axis=0)} [float32]")
    print(f"Load time:      {elapsed_s:.3f} s")
    print(f"Array memory:   {array_mb:.2f} MB (positions + colors + origin)")
    print(f"Py peak alloc:  {peak_py_mb:.2f} MB (tracemalloc)")
    print(f"Process RSS:    {rss_before_mb:.1f} MB -> {rss_after_mb:.1f} MB (delta {rss_after_mb - rss_before_mb:+.1f} MB)")

    if verify_charholi:
        print("\n--- Verification vs Reference Facts (tolerance 0.001) ---")
        checks = [
            ("file_size_bytes", s.file_size_bytes, _CHARHOLI_EXPECTED["file_size_bytes"], 0),
            ("total_points", s.total_points, _CHARHOLI_EXPECTED["total_points"], 0),
            ("x_min", s.x_min, _CHARHOLI_EXPECTED["x_min"], 0.001),
            ("x_max", s.x_max, _CHARHOLI_EXPECTED["x_max"], 0.001),
            ("y_min", s.y_min, _CHARHOLI_EXPECTED["y_min"], 0.001),
            ("y_max", s.y_max, _CHARHOLI_EXPECTED["y_max"], 0.001),
            ("z_min", s.z_min, _CHARHOLI_EXPECTED["z_min"], 0.001),
            ("z_max", s.z_max, _CHARHOLI_EXPECTED["z_max"], 0.001),
            ("bbox_length", s.bbox_length, _CHARHOLI_EXPECTED["bbox_length"], 0.001),
            ("bbox_width", s.bbox_width, _CHARHOLI_EXPECTED["bbox_width"], 0.001),
            ("bbox_height", s.bbox_height, _CHARHOLI_EXPECTED["bbox_height"], 0.001),
        ]
        all_ok = True
        for name, actual, expected, tol in checks:
            ok = abs(actual - expected) <= tol
            all_ok = all_ok and ok
            status = "PASS" if ok else "FAIL"
            print(f"  [{status}] {name:<16} actual={actual}  expected={expected}")
        if not all_ok:
            raise AssertionError("Charholi reference verification FAILED!")

    # Confirm round-trip precision on a corner point
    reconstructed = cloud.world_coordinates(cloud.positions[0])
    print(f"Sample pt[0]:   world=({reconstructed[0]:.4f}, {reconstructed[1]:.4f}, {reconstructed[2]:.4f})")

    cloud.release()
    del cloud
    gc.collect()


def main() -> int:
    setup_logging()
    parser = argparse.ArgumentParser(description="Inspect point cloud files from the CLI.")
    parser.add_argument("files", nargs="*", help="Point cloud file paths to inspect.")
    parser.add_argument("--all-samples", action="store_true", help="Inspect generated test samples.")
    parser.add_argument("--verify-charholi", action="store_true", help="Assert exact match with reference facts.")
    args = parser.parse_args()

    targets: list[tuple[Path, bool]] = []
    if args.all_samples:
        sample_dir = Path("data/test_samples")
        for p in sorted(sample_dir.iterdir()):
            if p.is_file():
                targets.append((p, False))
    for f in args.files:
        p = Path(f)
        targets.append((p, args.verify_charholi or p.name == "Road_Design_Charholi.ply"))

    if not targets:
        parser.print_help()
        return 1

    # Also prove loaders have zero Qt/VTK/PyVista imports
    forbidden = [m for m in ("PySide6", "vtk", "pyvista", "pyvistaqt") if m in sys.modules]
    for path, verify in targets:
        inspect_file(path, verify_charholi=verify)

    forbidden_after = [m for m in ("PySide6", "vtk", "pyvista", "pyvistaqt") if m in sys.modules]
    print("=" * 72)
    print(f"UI/VTK imports before={forbidden}, after={forbidden_after}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
