<p align="center">
  <img src="assets/logo.png" alt="Micro Integrated Semiconductor Systems" height="68" />
</p>

<h1 align="center">3D Point Cloud Viewer</h1>

<p align="center">
  A Windows desktop application for opening, visualizing, measuring, and recording large-scale 3D survey point clouds (<strong>.ply, .las, .laz, .pcd</strong>).
  <br />
  Developed for the Python Developer Technical Assessment at <strong>Micro Integrated Semiconductor Systems Pvt. Ltd.</strong>
</p>

<p align="center">
  <img alt="Python" src="https://img.shields.io/badge/Python-3.12%20(64--bit)-3776AB?logo=python&logoColor=white" />
  <img alt="PySide6" src="https://img.shields.io/badge/GUI-PySide6%206.12-41CD52?logo=qt&logoColor=white" />
  <img alt="PyVista" src="https://img.shields.io/badge/3D-PyVista%20%2F%20VTK%209.7-0284C7" />
  <img alt="SQLite" src="https://img.shields.io/badge/Database-SQLite-003B57?logo=sqlite&logoColor=white" />
  <img alt="Platform" src="https://img.shields.io/badge/Platform-Windows%2010%2F11%20x64-0078D6?logo=windows&logoColor=white" />
  <img alt="Tests" src="https://img.shields.io/badge/Tests-16%20Passing-2ECC71" />
</p>

---

## Overview

**3D Point Cloud Viewer** is a production-style desktop tool built to stay smooth on modest Windows hardware (**8 GB RAM, integrated Intel Iris Xe graphics**) while handling real-world survey files containing **8.6+ million points**.

It loads point clouds in the background without freezing the interface, preserves sub-millimeter precision on large UTM coordinates, displays accurate original RGB colors (or elevation colormaps when RGB is absent), calculates full-resolution statistics, and saves upload records locally in SQLite with CSV export.

---

## Key Features

### Multi-Format Support & Robust Parsing
- **Supported formats:** `.ply` (binary little-endian, binary big-endian, ASCII), `.las`, `.laz` (parallel Rust decompression via `lazrs`), and `.pcd` (via lazy-imported Open3D).
- **16-bit LAS/LAZ RGB handling:** Automatically detects 16-bit color channels (`0–65535`) and scales them accurately to `uint8` (`0–255`).
- **Missing RGB fallback:** Renders points with a `turbo` elevation colormap and scalar bar while reporting RGB as unavailable.
- **Coordinate unit detection:** Reads linear units from LAS/LAZ GeoTIFF GeoKeys (`VLR 34735`) and WKT CRS headers (`VLR 2112`); displays `m (assumed)` when no unit metadata is present.
- **Data hygiene & error handling:** Excludes `NaN`/`Inf` points from statistics and rendering (showing the skipped count separately with a warning card) and cleanly handles corrupt, truncated, empty, unsupported, and out-of-memory files.

### High-Performance 3D Rendering & Navigation
- **Zero-jitter precision:** Subtracts an exact `float64` bounding-box center origin *before* converting coordinates to `float32` for GPU rendering, keeping precision near `~0.06 mm` on UTM-scale surveys (`Y ≈ 2,062,000`). Exact world coordinates are restored (`local + origin` in `float64`) for every displayed metric, pick, and measurement.
- **Interactive Level of Detail (LOD):** Renders a lighter preview subset (default `1,500,000` points, adjustable in the UI) while orbiting, panning, zooming, or flying, and automatically restores full resolution `300 ms` after motion stops.
- **Smooth navigation (mouse & keyboard):**
  - **Left-drag (`Orbit`):** Upright 360° orbit keeping `+Z` level so the horizon never rolls.
  - **Right-drag (any mode) / `Pan` mode / Middle-drag / `Shift+Left-drag`:** 1:1 cursor-locked horizontal and vertical panning.
  - **Mouse wheel & `Zoom In` / `Zoom Out` buttons:** Smooth dolly zoom matching wheel direction.
  - **Double-click:** Smoothly flies and recenters the camera onto any clicked point.
  - **Keyboard flight (60 Hz smooth held-key loop):** `W/A/S/D` or Arrow keys move horizontally, `E/Q` (`PgUp/PgDn`) move straight up/down, hold `Shift` for `2.2×` speed, and `R` resets the view.
