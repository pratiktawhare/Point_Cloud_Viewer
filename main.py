"""Application entry point for the 3D Point Cloud Viewer."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_API", "pyside6")

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from app.core.logging_config import setup_logging
from app.core.resources import get_resource_path
from app.ui.main_window import MainWindow
from app.ui.theme import APP_STYLESHEET


def main() -> int:
    """Launch the Point Cloud Viewer desktop application."""
    setup_logging()

    parser = argparse.ArgumentParser(description="3D Point Cloud Viewer")
    parser.add_argument("file", nargs="?", type=Path, help="Optional point cloud file to load on startup.")
    args, qt_args = parser.parse_known_args()

    app = QApplication([sys.argv[0], *qt_args])
    app.setApplicationName("PointCloudViewer")
    app.setOrganizationName("Micro Integrated Semiconductor Systems")
    icon_path = get_resource_path("assets", "app.ico")
    if not icon_path.exists():
        icon_path = get_resource_path("assets", "logo.png")
    if icon_path.exists():
        app.setWindowIcon(QIcon(str(icon_path)))
    app.setStyleSheet(APP_STYLESHEET)

    window = MainWindow()
    window.show()

    if args.file is not None:
        window.start_load_file(args.file)

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
