# Implementation Plan: 3D Point Cloud Visualization Desktop Application (Windows)

**Role / Context:** First-round technical task for Python Developer at **Micro Integrated Semiconductor Systems Pvt. Ltd.**  
**Target Deadline:** 24 December 2026, EOD (current local time: 22 December 2026, ~13:55 IST — ~2.5 days remaining)  
**Target Machine:** Windows 64-bit, 8 GB RAM, Intel Iris Xe (shared GPU memory)  
**Python & Packaging:** `uv` with managed Python (`3.12` first, fallback to `3.11` if Phase 1 compatibility/PyInstaller smoke test fails) — **not** Microsoft Store Python  
**Sample Data (unmodified, untracked, unbundled):** `data/Road_Design_Charholi.ply` — verified on disk at `232,595,706` bytes  
**Company Logo (unmodified):** `assets/logo.png` — verified on disk (`6,420` bytes; white background with cyan, amber/gold, and charcoal swoosh/text)

> **Environment Checks Performed (Read-Only):**
> - `data/Road_Design_Charholi.ply` is present (`232,595,706` bytes).
> - `assets/logo.png` is present (`6,420` bytes).
> - Microsoft Store Python 3.12 exists on PATH, **which we will NOT use**. We will use `uv`'s managed Python (`uv python install 3.12` + `uv venv --python 3.12 --managed-python`).
> - Inno Setup 6 (`iscc`) is not yet installed; **it will be installed by the user before Phase 6** and does not block Phases 1–5.

---

## 1. Confirmed Decisions

| # | Topic | Decision |
|---|---|---|
| 1 | Python & tooling | Use `uv` (already installed) with its own **managed Python** (not MS Store Python). Try **Python 3.12** first (`uv python install 3.12`, `uv venv --python 3.12 --managed-python`). In Phase 1 **before building anything else**, verify package installation, imports (`PySide6`, `VTK`, `pyvistaqt`, `Open3D`, `laspy`, `lazrs`), and a small **PyInstaller test build** containing them. If any step fails because of Python 3.12 with no simple fix, switch to **Python 3.11** via `uv` and report why. Use `uv add` and `uv run`, keep `pyproject.toml` and `uv.lock`, and export `requirements.txt` via `uv export`. |
| 2 | Inno Setup 6 | User will install Inno Setup 6 before Phase 6. Remind the user at the end of Phase 5 / start of Phase 6. Absence does not block Phases 1–5. |
| 3 | `Send to Server` | Enabled as soon as a file finishes loading successfully (`rendering_status = "Not rendered"`). Saves the current `rendering_status`. If `rendering_status` later changes (e.g., to `"Rendered"` or `"Failed"`) and the user clicks again, **UPDATE** that upload's existing DB row instead of inserting a duplicate. Disable while the current status is already saved. |
| 4 | Units | Show metres, labelled `m (assumed)` when the file does not state units. If a LAS/LAZ header specifies another unit (or explicitly specifies metres), parse and display that unit. |
| 5 | NaN / Inf points | Exclude NaN/Inf points from both rendering and statistics. `total_points` = valid (finite) points; display the skipped invalid count separately with a warning whenever `> 0`. |
| 6 | DB `file_format` | Store uppercase without the dot: `PLY`, `LAS`, `LAZ`, `PCD`. |
| 7 | Logo badge | Place unmodified `assets/logo.png` inside a clean rounded white badge on the dark top bar. |
| 8 | Plan location | Saved both as the session artifact and in `docs/IMPLEMENTATION_PLAN.md`. |

---

## 2. Architecture & Project Structure

Clean separation between **UI**, **background workers**, **pure-Python loaders/core**, **rendering**, and **SQLite persistence**. Loaders, statistics, and database code have zero Qt/VTK imports so they can be CLI-tested and unit-tested independently.

