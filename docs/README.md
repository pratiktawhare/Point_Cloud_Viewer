# 3D Point Cloud Viewer — Technical Documentation

Desktop application for Windows developed for **Micro Integrated Semiconductor Systems Pvt. Ltd.**  
Opens large survey point clouds (`.ply`, `.las`, `.laz`, `.pcd`), renders them interactively in 3D with original RGB colors (or elevation fallback), computes full-resolution measurements, and persists records to a local SQLite database.

---

## 1. Setup & Running from Source

This project uses **`uv`** with a managed **Python 3.12** environment (not Microsoft Store Python).

```powershell
# 1. Install dependencies from the lockfile
uv sync

# 2. Launch the desktop app
uv run --no-sync python main.py

# 3. Optional: pass a file path directly
uv run --no-sync python main.py data/Road_Design_Charholi.ply

# 4. Run automated unit & integration tests
uv run --no-sync pytest -v

# 5. Re-export pinned requirements.txt
uv export --no-hashes --format requirements-txt --output-file requirements.txt
```

Alternative `pip` install from `requirements.txt` (64-bit Python 3.12 on Windows):
```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

---

## 2. Technologies & Key Versions

| Layer | Library | Version | Purpose |
|---|---|---|---|
| Runtime | CPython (64-bit, `uv` managed) | `3.12.15` | Core runtime |
| Desktop UI | `PySide6` | `6.12.1` | Qt 6 windowing, dark theme, threads, dialogs |
| 3D Engine | `pyvista` / `pyvistaqt` / `vtk` | `0.49.3` / `0.14.2` / `9.7.3` | OpenGL point cloud rendering, camera, picking, EDL |
| Numerics | `numpy` | `2.5.5` | Chunked binary reading, `float64 → float32` offset, stats |
| PLY Loader | Custom NumPy streaming + `plyfile` | `1.1.5` | Fast two-pass binary PLY + ASCII fallback |
| LAS / LAZ Loader | `laspy[lazrs]` | `2.7.0` / `0.8.2` | Streaming LAS/LAZ with parallel Rust decompression |
| PCD Loader | `open3d` (lazy-imported) | `0.20.0` | Reads `.pcd` only when needed to keep startup fast & light |
| Database | `sqlite3` (stdlib) | Built-in | Local parameterised persistence (`uploads` table) |
| Packaging | `pyinstaller` / Inno Setup 6 | `6.22.3` / `6.x` | One-folder `.exe` + Windows setup installer |
| Testing | `pytest` / `psutil` | `9.2.0` / `7.2.2` | Automated tests & RSS memory-leak soak testing |

---

## 3. Point Cloud Loading & Rendering Architecture

### Memory Efficiency (8 GB RAM Target)
- **Two-pass chunked streaming** (`500,000` points/chunk) for binary PLY and LAS/LAZ:
  - Pass 1 scans all finite coordinates in `float64` to compute exact bounds, `valid_count`, `skipped_invalid_points` (NaN/Inf), RGB availability/bit-depth, and the bounding-box center origin.
  - Pass 2 allocates the exact final `float32` positions and `uint8` RGB arrays **once**, filling them chunk-by-chunk with cooperative cancellation checks between chunks.
  - For the `8,614,648`-point sample (`221.82 MB` on disk), load time is **`~0.9–1.4 s`**, array buffers occupy **`123.23 MB`**, and Python peak allocation stays at **`155.20 MB`**.
- **Lazy Open3D import:** `open3d` is only imported when opening a `.pcd` file so PLY/LAS/LAZ workflows skip its ~42 MB baseline import overhead.
- **Release-before-load:** Previous VTK actors, meshes, and NumPy buffers are explicitly released and garbage-collected before starting a new file load. Verified via a 5× repeated full-sample soak test: post-warmup RSS delta (Cycle 2 → 5) was **`-1.2 MB`**.

### Large-Coordinate Precision (Zero Jitter)
UTM survey coordinates (e.g., `Y ≈ 2,062,000`) lose ~`0.125–0.25 m` precision if cast directly to `float32`.  
We subtract the exact `float64` bounding-box center **before** downcasting to `float32`:
- Local rendering: `p_local = float32(p_world - origin)` (max magnitude `±830.5 m` → `~0.06 mm` precision).
- Display / Output / Pick / Measure / DB: `p_world = float64(p_local) + origin`.

### Interactive Level of Detail (LOD)
- Two GPU actors stay uploaded: a preview subset (default **`1,500,000` points**, user-adjustable via **LOD**) and the full-resolution cloud (**`8,614,648` points**).
- Mouse drag, wheel zoom, or keyboard flight instantly flips visibility to the preview actor (zero mesh rebuild). A `300 ms` single-shot debounce timer restores full resolution automatically when idle.
- Flat unlit GL points (`render_points_as_spheres=False`, `lighting=False`) stay responsive on shared-memory Intel Iris Xe GPUs. Eye-Dome Lighting (**EDL**) is opt-in (off by default).
- All statistics, Output values, Pick coordinates, and Measure distances **always** use full-resolution valid points.

### Format Handling & Edge Cases
- **Missing RGB:** Renders with `turbo` elevation colormap and scalar bar; reports RGB as unavailable (`0` in DB).
- **16-bit LAS/LAZ RGB:** Automatically detected (`max > 255`) and scaled via `>> 8` to `uint8`.
- **Units:** Reads LAS/LAZ GeoTIFF GeoKeys (`VLR 34735`) and WKT CRS (`VLR 2112`); displays `m (assumed)` when no unit is specified.
- **NaN / Inf points:** Excluded from rendering and statistics; `total_points` counts valid finite points and displays skipped count separately with an amber warning banner.
- **Corrupt / empty / unsupported files:** Raises typed domain exceptions displayed in clear error dialogs, leaving the application usable.

---

## 4. Database Structure

- **Location:** `%LOCALAPPDATA%\PointCloudViewer\pointcloud.db` (auto-created on first run from [schema.sql](../app/database/schema.sql)).
- **Logs:** `%LOCALAPPDATA%\PointCloudViewer\logs\app.log` (rotating, 2 MB × 3 backups).
- **Security:** Every query uses parameterised `?` placeholders. `CHECK` constraints enforce uppercase dot-free formats (`PLY`, `LAS`, `LAZ`, `PCD`), boolean `has_rgb` (`0`/`1`), and non-negative counts/sizes/extents.
- **Duplicate protection / update-in-place:** Clicking **Send to Server** inserts one row for the active load (enabled immediately upon load with `rendering_status = "Not rendered"`) and disables the button. If `rendering_status` changes (e.g., to `"Rendered"` or `"Failed"`), **Send to Server** re-enables and **updates the same row** instead of inserting a duplicate.

### `uploads` Table Columns
`id`, `file_name`, `file_format`, `file_size_bytes`, `uploaded_at` (ISO 8601 w/ tz), `total_points`, `x_min`, `x_max`, `y_min`, `y_max`, `z_min`, `z_max`, `bbox_length` (`max(ΔX, ΔY)`), `bbox_width` (`min(ΔX, ΔY)`), `bbox_height` (`ΔZ`), `has_rgb`, `rendering_status`, `saved_at` (ISO 8601 w/ tz).

Indexes: `idx_uploads_saved_at (saved_at DESC)`, `idx_uploads_file_name (file_name)`.

---

## 5. Usage Guide

### Workflow
1. Click **Upload Point Cloud** → pick a `.ply`, `.las`, `.laz`, or `.pcd` file (loads in a background thread with progress and **Cancel**).
2. Click **Output** to inspect full-resolution statistics in the right panel.
3. Click **Render** to draw the interactive 3D point cloud (`Not rendered → Rendering → Rendered`).
4. Navigate using mouse or keyboard; use **Top / Front / Side / Iso**, **Color**, **Pt Size**, **LOD**, **EDL**, **Pick**, **Measure**, and **× Clear Markers** as needed.
5. Click **Send to Server** to persist the record locally in SQLite; click **Saved History** to view records and **Export CSV…** (UTF-8 with BOM for Excel).

### Navigation Controls
| Control | Action |
|---|---|
| Left-Drag (`Orbit` mode) | Rotate 360° around focal center (keeps `+Z` upright) |
| Right-Drag (any mode) / `Pan` mode / Middle / Shift+Drag | 1:1 cursor-locked horizontal & vertical pan |
| Mouse Wheel / `Zoom In` / `Zoom Out` | Smooth zoom matching wheel direction |
| Double-Click on cloud | Smoothly fly and recenter onto that point |
| `W` `A` `S` `D` or Arrow keys | Smooth horizontal flight across XY plane |
| `E` / `Q` (or `PgUp` / `PgDn`) | Move straight up / down along Z |
| Hold `Shift` + flight key | 2.2× faster flight speed |
| `R` / **Reset View** | Restore initial overview camera |
| `? Controls Guide` | Open full in-app guide dialog |

---

## 6. Rebuilding the Executable & Installer

```powershell
# 1. Build one-folder Windows executable (excludes data/)
uv run --no-sync pyinstaller --noconfirm installer/pointcloud_viewer.spec