- **Visualization & measurement tools:**
  - Camera presets (`Top`, `Front`, `Side`, `Iso`) and `Reset View`.
  - Color mode switching (`Original RGB` / `Elevation` with scalar bar).
  - Real-time point size adjustment (`1–8 px`) and opt-in **Eye-Dome Lighting (EDL)** toggle.
  - **Pick** mode showing real `float64` world coordinates (`X, Y, Z`) with an always-visible marker badge.
  - **Measure** mode calculating exact 3D Euclidean distance (`ΔX, ΔY, ΔZ`) between two points with floating `A`, `B`, and distance badges; **`× Clear Markers`** removes temporary annotations.
  - Toggleable translucent **FPS / Points Overlay** HUD and built-in **`? Controls Guide`**.

### Background Processing & Local Persistence
- **Non-blocking loading:** Runs on a dedicated `QThread` worker with throttled progress updates and cooperative chunk-level **Cancel**. Previous cloud memory is released before loading a new file.
- **Full-resolution Output panel:** Hidden until clicked; reports file name, format, file size, upload timestamp, valid point count, excluded `NaN`/`Inf` count, X/Y/Z ranges, min/max elevation, bounding-box **Length / Width / Height** (`Length = max(ΔX, ΔY)`, `Width = min(ΔX, ΔY)`, `Height = ΔZ`), RGB availability, and rendering status.
- **Local SQLite database (`uploads` table):** Auto-created on first run at `%LOCALAPPDATA%\PointCloudViewer\pointcloud.db` using `app/database/schema.sql`. All queries use parameterised `?` placeholders with `CHECK` constraints enforcing valid uppercase formats (`PLY`, `LAS`, `LAZ`, `PCD`), booleans, and non-negative values.
- **Update-in-place duplicate protection:** Clicking **Send to Server** saves immediately upon load (`Not rendered`) and disables the button. If the rendering status later changes (e.g., to `Rendered` or `Failed`), the button re-enables and updates the existing row instead of creating a duplicate.
- **History & CSV export:** Built-in **Saved History** viewer displaying all records with one-click UTF-8 (BOM) CSV export for Microsoft Excel.

---

## Verified Performance (`Road_Design_Charholi.ply`)

Tested against the company-provided sample dataset (not committed or bundled):

| Metric | Measured Result |
|---|---|
| File size | `232,595,706` bytes (`221.82 MB`) |
| Valid points | `8,614,648` (`0` NaN/Inf excluded) |
| Coordinate extents (X / Y / Z) | `613.429` / `1660.960` / `58.340 m (assumed)` |
| Bounding box (Length / Width / Height) | `1660.960` / `613.429` / `58.340 m (assumed)` |
| Streaming load time | `~0.86–1.39 s` |
| In-memory array footprint (`float32` + `uint8`) | `123.23 MB` |
| Peak Python allocation (`tracemalloc`) | `155.20 MB` |
| 5× repeated reload RSS plateau (Cycle 2 → 5) | `-1.2 MB` (no memory leak) |
| Automated test suite (`pytest`) | `16 passed` |
| Packaged one-folder build / Inno Setup installer | `683.1 MB` / `148.6 MB` |

---

## Technology Stack

| Layer | Technology | Version |
|---|---|---|
| Runtime & Packaging | CPython (64-bit, `uv` managed) | `3.12.15` |
| GUI Framework | `PySide6` (Qt 6) | `6.12.1` |
| 3D Rendering | `pyvista` / `pyvistaqt` / `vtk` | `0.49.3` / `0.14.2` / `9.7.3` |
| Array Processing | `numpy` | `2.5.5` |
| PLY Reader | Custom chunked NumPy streamer + `plyfile` | `1.1.5` |
| LAS / LAZ Reader | `laspy[lazrs]` | `2.7.0` / `0.8.2` |
| PCD Reader | `open3d` (lazy-imported) | `0.20.0` |
| Persistence | `sqlite3` (stdlib) | Built-in |
| Diagnostics & Tests | `psutil` / `pytest` | `7.2.2` / `9.2.0` |
| Executable & Installer | `pyinstaller` / Inno Setup 6 | `6.22.3` / `6.7.3` |

