# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller one-folder spec for the 3D Point Cloud Viewer Windows desktop app.

Build from project root:
    uv run --no-sync pyinstaller --noconfirm installer/pointcloud_viewer.spec

IMPORTANT: Sample data inside ``data/`` is intentionally NEVER bundled.
"""

from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_dynamic_libs

PROJECT_ROOT = Path(SPECPATH).resolve().parent

datas = [
    (str(PROJECT_ROOT / "assets" / "logo.png"), "assets"),
    (str(PROJECT_ROOT / "assets" / "app.ico"), "assets"),
    (str(PROJECT_ROOT / "app" / "database" / "schema.sql"), "app/database"),
]
binaries = []
hiddenimports = [
    "vtkmodules.all",
    "vtkmodules.qt.QVTKRenderWindowInteractor",
    "pyvistaqt",
    "plyfile",
    "laspy",
    "laspy.vlrs",
    "laspy.vlrs.known",
    "lazrs",
    "psutil",
    "sqlite3",
]

# Collect PyVista metadata/assets and lazrs native Rust extension
datas += collect_data_files("pyvista")
lazrs_datas, lazrs_bins, lazrs_hidden = collect_all("lazrs")
datas += lazrs_datas
binaries += lazrs_bins
hiddenimports += lazrs_hidden

# Collect Open3D runtime libraries & data (skip optional PyTorch op library to avoid bloat/warnings)
o3d_bins = [
    (src, dst)
    for src, dst in collect_dynamic_libs("open3d")
    if "torch" not in Path(src).name.lower()
]
binaries += o3d_bins
datas += collect_data_files("open3d", excludes=["**/examples/**", "**/test_data/**", "**/jupyter/**"])
hiddenimports += ["open3d", "open3d.cpu.pybind"]

# Exclude unused heavy transitive packages pulled in by open3d / PySide6
excludes = [
    "dash",
    "plotly",
    "flask",
    "werkzeug",
    "jinja2",
    "itsdangerous",
    "blinker",
    "IPython",
    "ipython",
    "ipywidgets",
    "jedi",
    "parso",
    "nbformat",
    "jsonschema",
    "jupyter",
    "jupyter_core",
    "widgetsnbextension",
    "torch",
    "pytest",
    "PySide6.QtWebEngine",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtWebEngineQuick",
    "PySide6.QtPdf",
    "PySide6.QtPdfWidgets",
    "PySide6.QtMultimedia",
    "PySide6.QtMultimediaWidgets",
    "PySide6.QtQml",
    "PySide6.QtQuick",
    "PySide6.QtQuickWidgets",
    "PySide6.Qt3DCore",
    "PySide6.Qt3DRender",
    "PySide6.QtBluetooth",
    "PySide6.QtNfc",
    "PySide6.QtSensors",
    "PySide6.QtSerialPort",
    "PySide6.QtPositioning",
]

a = Analysis(
    [str(PROJECT_ROOT / "main.py")],
    pathex=[str(PROJECT_ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=0,
)

# Extra safety filter: strip any optional open3d torch DLL from collected binaries
a.binaries = [b for b in a.binaries if "open3d_torch_ops" not in b[0].lower()]

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="PointCloudViewer",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(PROJECT_ROOT / "assets" / "app.ico"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="PointCloudViewer",
)
