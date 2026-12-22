"""Translucent in-viewport HUD overlay for FPS, point counts, and pick/measure readout."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout, QWidget


class ViewportHudOverlay(QFrame):
    """Lightweight floating HUD placed over the top-left corner of the 3D viewport."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setStyleSheet(
            """
            QFrame {
                background-color: rgba(20, 24, 31, 200);
                border: 1px solid rgba(0, 169, 206, 120);
                border-radius: 6px;
            }
            QLabel {
                background: transparent;
                color: #E6EDF3;
                font-family: "Consolas", "Segoe UI", monospace;
                font-size: 11px;
                border: none;
            }
            """
        )

        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 6, 10, 6)
        lay.setSpacing(2)

        self._lbl_fps = QLabel("FPS: —")
        self._lbl_pts = QLabel("Points: 0 / 0")
        self._lbl_mode = QLabel("Mode: FULL")
        lay.addWidget(self._lbl_fps)
        lay.addWidget(self._lbl_pts)
        lay.addWidget(self._lbl_mode)
        self.adjustSize()

    def update_metrics(self, fps: float, displayed: int, total: int, is_preview: bool) -> None:
        self._lbl_fps.setText(f"FPS: {fps:.1f}" if fps > 0 else "FPS: —")
        self._lbl_pts.setText(f"Points: {displayed:,} / {total:,}")
        self._lbl_mode.setText("Mode: PREVIEW (LOD)" if is_preview else "Mode: FULL")
        self.adjustSize()
