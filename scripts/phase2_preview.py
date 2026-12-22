"""Minimal Qt window for Phase 2 testing and FPS/RAM benchmarking.

Interactive use (recommended on your laptop to verify mouse orbit/pan/zoom):
    uv run --no-sync python -m scripts.phase2_preview data/Road_Design_Charholi.ply

Automated benchmark + screenshot capture:
    uv run --no-sync python -m scripts.phase2_preview data/Road_Design_Charholi.ply --benchmark
"""

from __future__ import annotations

import argparse
import gc
import os
import sys
import time
from pathlib import Path

import psutil

from app.core.logging_config import setup_logging
from app.core.sampling import DEFAULT_LOD_BUDGET, SamplingMethod
from app.loaders.factory import load_point_cloud


def run_benchmark(file_path: Path, lod_budget: int, sampling: SamplingMethod, screenshot: Path | None) -> int:
    """Render preview and full resolution in an offscreen/hidden plotter and report FPS + RAM."""
    import pyvista as pv

    from app.rendering.manager import PointCloudSceneManager

    proc = psutil.Process()
    rss_start = proc.memory_info().rss / (1024 * 1024)

    t_load0 = time.perf_counter()
    cloud = load_point_cloud(file_path)
    t_load = time.perf_counter() - t_load0
    rss_loaded = proc.memory_info().rss / (1024 * 1024)

    plotter = pv.Plotter(off_screen=True, window_size=(1280, 720))
    manager = PointCloudSceneManager(
        plotter,
        lod_budget=lod_budget,
        sampling_method=sampling,
    )
    timings = manager.render_cloud(cloud)
    ren_win = plotter.ren_win
    # Measure first real OpenGL draw (initializes GL context and uploads 8.61M VBO)
    t_gl0 = time.perf_counter()
    ren_win.Render()
    timings["first_render_s"] = time.perf_counter() - t_gl0
    rss_rendered = proc.memory_info().rss / (1024 * 1024)

    # Save full-res overview screenshot
    if screenshot is not None:
        screenshot.parent.mkdir(parents=True, exist_ok=True)
        plotter.screenshot(str(screenshot))

    # Measure full-resolution camera-rotation frame time (15 real GL renders)
    full_times: list[float] = []
    plotter.camera.Azimuth(5.0)
    ren_win.Render()  # warm-up
    for _ in range(15):
        plotter.camera.Azimuth(6.0)
        t0 = time.perf_counter()
        ren_win.Render()
        full_times.append(time.perf_counter() - t0)
    full_avg_ms = (sum(full_times) / len(full_times)) * 1000.0
    full_fps = 1000.0 / full_avg_ms if full_avg_ms > 0 else 0.0

    # Measure preview LOD camera-rotation frame time (15 real GL renders)
    manager.set_preview_mode(True, render=False)
    ren_win.Render()  # warm-up upload of preview VBO
    prev_times: list[float] = []
    for _ in range(15):
        plotter.camera.Azimuth(6.0)
        t0 = time.perf_counter()
        ren_win.Render()
        prev_times.append(time.perf_counter() - t0)
    prev_avg_ms = (sum(prev_times) / len(prev_times)) * 1000.0
    prev_fps = 1000.0 / prev_avg_ms if prev_avg_ms > 0 else 0.0
    rss_peak = proc.memory_info().rss / (1024 * 1024)

    print("=" * 68)
    print(f"Benchmark File:   {cloud.stats.file_name} ({cloud.stats.total_points:,} valid pts)")
    print(f"Color Mode:       {manager.color_mode} (has_rgb={cloud.stats.has_rgb})")
    print(f"Sampling Method:  {sampling} (LOD budget={lod_budget:,}, actual preview={manager.displayed_points:,})")
    print(f"Load Time:        {t_load:.3f} s")
    print(f"Mesh Build Time:  {timings['mesh_build_s']:.3f} s")
    print(f"LOD Build Time:   {timings['lod_build_s']:.3f} s")
    print(f"First Render:     {timings['first_render_s']:.3f} s")
    print(f"Full-Res ({cloud.stats.total_points:,} pts): avg {full_avg_ms:.1f} ms/frame ({full_fps:.2f} FPS)")
    print(f"Preview  ({manager.displayed_points:,} pts): avg {prev_avg_ms:.1f} ms/frame ({prev_fps:.2f} FPS)")
    print(f"RSS Start:        {rss_start:.1f} MB")
    print(f"RSS After Load:   {rss_loaded:.1f} MB")
    print(f"RSS Rendered:     {rss_rendered:.1f} MB (peak {rss_peak:.1f} MB)")
    if screenshot is not None:
        print(f"Screenshot:       {screenshot} ({screenshot.stat().st_size:,} bytes)")
    print("=" * 68)

    manager.cleanup()
    plotter.close()
    cloud.release()
    del cloud, manager, plotter
    gc.collect()
    return 0