```text
PointCloudViewer/
├── pyproject.toml               # uv project config & dependencies
├── uv.lock                      # Locked dependency graph (reproducible builds)
├── requirements.txt             # Exported via `uv export` (pinned versions)
├── main.py                      # Entry point: logging setup, Qt app, high-DPI, main window
├── assets/
│   ├── logo.png                 # Company logo (unmodified, shown inside rounded white badge)
│   └── app.ico                  # App icon for exe & installer (Phase 6)
├── data/
│   ├── Road_Design_Charholi.ply # Sample survey (NEVER modified, committed, or bundled)
│   └── test_samples/            # Small generated .las/.laz/.pcd subset files (Phase 1, gitignored)
├── app/
│   ├── __init__.py
│   ├── core/
│   │   ├── models.py            # PointCloudData, PointCloudStats, RenderStatus enum, LoadResult
│   │   ├── statistics.py        # Full-resolution float64 statistics + bbox calculation
│   │   ├── sampling.py          # Spatially even LOD preview indexing (voxel / stratified)
│   │   ├── workers.py           # QThread workers (progress signal, cooperative cancel)
│   │   ├── logging_config.py    # Rotating file log (%LOCALAPPDATA%\PointCloudViewer\logs\) + console
│   │   └── exceptions.py        # Typed domain errors (UnsupportedFormat, CorruptFile, etc.)
│   ├── loaders/
│   │   ├── base.py              # BaseLoader ABC, chunk/progress/cancel callback protocol
│   │   ├── factory.py           # Extension dispatch (.ply, .las, .laz, .pcd) + validation
│   │   ├── ply_loader.py        # Chunked streaming binary/ASCII PLY reader (NumPy / plyfile)
│   │   ├── las_loader.py        # Chunked laspy[lazrs] reader (8/16-bit RGB + header unit detection)
│   │   └── pcd_loader.py        # Lazy-imported Open3D PCD reader (float64 offset before float32)
│   ├── rendering/
│   │   ├── manager.py           # PyVista/VTK scene manager, LOD swap, color modes, EDL, picking
│   │   └── widget.py            # QtInteractor wrapper embedded in central pane
│   ├── database/
│   │   ├── schema.sql           # DDL for `uploads` table (created on first run)
│   │   ├── repository.py        # Parameterised SQLite insert/update/query + CSV export
│   │   └── paths.py             # Resolves %LOCALAPPDATA%\PointCloudViewer\pointcloud.db
│   └── ui/
│       ├── main_window.py       # Layout assembly, state machine, button enable/disable rules
│       ├── theme.py             # Dark professional QSS theme (cyan/amber accents from logo)
│       ├── output_panel.py      # Collapsible right panel displaying all required metrics
│       ├── history_dialog.py    # Saved DB records viewer + CSV export button
│       └── overlays.py          # Optional HUD overlay for FPS / displayed & total points
├── scripts/
│   ├── verify_env_build.py      # Phase 1 Gate 0: import checks + PyInstaller smoke test helper
│   ├── cli_inspect.py           # Phase 1 CLI verification tool (timing, peak RAM, stats)
│   └── make_test_samples.py     # Generates small .las, .laz, .pcd from sample subset
├── tests/
│   ├── test_loaders.py          # All 4 formats + corrupt/empty/missing-RGB/16-bit/NaN/units
│   ├── test_statistics.py       # Full-res accuracy, Length/Width/Height, origin offset math
│   ├── test_database.py         # Schema creation, insert/update-in-place, SQL injection safety
│   └── test_memory_soak.py      # Repeated load/release leak check (5× sample reload)
├── docs/
│   ├── IMPLEMENTATION_PLAN.md   # This document
│   └── README.md                # Setup, stack, rendering/LOD, DB schema, usage, limitations
└── installer/
    ├── pointcloud_viewer.spec   # PyInstaller one-folder spec (VTK, Open3D, lazrs, assets, schema.sql)
    └── setup.iss                # Inno Setup installer script (shortcuts, uninstaller, no sample data)
```

---

## 3. Core Technical Design Decisions

### 3.1 Precision & Memory Budget (8.61M points on 8 GB RAM)