---

## Getting Started

### Option A — End Users (No Python Required)
1. Download and run **`PointCloudViewer_Setup_1.0.0.exe`** (from the release/submission link) to install with Desktop & Start Menu shortcuts and an uninstaller.
2. Launch **3D Point Cloud Viewer**, click **Upload Point Cloud**, select a `.ply`, `.las`, `.laz`, or `.pcd` file, then click **Render**.

*(A standalone portable zip of `PointCloudViewer.exe` and its bundled libraries is also provided for running without installation.)*

### Option B — Developers (Using `uv`)
```powershell
# Install exact locked dependencies into .venv
uv sync

# Launch the desktop application
uv run --no-sync python main.py

# Optionally open a file directly on startup
uv run --no-sync python main.py path/to/survey.ply

# Run the automated test suite
uv run --no-sync pytest -v
```

### Option C — Developers (Using `pip`)
```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

---

## Controls Quick Reference

| Input | Action |
|---|---|
| `Left-Drag` (`Orbit` mode) | Rotate 360° around focal center (horizon stays level) |
| `Right-Drag` (any mode) / `Pan` mode | 1:1 cursor-locked horizontal & vertical pan |
| `Middle-Drag` / `Shift+Left-Drag` | Alternative pan gesture |
| `Mouse Wheel` / `Zoom In` / `Zoom Out` | Smooth dolly zoom |
| `Double-Click` on cloud | Smoothly fly and focus onto that point |
| `W / A / S / D` or `Arrow Keys` | Smooth horizontal flight |
| `E / Q` or `PageUp / PageDown` | Move straight up / down (`+Z` / `-Z`) |
| Hold `Shift` + flight key | Move `2.2×` faster |
| `R` / `Reset View` | Return to the initial overview camera |
| `? Controls Guide` (top bar) | Open the full interactive in-app guide |

---

## Building from Source

```powershell
# 1. Export pinned requirements.txt from uv.lock
uv export --no-hashes --format requirements-txt --output-file requirements.txt

# 2. Build one-folder Windows executable (PyInstaller; excludes sample data)
uv run --no-sync pyinstaller --noconfirm installer/pointcloud_viewer.spec

# 3. Compile Windows Setup installer (requires Inno Setup 6)
"C:\Program Files (x86)\Inno Setup 6\ISCC.exe" installer\setup.iss
```

---

## Database Schema Summary

On first launch, the application initializes `%LOCALAPPDATA%\PointCloudViewer\pointcloud.db` from `app/database/schema.sql`. The `uploads` table records:

`id`, `file_name`, `file_format` (`PLY`/`LAS`/`LAZ`/`PCD`), `file_size_bytes`, `uploaded_at` (ISO 8601 with timezone), `total_points`, `x_min`, `x_max`, `y_min`, `y_max`, `z_min`, `z_max`, `bbox_length`, `bbox_width`, `bbox_height`, `has_rgb` (`0`/`1`), `rendering_status`, and `saved_at` (ISO 8601 with timezone).

---

## Notes & Known Limitations
- **Sample dataset excluded:** `Road_Design_Charholi.ply` is intentionally excluded from Git and the installer per submission guidelines. Open it locally via **Upload Point Cloud**.
- **No remote server:** **Send to Server** persists strictly to the local SQLite database.
- **PCD precision:** Standard binary PCD writers store coordinates in `float32`, which may show minor (~millimeter) rounding on large UTM coordinates compared to `float64` PLY/LAS/LAZ files.
- **Eye-Dome Lighting (EDL):** Adds ~`2.3×` frame render cost offscreen and is disabled by default so navigation remains smooth on integrated GPUs.
- **Detailed technical documentation:** See [`docs/README.md`](docs/README.md) and [`docs/IMPLEMENTATION_PLAN.md`](docs/IMPLEMENTATION_PLAN.md).