def run_interactive(file_path: Path, lod_budget: int, sampling: SamplingMethod) -> int:
    """Launch a minimal Qt window embedding the interactive 3D viewport."""
    os.environ.setdefault("QT_API", "pyside6")
    from PySide6.QtWidgets import (
        QHBoxLayout,
        QLabel,
        QMainWindow,
        QPushButton,
        QSpinBox,
        QVBoxLayout,
        QWidget,
    )
    from PySide6.QtWidgets import QApplication

    from app.rendering.widget import PointCloudViewport

    app = QApplication(sys.argv)
    window = QMainWindow()
    window.setWindowTitle(f"Phase 2 Render Check — {file_path.name}")
    window.resize(1280, 760)

    central = QWidget()
    root_layout = QVBoxLayout(central)
    root_layout.setContentsMargins(8, 8, 8, 8)
    root_layout.setSpacing(6)

    bar = QHBoxLayout()
    btn_reset = QPushButton("Reset View")
    btn_zin = QPushButton("Zoom In")
    btn_zout = QPushButton("Zoom Out")
    lbl_budget = QLabel("LOD Budget:")
    spin_budget = QSpinBox()
    spin_budget.setRange(50_000, 10_000_000)
    spin_budget.setSingleStep(100_000)
    spin_budget.setValue(lod_budget)
    btn_apply_budget = QPushButton("Apply Budget")
    lbl_status = QLabel("Loading...")
    bar.addWidget(btn_reset)
    bar.addWidget(btn_zin)
    bar.addWidget(btn_zout)
    bar.addSpacing(12)
    bar.addWidget(lbl_budget)
    bar.addWidget(spin_budget)
    bar.addWidget(btn_apply_budget)
    bar.addStretch(1)
    bar.addWidget(lbl_status)
    root_layout.addLayout(bar)

    viewport = PointCloudViewport(lod_budget=lod_budget, sampling_method=sampling)
    root_layout.addWidget(viewport, stretch=1)
    window.setCentralWidget(central)

    state = {"displayed": 0, "total": 0, "preview": False, "fps": 0.0}

    def update_label() -> None:
        mode = "PREVIEW" if state["preview"] else "FULL"
        lbl_status.setText(
            f"{mode} | {state['displayed']:,} / {state['total']:,} pts | {state['fps']:.1f} FPS"
        )

    def on_display(displayed: int, total: int, is_preview: bool) -> None:
        state["displayed"] = displayed
        state["total"] = total
        state["preview"] = is_preview
        update_label()

    def on_fps(fps: float) -> None:
        state["fps"] = fps
        update_label()

    viewport.display_changed.connect(on_display)
    viewport.fps_updated.connect(on_fps)
    btn_reset.clicked.connect(viewport.reset_view)
    btn_zin.clicked.connect(viewport.zoom_in)
    btn_zout.clicked.connect(viewport.zoom_out)
    btn_apply_budget.clicked.connect(lambda: viewport.set_lod_budget(spin_budget.value()))

    window.show()
    cloud = load_point_cloud(file_path)
    viewport.render_cloud(cloud, lod_budget=lod_budget, sampling_method=sampling)

    def on_about_to_quit() -> None:
        viewport.close_safely()
        cloud.release()

    app.aboutToQuit.connect(on_about_to_quit)
    return app.exec()


def main() -> int:
    setup_logging()
    parser = argparse.ArgumentParser(description="Phase 2 rendering check and benchmark.")
    parser.add_argument("file", type=Path, help="Point cloud file to render.")
    parser.add_argument("--lod-budget", type=int, default=DEFAULT_LOD_BUDGET)
    parser.add_argument("--sampling", choices=("voxel", "random"), default="random")
    parser.add_argument("--benchmark", action="store_true", help="Run offscreen FPS/RAM benchmark.")
    parser.add_argument("--screenshot", type=Path, default=None, help="Save screenshot in benchmark mode.")
    args = parser.parse_args()

    if args.benchmark:
        return run_benchmark(args.file, args.lod_budget, args.sampling, args.screenshot)
    return run_interactive(args.file, args.lod_budget, args.sampling)


if __name__ == "__main__":
    raise SystemExit(main())
