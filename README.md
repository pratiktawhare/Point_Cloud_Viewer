# 3D Point Cloud Viewer

Windows desktop application for opening, visualizing, measuring, and recording large 3D survey point clouds (`.ply`, `.las`, `.laz`, `.pcd`). Built for **Micro Integrated Semiconductor Systems Pvt. Ltd.**

## Quick Start (Development)
```powershell
uv sync
uv run --no-sync python main.py
uv run --no-sync pytest -v
```

## Key Deliverables
- **Source code:** `main.py`, `app/` (`core/`, `loaders/`, `rendering/`, `database/`, `ui/`)
- **Windows executable:** `dist/PointCloudViewer/PointCloudViewer.exe` (PyInstaller one-folder build)
- **Windows installer:** `dist/installer/PointCloudViewer_Setup_1.0.0.exe` (Inno Setup 6; sample data excluded)
- **Database schema:** [app/database/schema.sql](app/database/schema.sql) (auto-initialized at `%LOCALAPPDATA%\PointCloudViewer\pointcloud.db`)
- **Dependencies:** [requirements.txt](requirements.txt) (exported via `uv export`), [pyproject.toml](pyproject.toml), [uv.lock](uv.lock)
- **Full documentation:** [docs/README.md](docs/README.md)
- **Implementation plan & decisions:** [docs/IMPLEMENTATION_PLAN.md](docs/IMPLEMENTATION_PLAN.md)