The sample file `Road_Design_Charholi.ply` contains `8,614,648` points with `double x, y, z` and `uchar r, g, b` (`27` bytes/point + ~`210` byte header = `232,595,706` bytes).

| Component | Calculation | Memory |
|---|---|---|
| Raw `positions` (`float32`, N × 3) | `8,614,648 × 12 B` | **~103.4 MB** |
| Raw `colors` (`uint8`, N × 3) | `8,614,648 × 3 B` | **~25.8 MB** |
| `origin` (`float64`, 3) | `3 × 8 B` | **24 B** |
| LOD preview index array (`uint32`, 1.5M pts) | `1,500,000 × 4 B` | **~6.0 MB** |
| Preview `PolyData` + VBO | 1.5M pts (flat points) | **~45–70 MB** |
| Full-res `PolyData` + VBO (when idle) | 8.61M pts (flat points; benchmark vertex cells) | **~250–380 MB** |
| Python + PySide6 + VTK baseline | Lazy-import `open3d` only for `.pcd` | **~180–260 MB** |

- **Origin Offset Strategy:** Compute `origin` in `float64` (exact full-cloud bbox center `(min + max) / 2.0`), then subtract in `float64` **before** casting to `float32`:
  $$\mathbf{p}_{\text{local}} = \text{float32}(\mathbf{p}_{\text{world}} - \mathbf{origin})$$
  For the Charholi Y extent (`1660.960 m`), centered coords stay within `±830.5 m`, giving ~`0.06 mm` `float32` precision (vs. ~`0.25 m` jitter without offset). For all UI displays, Output stats, point picking, and database records:
  $$\mathbf{p}_{\text{world}} = \text{float64}(\mathbf{p}_{\text{local}}) + \mathbf{origin}$$
- **Two-Pass Chunked Streaming (PLY & LAS/LAZ):**
  - Chunk size: `500,000` points/chunk (~13.5 MB).
  - Pass 1: Scan coordinates in `float64`; filter out NaN/Inf points (counting `skipped_invalid_points`); accumulate exact `min`, `max`, `valid_count`, `origin`, and RGB availability.
  - Pass 2: Pre-allocate exact `positions (valid_count, 3) float32` and `colors (valid_count, 3) uint8` once; fill chunk-by-chunk with cooperative cancellation checks between chunks.
  - Result: **zero full-cloud `float64` allocation** in RAM, exact full-resolution statistics over valid points, and fast cancellation.
- **Units Detection (LAS/LAZ):**
  - Inspect LAS/LAZ header VLRs/CRS (GeoKey `ProjLinearUnitsGeoKey` / `VerticalUnitsGeoKey` or WKT `UNIT[...]` via `laspy` header metadata).
  - If an explicit unit is found (e.g., `ft`, `US survey ft`, `m`), display it directly (e.g., `ft`, `US ft`, `m`).
  - For PLY, PCD, or LAS/LAZ files without stated units, display `m (assumed)`.
- **Open3D Lazy Import:** Only `import open3d` inside `pcd_loader.py` when loading a `.pcd` file so startup RAM and launch time stay lean. Still explicitly included in PyInstaller specs.
- **Memory Release Protocol:** Before loading a new file, detach/remove VTK actors, release `PolyData` / mapper references, clear `PointCloudData` arrays, reset `current_upload_row_id = None`, and call `gc.collect()`.

### 3.2 Level of Detail (LOD) & Rendering on Intel Iris Xe

- **Flat GL points** (not spheres — spheres overwhelm shared-memory Iris Xe shaders at millions of points).
- **Spatially even preview** (default `1,500,000` points, user-adjustable budget):
  - Prefer voxel-grid / stratified spatial sampling (fallback benchmarked against deterministic shuffled sampling if compute time exceeds ~0.5 s).
  - Active during mouse drag / zoom / orbit / wheel events; swaps to **full resolution** via single-shot debounce timer (`~250–350 ms` after interaction stops).
  - Status bar displays real FPS and `Displayed / Total` points (e.g., `1,500,000 / 8,614,648` while moving, `8,614,648 / 8,614,648` when idle).
