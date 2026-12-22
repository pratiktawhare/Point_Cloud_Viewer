"""Right-hand Output panel displaying full-resolution point cloud statistics."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.core.models import PointCloudStats, RenderStatus
from app.core.statistics import format_file_size


def _make_metric_row(key_text: str) -> tuple[QFrame, QLabel]:
    """Create a tidy key/value card and return ``(card, value_label)``."""
    card = QFrame()
    card.setObjectName("MetricCard")
    lay = QVBoxLayout(card)
    lay.setContentsMargins(9, 5, 9, 5)
    lay.setSpacing(1)

    lbl_key = QLabel(key_text)
    lbl_key.setObjectName("MetricKey")

    lbl_val = QLabel("—")
    lbl_val.setObjectName("MetricValue")
    lbl_val.setWordWrap(True)
    lbl_val.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

    lay.addWidget(lbl_key)
    lay.addWidget(lbl_val)
    return card, lbl_val


class OutputPanel(QFrame):
    """Collapsible inspector displaying every required metric for the loaded cloud."""

    close_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("OutputPanel")
        self.setMinimumWidth(290)
        self.setMaximumWidth(340)

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(8)

        header = QHBoxLayout()
        title = QLabel("Point Cloud Output")
        title.setStyleSheet("background: transparent; font-size: 14px; font-weight: 600;")
        btn_close = QPushButton("Hide")
        btn_close.setObjectName("CompactButton")
        btn_close.clicked.connect(self.close_requested.emit)
        header.addWidget(title)
        header.addStretch(1)
        header.addWidget(btn_close)
        root.addLayout(header)

        # NaN/Inf warning card (hidden unless skipped_invalid_points > 0)
        self._warning_card = QFrame()
        self._warning_card.setObjectName("WarningCard")
        warn_lay = QVBoxLayout(self._warning_card)
        warn_lay.setContentsMargins(10, 8, 10, 8)
        self._warning_label = QLabel("")
        self._warning_label.setObjectName("WarningText")
        self._warning_label.setWordWrap(True)
        warn_lay.addWidget(self._warning_label)
        self._warning_card.setVisible(False)
        root.addWidget(self._warning_card)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        content = QWidget()
        content.setObjectName("OutputContent")
        self._content_layout = QVBoxLayout(content)
        self._content_layout.setContentsMargins(0, 0, 4, 0)
        self._content_layout.setSpacing(6)

        self._fields: dict[str, QLabel] = {}
        for field_key, label_text in (
            ("file_name", "File Name"),
            ("file_format", "Format"),
            ("file_size", "File Size"),
            ("uploaded_at", "Uploaded At"),
            ("total_points", "Total Points (valid)"),
            ("skipped_points", "Excluded Invalid (NaN/Inf)"),
            ("x_range", "X Range"),
            ("y_range", "Y Range"),
            ("z_range", "Z Range"),
            ("elevation", "Min / Max Elevation"),
            ("bbox_lwh", "Bounding Box (Length / Width / Height)"),
            ("has_rgb", "RGB Availability"),
            ("rendering_status", "Rendering Status"),
        ):
            card, val_label = _make_metric_row(label_text)
            self._fields[field_key] = val_label
            self._content_layout.addWidget(card)

        self._content_layout.addStretch(1)
        scroll.setWidget(content)
        root.addWidget(scroll, stretch=1)

    def update_stats(self, stats: PointCloudStats, status: RenderStatus) -> None:
        """Populate every output field directly from full-resolution statistics."""
        unit = stats.unit_label
        self._fields["file_name"].setText(stats.file_name)
        self._fields["file_format"].setText(stats.file_format)
        self._fields["file_size"].setText(
            f"{format_file_size(stats.file_size_bytes)} ({stats.file_size_bytes:,} bytes)"
        )
        self._fields["uploaded_at"].setText(stats.uploaded_at_iso)
        self._fields["total_points"].setText(f"{stats.total_points:,}")
        self._fields["skipped_points"].setText(f"{stats.skipped_invalid_points:,}")

        self._fields["x_range"].setText(
            f"{stats.x_min:.3f} to {stats.x_max:.3f} {unit}\n(extent {stats.x_extent:.3f} {unit})"
        )
        self._fields["y_range"].setText(
            f"{stats.y_min:.3f} to {stats.y_max:.3f} {unit}\n(extent {stats.y_extent:.3f} {unit})"
        )
        self._fields["z_range"].setText(
            f"{stats.z_min:.3f} to {stats.z_max:.3f} {unit}\n(extent {stats.z_extent:.3f} {unit})"
        )
        self._fields["elevation"].setText(
            f"Min: {stats.z_min:.3f} {unit}\nMax: {stats.z_max:.3f} {unit}"
        )
        self._fields["bbox_lwh"].setText(
            f"Length: {stats.bbox_length:.3f} {unit}\n"
            f"Width:  {stats.bbox_width:.3f} {unit}\n"
            f"Height: {stats.bbox_height:.3f} {unit}"
        )
        self._fields["has_rgb"].setText(
            "Available (uint8)" if stats.has_rgb else "Unavailable (colored by elevation)"
        )
        self.update_render_status(status)

        if stats.skipped_invalid_points > 0:
            self._warning_label.setText(
                f"Warning: {stats.skipped_invalid_points:,} invalid (NaN/Inf) point(s) "
                "were excluded from statistics and rendering."
            )
            self._warning_card.setVisible(True)
        else:
            self._warning_card.setVisible(False)

    def update_render_status(self, status: RenderStatus) -> None:
        """Update only the rendering status label with semantic color accent."""
        lbl = self._fields["rendering_status"]
        lbl.setText(status.value)
        color_map = {
            RenderStatus.NOT_RENDERED: "#94A3B8",
            RenderStatus.RENDERING: "#00A9CE",
            RenderStatus.RENDERED: "#2ECC71",
            RenderStatus.FAILED: "#E05260",
        }
        lbl.setStyleSheet(
            f"background: transparent; font-size: 13px; font-weight: 600; color: {color_map.get(status, '#E6EDF3')};"
        )

    def clear(self) -> None:
        """Reset all fields back to empty placeholders."""
        for lbl in self._fields.values():
            lbl.setText("—")
            lbl.setStyleSheet("")
        self._warning_card.setVisible(False)

    def get_snapshot(self) -> dict[str, str]:
        """Return currently displayed text values (useful for automated verification)."""
        return {key: lbl.text() for key, lbl in self._fields.items()}
