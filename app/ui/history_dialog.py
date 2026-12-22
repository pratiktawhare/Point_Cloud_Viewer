"""Saved upload history dialog with table view and CSV export."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.core.statistics import format_file_size
from app.database.repository import UploadRepository
from app.ui.theme import BG_CARD, BG_DARKEST, BORDER_SUBTLE, TEXT_PRIMARY, TEXT_SECONDARY

_HEADERS: tuple[str, ...] = (
    "ID",
    "File Name",
    "Format",
    "Size",
    "Uploaded At",
    "Total Points",
    "X Min",
    "X Max",
    "Y Min",
    "Y Max",
    "Z Min",
    "Z Max",
    "Length",
    "Width",
    "Height",
    "RGB",
    "Render Status",
    "Saved At",
)


class HistoryDialog(QDialog):
    """Displays records persisted in the local SQLite ``uploads`` table."""

    def __init__(self, repository: UploadRepository, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._repository = repository
        self.setWindowTitle("Saved Upload History (Local SQLite)")
        self.resize(1120, 520)
        self.setMinimumSize(760, 360)

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(10)

        top = QHBoxLayout()
        title = QLabel("Local Upload Records")
        title.setStyleSheet("background: transparent; font-size: 16px; font-weight: 600;")
        self._lbl_count = QLabel("0 records")
        self._lbl_count.setStyleSheet(f"background: transparent; color: {TEXT_SECONDARY};")
        top.addWidget(title)
        top.addSpacing(8)
        top.addWidget(self._lbl_count)
        top.addStretch(1)

        self.btn_refresh = QPushButton("Refresh")
        self.btn_refresh.setObjectName("CompactButton")
        self.btn_export = QPushButton("Export CSV…")
        self.btn_export.setObjectName("CompactButton")
        top.addWidget(self.btn_refresh)
        top.addWidget(self.btn_export)
        root.addLayout(top)

        self.table = QTableWidget(0, len(_HEADERS))
        self.table.setHorizontalHeaderLabels(list(_HEADERS))
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.setSortingEnabled(True)
        self.table.setStyleSheet(
            f"""
            QTableWidget {{
                background-color: {BG_DARKEST};
                alternate-background-color: {BG_CARD};
                gridline-color: {BORDER_SUBTLE};
                border: 1px solid {BORDER_SUBTLE};
                border-radius: 6px;
                color: {TEXT_PRIMARY};
                font-size: 12px;
            }}
            QHeaderView::section {{
                background-color: #202735;
                color: {TEXT_PRIMARY};
                padding: 6px 8px;
                border: none;
                border-right: 1px solid {BORDER_SUBTLE};
                border-bottom: 1px solid {BORDER_SUBTLE};
                font-weight: 600;
                font-size: 11px;
            }}
            """
        )
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setStretchLastSection(True)
        root.addWidget(self.table, stretch=1)

        bottom = QHBoxLayout()
        lbl_db = QLabel(f"Database: {self._repository.db_path}")
        lbl_db.setStyleSheet(f"background: transparent; color: {TEXT_SECONDARY}; font-size: 11px;")
        lbl_db.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        btn_close = QPushButton("Close")
        btn_close.setObjectName("CompactButton")
        btn_close.clicked.connect(self.accept)
        bottom.addWidget(lbl_db, stretch=1)
        bottom.addWidget(btn_close)
        root.addLayout(bottom)

        self.btn_refresh.clicked.connect(self.reload)
        self.btn_export.clicked.connect(self._on_export_csv)
        self.reload()

    def reload(self) -> None:
        """Query SQLite and repopulate the table."""
        try:
            records = self._repository.list_uploads()
        except Exception as exc:
            QMessageBox.critical(self, "Database Error", f"Failed to read saved records:\n{exc}")
            return

        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(records))
        for row_idx, rec in enumerate(records):
            values = (
                str(rec.id),
                rec.file_name,
                rec.file_format,
                format_file_size(rec.file_size_bytes),
                rec.uploaded_at,
                f"{rec.total_points:,}",
                f"{rec.x_min:.3f}",
                f"{rec.x_max:.3f}",
                f"{rec.y_min:.3f}",
                f"{rec.y_max:.3f}",
                f"{rec.z_min:.3f}",
                f"{rec.z_max:.3f}",
                f"{rec.bbox_length:.3f}",
                f"{rec.bbox_width:.3f}",
                f"{rec.bbox_height:.3f}",
                "Yes" if rec.has_rgb else "No",
                rec.rendering_status,
                rec.saved_at,
            )
            for col_idx, text in enumerate(values):
                item = QTableWidgetItem(text)
                if col_idx in (0, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14):
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.table.setItem(row_idx, col_idx, item)
        self.table.setSortingEnabled(True)

        noun = "record" if len(records) == 1 else "records"
        self._lbl_count.setText(f"{len(records)} {noun}")
        self.btn_export.setEnabled(len(records) > 0)

    def _on_export_csv(self) -> None:
        default_name = str(Path.home() / "pointcloud_uploads.csv")
        file_str, _ = QFileDialog.getSaveFileName(
            self,
            "Export Upload History to CSV",
            default_name,
            "CSV Files (*.csv)",
        )
        if not file_str:
            return
        target = Path(file_str)
        if target.suffix.lower() != ".csv":
            target = target.with_suffix(".csv")
        try:
            count = self._repository.export_csv(target)
        except Exception as exc:
            QMessageBox.critical(self, "CSV Export Failed", f"Could not export CSV:\n{exc}")
            return
        QMessageBox.information(
            self,
            "CSV Export Complete",
            f"Exported {count} record(s) to:\n{target}",
        )

