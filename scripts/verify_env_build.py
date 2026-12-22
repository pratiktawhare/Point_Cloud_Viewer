"""Gate 0 smoke test: verify all core library imports and basic instantiation.

Used both directly via ``uv run python scripts/verify_env_build.py`` and as
the entry point for the minimal PyInstaller build check in Phase 1.
"""

from __future__ import annotations

import os
import sys


def main() -> int:
    print(f"Python: {sys.version}")
    print(f"Executable: {sys.executable}")
    print(f"Frozen: {getattr(sys, 'frozen', False)}")

    import numpy as np

    print(f"numpy: {np.__version__}")

    import plyfile

    print(f"plyfile: {plyfile.__version__ if hasattr(plyfile, '__version__') else 'OK'}")

    import laspy
    import lazrs

    backends = [b.name for b in laspy.LazBackend.detect_available()]
    print(f"laspy: {laspy.__version__}, lazrs: {getattr(lazrs, '__version__', 'OK')}, backends: {backends}")
    if "LazrsParallel" not in backends and "Lazrs" not in backends:
        raise RuntimeError(f"lazrs backend not detected by laspy! Found: {backends}")

    import open3d as o3d

    pcd = o3d.geometry.PointCloud()
    pcd.points = o3d.utility.Vector3dVector(np.array([[0.0, 0.0, 0.0]], dtype=np.float64))
    print(f"open3d: {o3d.__version__}, test points: {len(pcd.points)}")

    os.environ.setdefault("QT_API", "pyside6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6 import QtCore, QtWidgets

    print(f"PySide6: {QtCore.__version__}")

    import vtk

    print(f"vtk: {vtk.vtkVersion.GetVTKVersion()}")

    import pyvista as pv

    cloud = pv.PolyData(np.array([[0.0, 0.0, 0.0]], dtype=np.float32))
    print(f"pyvista: {pv.__version__}, test points: {cloud.n_points}")

    import pyvistaqt

    print(f"pyvistaqt: {pyvistaqt.__version__}")

    # Confirm QApplication initializes cleanly under offscreen platform
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    assert app is not None

    import psutil

    print(f"psutil: {psutil.__version__}")
    print("GATE_0_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
