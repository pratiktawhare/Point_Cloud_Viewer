"""User-friendly Controls & Button Guide dialog for first-time users and reviewers."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.ui.theme import ACCENT_CYAN, BG_CARD, BG_PANEL, BORDER_SUBTLE, TEXT_PRIMARY, TEXT_SECONDARY


def _section_card(title: str, rows: list[tuple[str, str]]) -> QFrame:
    """Create a tidy dark card listing ``(control, description)`` pairs."""
    card = QFrame()
    card.setStyleSheet(
        f"""
        QFrame {{
            background-color: {BG_CARD};
            border: 1px solid {BORDER_SUBTLE};
            border-radius: 8px;
        }}
        """
    )
    lay = QVBoxLayout(card)
    lay.setContentsMargins(14, 12, 14, 12)
    lay.setSpacing(8)

    heading = QLabel(title)
    heading.setStyleSheet(
        f"background: transparent; border: none; color: {ACCENT_CYAN}; "
        "font-size: 12px; font-weight: 700; letter-spacing: 0.6px;"
    )
    lay.addWidget(heading)

    grid = QGridLayout()
    grid.setHorizontalSpacing(14)
    grid.setVerticalSpacing(6)
    for row_idx, (control, desc) in enumerate(rows):
        lbl_ctrl = QLabel(control)
        lbl_ctrl.setStyleSheet(
            f"background: #14181F; border: 1px solid {BORDER_SUBTLE}; border-radius: 4px; "
            f"color: {TEXT_PRIMARY}; font-family: 'Consolas', 'Segoe UI', monospace; "
            "font-size: 11px; font-weight: 600; padding: 3px 8px;"
        )
        lbl_ctrl.setAlignment(Qt.AlignmentFlag.AlignCenter)

        lbl_desc = QLabel(desc)
        lbl_desc.setWordWrap(True)
        lbl_desc.setStyleSheet(
            f"background: transparent; border: none; color: {TEXT_SECONDARY}; font-size: 12px;"
        )

        grid.addWidget(lbl_ctrl, row_idx, 0, Qt.AlignmentFlag.AlignTop)
        grid.addWidget(lbl_desc, row_idx, 1)
    grid.setColumnStretch(1, 1)
    lay.addLayout(grid)
    return card


class ControlsGuideDialog(QDialog):
    """Modal reference guide explaining buttons, mouse gestures, and keyboard flight."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Controls & User Guide — 3D Point Cloud Viewer")
        self.resize(700, 620)
        self.setMinimumSize(540, 440)
        self.setStyleSheet(f"QDialog {{ background-color: {BG_PANEL}; }}")

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 14)
        root.setSpacing(12)

        header = QLabel("Quick Controls & Button Guide")
        header.setStyleSheet(
            f"background: transparent; color: {TEXT_PRIMARY}; font-size: 18px; font-weight: 600;"
        )
        sub = QLabel(
            "Everything you need to load, inspect, navigate, measure, and save 3D point cloud surveys."
        )
        sub.setStyleSheet(f"background: transparent; color: {TEXT_SECONDARY}; font-size: 12px;")
        root.addWidget(header)
        root.addWidget(sub)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget()
        content.setStyleSheet(f"background-color: {BG_PANEL};")
        c_lay = QVBoxLayout(content)
        c_lay.setContentsMargins(0, 0, 6, 0)
        c_lay.setSpacing(10)

        c_lay.addWidget(
            _section_card(
                "MOUSE NAVIGATION",
                [
                    ("Left-Drag", "Orbit 360° around the current center (keeps the horizon level in Orbit mode)."),
                    ("Right-Drag", "Pan horizontally or vertically from ANY mode — no Shift key needed."),
                    ("Middle / Shift+Drag", "Alternative pan shortcut familiar from CAD/GIS tools."),
                    ("Mouse Wheel", "Zoom in or out smoothly toward the center."),
                    ("Double-Click", "Smoothly fly and recenter the camera onto the clicked point."),
                ],
            )
        )

        c_lay.addWidget(
            _section_card(
                "KEYBOARD FLIGHT (WORKS AFTER RENDER)",
                [
                    ("W / S or ↑ / ↓", "Glide forward or backward across the horizontal plane."),
                    ("A / D or ← / →", "Strafe left or right horizontally."),
                    ("E / Q (PgUp / PgDn)", "Raise or lower camera elevation straight along Z."),
                    ("Hold Shift", "Move 2.2× faster while holding any flight key."),
                    ("R", "Reset the camera back to the initial overview."),
                ],
            )
        )

        c_lay.addWidget(
            _section_card(
                "BUTTONS & TOOLS",
                [
                    ("Upload Point Cloud", "Choose a .ply, .las, .laz, or .pcd file to load in the background."),
                    ("Render", "Draw the loaded cloud in interactive 3D (RGB colors, or elevation if missing)."),
                    ("Output", "Open/close the right panel showing full-resolution bounds, size, and counts."),
                    ("Send to Server", "Save metadata to local SQLite DB (updates the same row if status changes)."),
                    ("Saved History", "Browse all saved SQLite records and export them to CSV for Excel."),
                    ("Orbit / Pan / Pick / Measure", "Switch what Left-Drag/Click does: rotate, pan, inspect XYZ, or measure 2-point distance."),
                    ("Clear Markers", "Remove the temporary colored spheres and yellow line left behind by Pick or Measure."),
                    ("LOD Budget", "Maximum preview points drawn while moving; full resolution returns when idle."),
                    ("Eye-Dome Lighting", "Adds depth shading for clearer road edges/poles (off by default for speed)."),
                ],
            )
        )

        c_lay.addStretch(1)
        scroll.setWidget(content)
        root.addWidget(scroll, stretch=1)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        btn_close = QPushButton("Got It")
        btn_close.setObjectName("PrimaryButton")
        btn_close.setMinimumWidth(110)
        btn_close.setStyleSheet("text-align: center;")
        btn_close.clicked.connect(self.accept)
        btn_row.addWidget(btn_close)
        root.addLayout(btn_row)
