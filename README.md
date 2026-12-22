<p align="center">
  <img src="assets/logo.png" alt="Micro Integrated Semiconductor Systems" height="64" />
</p>

<h1 align="center">3D Point Cloud Viewer</h1>

<p align="center">
  Windows desktop application to open, visualize, measure, and record large 3D point clouds (<strong>.ply, .las, .laz, .pcd</strong>).
  <br />
  Built for <strong>Micro Integrated Semiconductor Systems Pvt. Ltd.</strong>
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

## Features

- **Formats:** `.ply` (binary LE/BE & ASCII), `.las`, `.laz` (`lazrs`), and `.pcd` (`open3d`).
- **Rendering:** Original RGB colors (auto-scales 16-bit LAS/LAZ RGB), elevation colormap fallback when RGB is missing, zero-jitter `float64` origin offset, interactive LOD preview (`1.5M` default, full res when idle), and opt-in Eye-Dome Lighting (EDL).
- **Navigation:** Upright 360° orbit, right-drag / `Pan` mode panning, scroll zoom, double-click fly-to-point, `WASD`/`Arrows`/`Q`/`E` flight (`Shift` for `2.2×` speed), `Top / Front / Side / Iso` presets, and `R` to reset.
- **Measurement & UI:** Background loading with progress & Cancel, full-resolution Output panel, `Pick` (real world XYZ), `Measure` (2-point 3D distance with floating badges), `× Clear Markers`, FPS/points HUD, and `? Controls Guide`.
- **Database:** Auto-created local SQLite DB (`%LOCALAPPDATA%\PointCloudViewer\pointcloud.db`) with parameterised queries, update-in-place duplicate protection, **Saved History** viewer, and CSV export.
- **Error Handling:** Handles corrupt, empty, unsupported formats, `NaN`/`Inf` points (excluded with warning count), missing RGB, and low memory.

---

## Deliverables

| # | Deliverable | Location |
|---|---|---|
| 1 | Complete Python source code | `main.py`, `app/`, `tests/`, `scripts/` |
| 2 | Working Windows executable (`.exe`) | `dist/PointCloudViewer/PointCloudViewer.exe` *(also in Release/Drive portable zip)* |
| 3 | Windows installer / setup file | `dist/installer/PointCloudViewer_Setup_1.0.0.exe` *(Inno Setup 6)* |
| 4 | Visualization & format libraries | Bundled inside `_internal/` + locked in `uv.lock` |
| 5 | Database schema (`.sql`) | [`app/database/schema.sql`](app/database/schema.sql) |
| 6 | Pinned dependencies | [`requirements.txt`](requirements.txt) *(+ `pyproject.toml`, `uv.lock`)* |
| 7 | Documentation | [`docs/README.md`](docs/README.md) & [`docs/IMPLEMENTATION_PLAN.md`](docs/IMPLEMENTATION_PLAN.md) |

> **Note:** Per task instructions, `Road_Design_Charholi.ply` is not committed to Git or bundled in the installer. Open it locally via **Upload Point Cloud**.

---

## Quick Verification (`Road_Design_Charholi.ply`)

| Metric | Result |
|---|---|
| File size / valid points | `221.82 MB` (`232,595,706` B) / `8,614,648` pts |
| BBox (Length / Width / Height) | `1660.960` / `613.429` / `58.340 m (assumed)` |
| Load time / RAM footprint | `~0.86–1.39 s` / `123.23 MB` arrays (`155.20 MB` peak Py alloc) |
| 5× reload leak check | `-1.2 MB` post-warmup delta (Cycle 2 → 5) |
| Automated tests | `16/16 passed` (`pytest`) |
| Build / Installer size | `683.1 MB` folder / `148.6 MB` setup `.exe` |

---

## Tech Stack

`Python 3.12` • `PySide6 6.12.1` • `PyVista 0.49.3` • `pyvistaqt 0.14.2` • `VTK 9.7.3` • `NumPy 2.5.5` • `plyfile 1.1.5` • `laspy 2.7.0` + `lazrs 0.8.2` • `Open3D 0.20.0` • `SQLite` • `psutil 7.2.2` • `pytest 9.2.0` • `PyInstaller 6.22.3` • `Inno Setup 6.7.3`

---

## Setup & Usage

**End users (no Python needed):** Run `PointCloudViewer_Setup_1.0.0.exe`, launch from the Desktop/Start Menu shortcut, click **Upload Point Cloud**, then **Render**.

**Developers (`uv`):**
```powershell
uv sync
uv run --no-sync python main.py
uv run --no-sync pytest -v
```

**Developers (`pip`):**
```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

**Build `.exe` & installer:**
```powershell
uv export --no-hashes --format requirements-txt --output-file requirements.txt
uv run --no-sync pyinstaller --noconfirm installer/pointcloud_viewer.spec
"C:\Program Files (x86)\Inno Setup 6\ISCC.exe" installer\setup.iss
```

---

## Controls

| Control | Action |
|---|---|
| `Left-Drag` (`Orbit`) / `Right-Drag` | Rotate 360° / Pan horizontally & vertically |
| `Mouse Wheel` / `Zoom In` / `Zoom Out` | Zoom |
| `Double-Click` | Fly & focus on clicked point |
| `WASD` / `Arrows` / `Q` / `E` | Smooth flight (`Shift`: `2.2×` faster) |
| `R` / **Reset View** | Reset camera |

---

For full technical details (rendering, precision, database schema, limitations), see [`docs/README.md`](docs/README.md).
