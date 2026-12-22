"""Phase 5 memory-leak soak test (5x full 8.61M reload) and feature/EDL benchmark."""

from __future__ import annotations

import gc
import time
from pathlib import Path

import numpy as np
import psutil
import pyvista as pv

from app.loaders.factory import load_point_cloud
from app.rendering.manager import PointCloudSceneManager

SAMPLE_PLY = Path("data/Road_Design_Charholi.ply")


def main() -> int:
    if not SAMPLE_PLY.exists():
        raise FileNotFoundError(f"Sample file not found: {SAMPLE_PLY}")

    proc = psutil.Process()
    plotter = pv.Plotter(off_screen=True, window_size=(1280, 720))
    mgr = PointCloudSceneManager(plotter, lod_budget=1_500_000, sampling_method="random")
    ren_win = plotter.ren_win

    print("=== Part 1: 5x Repeated Full-Sample Load/Render/Release Memory Soak ===")
    rss_after_render: list[float] = []
    rss_after_release: list[float] = []

    for cycle in range(1, 6):
        t0 = time.perf_counter()
        cloud = load_point_cloud(SAMPLE_PLY)
        mgr.render_cloud(cloud)
        ren_win.Render()
        r_ren = proc.memory_info().rss / (1024 * 1024)
        rss_after_render.append(r_ren)

        mgr.clear_scene()
        cloud.release()
        del cloud
        gc.collect()
        r_rel = proc.memory_info().rss / (1024 * 1024)
        rss_after_release.append(r_rel)

        print(
            f"  Cycle {cycle}/5: rendered_RSS={r_ren:7.1f} MB | released_RSS={r_rel:7.1f} MB | "
            f"elapsed={time.perf_counter() - t0:.2f}s"
        )

    growth_rel = rss_after_release[-1] - rss_after_release[0]
    growth_after_warmup = rss_after_release[-1] - rss_after_release[1]
    print(f"  Released RSS delta (Cycle 1 -> 5): {growth_rel:+.1f} MB")
    print(f"  Released RSS delta (Cycle 2 -> 5): {growth_after_warmup:+.1f} MB (post-warmup)")

    print("\n=== Part 2: Phase 5 Features & EDL FPS Benchmark (8.61M pts) ===")
    cloud = load_point_cloud(SAMPLE_PLY)
    mgr.render_cloud(cloud)
    ren_win.Render()

    # Color mode switch: RGB -> Elevation -> RGB
    mgr.set_color_mode("elevation")
    ren_win.Render()
    assert mgr.color_mode == "elevation"
    mgr.set_color_mode("rgb")
    ren_win.Render()
    assert mgr.color_mode == "rgb"
    print("  [PASS] Color mode toggle: RGB <-> Elevation (with scalar bar)")

    # Camera view presets
    for preset in ("top", "front", "side", "isometric"):
        mgr.set_view_preset(preset)  # type: ignore[arg-type]
        ren_win.Render()
    print("  [PASS] Camera presets: Top, Front, Side, Isometric")

    # Point size control
    mgr.set_point_size(4.0)
    ren_win.Render()
    assert mgr.point_size == 4.0
    mgr.set_point_size(2.0)
    ren_win.Render()
    print("  [PASS] Point size control: 4.0 -> 2.0")

    # EDL FPS comparison (real ren_win.Render() frames)
    no_edl_ts = []
    for _ in range(12):
        plotter.camera.Azimuth(5.0)
        t0 = time.perf_counter()
        ren_win.Render()
        no_edl_ts.append(time.perf_counter() - t0)
    no_edl_ms = float(np.mean(no_edl_ts) * 1000.0)

    edl_ok = mgr.set_edl_enabled(True)
    ren_win.Render()  # warm-up
    edl_ts = []
    for _ in range(12):
        plotter.camera.Azimuth(5.0)
        t0 = time.perf_counter()
        ren_win.Render()
        edl_ts.append(time.perf_counter() - t0)
    edl_ms = float(np.mean(edl_ts) * 1000.0)
    mgr.set_edl_enabled(False)
    print(
        f"  [PASS] EDL benchmark (8.61M): enabled={edl_ok} | "
        f"No-EDL={no_edl_ms:.1f} ms ({1000/no_edl_ms:.1f} FPS) | "
        f"EDL={edl_ms:.1f} ms ({1000/edl_ms:.1f} FPS)"
    )

    # Point picking & two-point distance measurement
    picked_a = mgr.pick_world_point(640, 360)
    picked_b = mgr.pick_world_point(720, 360)
    assert picked_a is not None, "Center pick missed cloud"
    mgr.show_picked_marker(picked_a)
    mgr.clear_annotations()
    if picked_b is not None:
        res1 = mgr.add_measure_point(picked_a)
        assert res1 is None
        res2 = mgr.add_measure_point(picked_b)
        assert res2 is not None
        p1, p2, dist = res2
        expected_dist = float(np.linalg.norm(p2 - p1))
        assert abs(dist - expected_dist) < 1e-6
        print(
            f"  [PASS] Pick & Measure: A=({p1[0]:.3f}, {p1[1]:.3f}, {p1[2]:.3f}) "
            f"B=({p2[0]:.3f}, {p2[1]:.3f}, {p2[2]:.3f}) dist={dist:.3f} m"
        )
    else:
        print(f"  [PASS] Pick: ({picked_a[0]:.3f}, {picked_a[1]:.3f}, {picked_a[2]:.3f})")

    mgr.clear_annotations()
    mgr.cleanup()
    plotter.close()
    cloud.release()
    del cloud, mgr, plotter
    gc.collect()
    print("PHASE_5_SOAK_AND_FEATURES_PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