- **16-bit LAS/LAZ colors:** Detect if max channel value `> 255` (standard 16-bit `0–65535`) and scale via `(val >> 8).astype(np.uint8)`.
- **Missing RGB fallback:** Store `has_rgb = False`, `colors = None`, render using elevation colormap (Z mapped to `turbo` / `viridis`), report RGB as `Unavailable` in Output and `0` in DB.
- **Vertex-cell overhead watch item:** Measure PyVista `PolyData` vertex connectivity overhead (`vtkIdType` = 8 B × 2 per point ≈ 138 MB for 8.61M points) vs lightweight `vtkPolyData` setup in Phase 2 and pick the leanest reliable approach.

### 3.3 Threading & UI State Machine

- **Never block the UI thread:** Loading runs on a worker `QThread` emitting `progress(percent, stage_text)`, `finished(LoadResult)`, `failed(error_title, user_message)`, and `cancelled()`.
- **Main-thread rule:** Only the main thread creates, modifies, or destroys Qt widgets and VTK/PyVista objects.
- **State Machine (button enable/disable):**

| App State | Upload | Render | Reset / Zoom | Output | Send to Server | Cancel |
|---|---|---|---|---|---|---|
| Empty / Initial | Enabled | Disabled | Disabled | Disabled | Disabled | Hidden |
| Loading | Disabled | Disabled | Disabled | Disabled | Disabled | Enabled |
| Loaded (`Not rendered`) | Enabled | Enabled | Disabled | Enabled | Enabled | Hidden |
| Rendering (`Rendering`) | Disabled | Disabled | Disabled | Enabled | Disabled | Hidden |
| Rendered (`Rendered`) | Enabled | Disabled | Enabled | Enabled | Enabled if unsaved or status changed | Hidden |
| Failed Render (`Failed`) | Enabled | Enabled (retry) | Disabled | Enabled | Enabled if unsaved or status changed | Hidden |
| Failed / Cancelled Load | Enabled | Disabled | Disabled | Disabled | Disabled | Hidden |

### 3.4 UI Layout & Theme

- **Top Bar:** Unmodified `assets/logo.png` inside a crisp **rounded white badge** (keeping dark charcoal text & swoosh sharp on dark theme) + application title.
- **Left Panel:** `Upload Point Cloud`, `Render`, `Reset View`, `Zoom In`, `Zoom Out`, `Output`, `Send to Server` (+ Phase 5 controls cleanly grouped: View presets, Color mode, Point size, EDL toggle, Pick/Measure, LOD budget).
- **Center Viewport:** Embedded PyVista `QtInteractor` occupying most of the window.
- **Right Panel (hidden until `Output` clicked):** File name, format, total points (valid), skipped NaN/Inf warning (if `> 0`), X/Y/Z ranges with unit (`m (assumed)` or header unit), min & max elevation, bbox Length / Width / Height, RGB availability, file size, rendering status.
- **Bottom Status Bar:** Current state, progress bar + Cancel button (shown during load), FPS, `Displayed / Total` points.
- **Theme Palette:** Dark slate canvas (`#14181F` / `#1B212C`), neutral text (`#E6EDF3`), cyan (`#00A9CE`) primary accent and muted amber (`#D9A426`) highlight inspired by the Micro Integrated logo.

### 3.5 Database Design (`%LOCALAPPDATA%\PointCloudViewer\pointcloud.db`)

Auto-created on first run from `app/database/schema.sql`. All queries use parameterised `?` placeholders.