# 2. Compile Inno Setup 6 installer
"C:\Users\prati\AppData\Local\Programs\Inno Setup 6\ISCC.exe" installer\setup.iss
```
Outputs:
- Executable folder: `dist\PointCloudViewer\PointCloudViewer.exe`
- Installer: `dist\installer\PointCloudViewer_Setup_1.0.0.exe`

---

## 7. Known Limitations
- **PCD write precision:** Standard PCL/Open3D binary PCD writers store coordinates as `float32`, which can introduce ~millimeter rounding on UTM-scale coordinates compared to `float64` PLY/LAS/LAZ.
- **Point picking latency:** Picking across `8.61M` unindexed points via `vtkPointPicker` takes `~140 ms` per click (brief wait cursor shown).
- **EDL performance:** Eye-Dome Lighting adds ~2.3× frame cost and is intentionally off by default for smooth Iris Xe interaction.
- **No remote server:** Per specification, **Send to Server** persists strictly to the local SQLite database.

---

## 8. Submission Checklist
- [x] Complete modular source code (`main.py`, `app/`)
- [x] Working Windows `.exe` (`dist/PointCloudViewer/PointCloudViewer.exe`)
- [x] Inno Setup Windows installer (`dist/installer/PointCloudViewer_Setup_1.0.0.exe`)
- [x] Required libraries bundled (VTK, PyVista, Open3D, PySide6, laspy, lazrs, NumPy)
- [x] Sample data excluded from Git and installer (`data/` never bundled)
- [x] Database schema (`app/database/schema.sql`)
- [x] Pinned `requirements.txt` (+ `pyproject.toml` and `uv.lock`)
- [x] Automated `pytest` suite (`16/16` passing) + 5× memory-soak verification
- [x] Documentation (`docs/README.md`, `docs/IMPLEMENTATION_PLAN.md`, `README.md`)
- [ ] Reviewer/candidate clean-PC check: install on a Windows PC or Windows Sandbox without Python, open `Road_Design_Charholi.ply`, verify buttons/numbers, save to DB, restart, confirm persistence.