```sql
CREATE TABLE IF NOT EXISTS uploads (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    file_name        TEXT    NOT NULL,
    file_format      TEXT    NOT NULL CHECK (file_format IN ('PLY', 'LAS', 'LAZ', 'PCD')),
    file_size_bytes  INTEGER NOT NULL CHECK (file_size_bytes >= 0),
    uploaded_at      TEXT    NOT NULL, -- ISO 8601 with timezone offset
    total_points     INTEGER NOT NULL CHECK (total_points >= 0),
    x_min            REAL    NOT NULL,
    x_max            REAL    NOT NULL,
    y_min            REAL    NOT NULL,
    y_max            REAL    NOT NULL,
    z_min            REAL    NOT NULL,
    z_max            REAL    NOT NULL,
    bbox_length      REAL    NOT NULL CHECK (bbox_length >= 0),
    bbox_width       REAL    NOT NULL CHECK (bbox_width >= 0),
    bbox_height      REAL    NOT NULL CHECK (bbox_height >= 0),
    has_rgb          INTEGER NOT NULL CHECK (has_rgb IN (0, 1)),
    rendering_status TEXT    NOT NULL,
    saved_at         TEXT    NOT NULL  -- ISO 8601 with timezone offset
);

CREATE INDEX IF NOT EXISTS idx_uploads_saved_at ON uploads (saved_at DESC);
CREATE INDEX IF NOT EXISTS idx_uploads_file_name ON uploads (file_name);
```

- **Insert vs. Update-in-place (Decision #3):**
  - First click of `Send to Server` for a loaded file runs `INSERT` and stores `current_upload_row_id` and `last_saved_status`.
  - Button disables while `rendering_status == last_saved_status`.
  - When `rendering_status` changes (e.g., `Not rendered` → `Rendered` or `Failed`), `Send to Server` re-enables; clicking it runs `UPDATE uploads SET rendering_status = ?, saved_at = ? WHERE id = ?` (zero duplicate rows for the same upload!).
  - Loading a new file resets `current_upload_row_id = None` and `last_saved_status = None`.
- **CSV export:** From History window via Python's `csv` module (UTF-8 with BOM for clean Excel compatibility).

---

## 4. Six-Phase Execution Plan

> Rule: Each phase starts **only** after the user explicitly types `START PHASE <number>`. Each phase ends with tests, real numbers, manual verification steps, known issues, and a key-decisions interview explanation — then STOPS.

### Phase 1 — Environment Smoke Test, Setup & Data Loading
- **Gate 0 (BEFORE building any application code — Decision #1):**
  1. Run `uv python install 3.12` and `uv venv --python 3.12 --managed-python`.
  2. Initialize `pyproject.toml`, add dependencies via `uv add` (`numpy`, `plyfile`, `laspy[lazrs]`, `open3d`, `PySide6`, `pyvista`, `pyvistaqt`, `psutil`, and dev deps `pytest`, `pyinstaller`).
  3. Verify every import under `uv run`: `PySide6`, `vtk`, `pyvista`, `pyvistaqt`, `open3d`, `laspy`, `lazrs`.
  4. Build and run a minimal **PyInstaller smoke-test executable** importing all of those libraries to confirm Python 3.12 compatibility.
  5. If any step fails because of Python 3.12 with no simple fix, switch to **Python 3.11** with `uv` (`uv python install 3.11`, `uv venv --python 3.11 --managed-python`), re-verify, and clearly report why.
  6. Export `requirements.txt` via `uv export`.
- **Application Tasks:**
  1. Create project structure, `logging_config.py`, `exceptions.py`, `models.py`.
  2. Implement `statistics.py` (exact `float64` full-cloud stats; `Length = max(ΔX, ΔY)`, `Width = min(ΔX, ΔY)`, `Height = ΔZ`).
  3. Implement `base.py`, `factory.py`, `ply_loader.py` (chunked streaming + origin offset + NaN/Inf filter), `las_loader.py` (chunked `laspy[lazrs]`, 8/16-bit RGB, header unit detection), `pcd_loader.py` (lazy Open3D + NaN/Inf filter).
  4. Handle corrupt/empty files, unsupported formats, missing RGB, NaN/Inf values, `MemoryError`.
  5. Write `scripts/make_test_samples.py` to generate small `.las`, `.laz`, `.pcd` (plus missing-RGB and 16-bit RGB test files) from a subset of the sample.
  6. Write `scripts/cli_inspect.py` to verify all 4 formats, compare full sample numbers against verified facts, and report load time & peak RAM.
- **Exit Gate:** `uv` env + PyInstaller smoke test pass, all 4 formats load, full PLY stats match verified facts exactly, zero Qt/VTK imports in `app/loaders/`.

### Phase 2 — Core 3D Rendering
- **Goal:** Smooth, jitter-free, interactive 3D rendering of all 8.61M points in a minimal Qt window.
- **Tasks:**
  1. Implement `app/core/sampling.py` (spatially even LOD preview indexing, configurable budget defaulting to `1,500,000`).
  2. Implement `app/rendering/manager.py` and `app/rendering/widget.py` (`QtInteractor` wrapper).
  3. Render original RGB colors (or elevation colormap when `has_rgb` is `False`) using `float32` origin-shifted coordinates.
  4. Wire interactive LOD switching (preview on drag/zoom/wheel, full-res after debounce when idle).
  5. Implement 360° orbit, pan, zoom, `Reset View`, fixed-step `Zoom In` / `Zoom Out` matching mouse-wheel direction.
  6. Benchmark full 8,614,648 points on Intel Iris Xe: measure vertex-cell overhead, FPS (preview vs full-res), render time, and peak RSS; tune default LOD budget if needed.
- **Exit Gate:** Full sample renders with accurate colors & zero jitter; rotate, zoom, pan, and reset work; real FPS & RAM numbers recorded.

### Phase 3 — Complete UI & Background Loading
- **Goal:** Production-quality dark-themed desktop UI with responsive background loading, Cancel, and full Output metrics.
- **Tasks:**
  1. Implement `app/ui/theme.py` (dark slate theme + cyan/amber accents + rounded white badge for unmodified `assets/logo.png`).
  2. Implement `app/core/workers.py` (`QThread` worker with progress %, stage text, cooperative cancel, safe cleanup).
  3. Build `app/ui/main_window.py` with Top Bar, Left Button Panel, Central 3D Viewport, collapsible Right Output Panel, Bottom Status Bar (state, progress + Cancel, FPS, displayed/total points).
  4. Wire full button state machine (`Not rendered` -> `Rendering` -> `Rendered` / `Failed`).
  5. Display units (`m (assumed)` or LAS/LAZ header unit) and NaN/Inf skipped count warning when `> 0`.
  6. Clear user-facing error dialogs for corrupt/empty/unsupported/OOM files, leaving the app usable after any error or cancel.
- **Exit Gate:** UI stays responsive during 8.61M load, Cancel aborts cleanly and frees partial memory, every required Output item displays exact values.

### Phase 4 — Local SQLite Database
- **Goal:** Persistent local records matching the Output panel, insert/update-in-place protection, and History viewer with CSV export.
- **Tasks:**
  1. Write `app/database/schema.sql`, `paths.py` (`%LOCALAPPDATA%\PointCloudViewer\pointcloud.db`), and `repository.py` (parameterised queries, auto-init on first run, insert + update-by-id on status change).
  2. Wire `Send to Server`: enabled immediately after successful load; saves current `rendering_status`; updates the existing upload row if clicked again after status changes; disables while current status is already saved; shows clear confirmation message (stating local SQLite storage and whether inserted or updated).
  3. Build `app/ui/history_dialog.py` (table of saved records + CSV export + refresh).
  4. Test insert, status-change update (no duplicate row!), duplicate-click prevention, reading back, and restart persistence.
- **Exit Gate:** Saved DB row matches Output panel field-for-field, status updates edit the same row instead of duplicating, survives full app restart, CSV opens cleanly.

### Phase 5 — Advanced Features, Automated Tests & Hardening
- **Goal:** Interview-grade capabilities, automated test suite, and memory-leak verification without slowing core interaction.
- **Tasks:**
  1. Color modes toggle: `RGB` vs `Elevation` (with scalar bar option).
  2. Camera view presets: `Top`, `Front`, `Side`, `Isometric`.
  3. `Point Size` slider/spinbox and `Eye-Dome Lighting (EDL)` toggle (measure FPS impact on Iris Xe; drop/warn if too slow).
  4. Point picking showing real world coordinates (`local + origin` in `float64`) and two-point Euclidean distance measurement (with unit label).
  5. In-viewport FPS & point count HUD overlay toggle.
  6. Adjustable LOD point budget control.
  7. Write `pytest` suites: `test_loaders.py`, `test_statistics.py`, `test_database.py`.
  8. Run 5× repeated load/release memory-soak test on the full 8.61M sample; log RSS after each cycle and confirm no steady upward trend.
  9. Drop any feature that materially degrades Iris Xe responsiveness and document why.
  10. **Reminder:** Remind the user to install **Inno Setup 6** before typing `START PHASE 6`.
- **Exit Gate:** All automated tests pass; 5× load/release RAM plateaus; core interaction stays smooth.

### Phase 6 — Packaging, Installer & Documentation
- **Prerequisite:** Inno Setup 6 installed by user.
- **Goal:** Self-contained Windows `.exe` + Inno Setup installer tested without Python.
- **Tasks:**
  1. Re-export final `requirements.txt` via `uv export` (matching `uv.lock`).
  2. Create `installer/pointcloud_viewer.spec` (PyInstaller one-folder mode). Explicitly collect: `pyvista`, `pyvistaqt`, `vtk`, `open3d` DLLs/data, `laspy` + `lazrs`, `PySide6` plugins, `assets/logo.png`, `app/database/schema.sql`. Ensure `data/` is **excluded**.
  3. Create `installer/setup.iss` (Inno Setup 6: Desktop + Start Menu shortcuts, uninstaller, DB stored in `%LOCALAPPDATA%` so non-admin users work cleanly).
  4. Write `docs/README.md` covering: setup (`uv` workflow), technologies & versions, rendering/LOD/origin-offset method, database structure, usage guide, known limitations, and submission checklist.
  5. Test the built `.exe` and installed app on a clean Windows PC or Windows Sandbox without Python on PATH: open `Road_Design_Charholi.ply`, inspect stats, render, test buttons, save to DB, restart, confirm DB row persists.
- **Exit Gate:** Installer builds cleanly, installed app runs independently of Python, opens sample, saves to DB, and uninstalls cleanly.

---

## 5. Risk Register & Mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| Python 3.12 incompatibility with Open3D / VTK / PyInstaller | High | Phase 1 Gate 0 runs imports + PyInstaller smoke test first; automatic fallback to `uv` managed Python 3.11 if needed. |
| Peak RAM spike during 8.61M load or VTK vertex cells | High | Two-pass chunked streaming, float64->float32 origin offset per chunk, lazy Open3D import, benchmark vertex-cell overhead in Phase 2. |
| Iris Xe slowdown with EDL or 8.61M full-res | Medium | Flat GL points, LOD 1.5M preview during motion, debounce full-res switch, EDL opt-in toggle. |
| PyInstaller missing native DLLs (`vtk`, `open3d`, `lazrs`) | High | One-folder build, explicit hidden imports + `collect_data_files`/`collect_dynamic_libs`, clean smoke test in Phase 1 & full clean-PC test in Phase 6. |
| Tight deadline (24 Dec 2026 EOD) | Medium | Keep Phases 1–4 rock-solid by end of 23 Dec; keep Phase 5 focused so Phase 6 gets full clean-PC testing on 24 Dec. |

---

## 6. Key Verification Numbers (Reference Only — Never Hardcoded)

From `data/Road_Design_Charholi.ply`:
- File size: `232,595,706` bytes
- Point count: `8,614,648`
- Properties: `double x, y, z; uchar red, green, blue`
- X: `386956.814` to `387570.243` (extent `613.429` -> **Width**)
- Y: `2060363.915` to `2062024.875` (extent `1660.960` -> **Length**)
- Z: `569.620` to `627.960` (extent `58.340` -> **Height**)
