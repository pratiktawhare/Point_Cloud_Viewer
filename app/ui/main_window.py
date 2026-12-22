"""Main application window implementing layout, background loading, and UI state machine."""

from __future__ import annotations

import gc
import logging
from pathlib import Path

from PySide6.QtCore import Qt, QThread
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QStackedWidget,
    QStatusBar,
    QVBoxLayout,
    QWidget,
)

from app.core.models import SUPPORTED_EXTENSIONS, PointCloudData, RenderStatus
from app.core.resources import get_resource_path
from app.core.sampling import DEFAULT_LOD_BUDGET
from app.core.workers import PointCloudLoadWorker
from app.database.repository import UploadRepository
from app.rendering.manager import DEFAULT_POINT_SIZE
from app.rendering.widget import PointCloudViewport
from app.ui.help_dialog import ControlsGuideDialog
from app.ui.history_dialog import HistoryDialog
from app.ui.output_panel import OutputPanel
from app.ui.theme import ACCENT_AMBER, BG_DARKEST, TEXT_SECONDARY

logger = logging.getLogger(__name__)

_FILE_DIALOG_FILTER = (
    "Point Cloud Files (*.ply *.las *.laz *.pcd);;"
    "PLY Files (*.ply);;"
    "LAS Files (*.las);;"
    "LAZ Files (*.laz);;"
    "PCD Files (*.pcd);;"
    "All Files (*.*)"
)


class MainWindow(QMainWindow):
    """Primary desktop window for the 3D Point Cloud Visualization application."""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        repository: UploadRepository | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("3D Point Cloud Viewer — Micro Integrated Semiconductor Systems")
        self.resize(1380, 820)
        self.setMinimumSize(980, 640)

        # Local SQLite persistence (auto-created from schema.sql on first run)
        self._repository = repository if repository is not None else UploadRepository()
        try:
            self._repository.initialize()
        except Exception as exc:
            logger.warning("Database initialization deferred: %s", exc)

        # Active data, upload-record tracking (Decision #3), and background worker state
        self._cloud: PointCloudData | None = None
        self._saved_upload_id: int | None = None
        self._saved_upload_status: RenderStatus | None = None
        self._is_loading = False
        self._is_rendering = False
        self._load_thread: QThread | None = None
        self._load_worker: PointCloudLoadWorker | None = None
        self._viewport_initialized = False

        # Live status bar metrics
        self._fps: float = 0.0
        self._displayed_pts: int = 0
        self._total_pts: int = 0
        self._is_preview = False

        self._build_ui()
        self._connect_signals()
        self._sync_button_states()

    # ------------------------------------------------------------------
    # UI Construction
    # ------------------------------------------------------------------
    def _build_ui(self) -> None:
        root = QWidget()
        root_layout = QVBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        root_layout.addWidget(self._build_top_bar())
        root_layout.addWidget(self._build_guide_strip())

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)

        body.addWidget(self._build_left_panel())
        body.addWidget(self._build_center_area(), stretch=1)

        self.output_panel = OutputPanel()
        self.output_panel.setVisible(False)
        body.addWidget(self.output_panel)

        root_layout.addLayout(body, stretch=1)
        self.setCentralWidget(root)

        self._build_status_bar()

    def _build_top_bar(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("TopBar")
        bar.setFixedHeight(64)
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(14, 8, 16, 8)
        lay.setSpacing(14)

        # Rounded white badge preserving the unmodified company logo (Decision #7)
        logo_badge = QFrame()
        logo_badge.setObjectName("LogoBadge")
        logo_badge.setFixedHeight(46)
        badge_lay = QHBoxLayout(logo_badge)
        badge_lay.setContentsMargins(10, 4, 10, 4)
        lbl_logo = QLabel()
        lbl_logo.setStyleSheet("background: transparent;")
        logo_path = get_resource_path("assets", "logo.png")
        if logo_path.exists():
            pixmap = QPixmap(str(logo_path))
            if not pixmap.isNull():
                scaled = pixmap.scaledToHeight(
                    36, Qt.TransformationMode.SmoothTransformation
                )
                lbl_logo.setPixmap(scaled)
        else:
            lbl_logo.setText("MI")
            lbl_logo.setStyleSheet("background: transparent; color: #0B1218; font-weight: 700;")
        badge_lay.addWidget(lbl_logo)
        lay.addWidget(logo_badge)

        title_box = QVBoxLayout()
        title_box.setContentsMargins(0, 0, 0, 0)
        title_box.setSpacing(1)
        lbl_title = QLabel("3D Point Cloud Viewer")
        lbl_title.setObjectName("AppTitle")
        lbl_subtitle = QLabel("Micro Integrated Semiconductor Systems Pvt. Ltd.  •  PLY / LAS / LAZ / PCD")
        lbl_subtitle.setObjectName("AppSubtitle")
        title_box.addWidget(lbl_title)
        title_box.addWidget(lbl_subtitle)
        lay.addLayout(title_box)

        lay.addStretch(1)

        self.btn_guide = QPushButton("?  Controls Guide")
        self.btn_guide.setObjectName("GuideButton")
        self.btn_guide.setToolTip("Open a full guide to every button, mouse gesture, and keyboard shortcut.")
        lay.addWidget(self.btn_guide)
        return bar

    def _build_guide_strip(self) -> QFrame:
        """Compact always-visible strip summarizing mouse and keyboard navigation."""
        strip = QFrame()
        strip.setObjectName("GuideStrip")
        strip.setFixedHeight(30)
        lay = QHBoxLayout(strip)
        lay.setContentsMargins(14, 2, 14, 2)
        lay.setSpacing(6)

        items = (
            ("Left-Drag", "Orbit 360°"),
            ("Right-Drag", "Pan"),
            ("Wheel", "Zoom"),
            ("Dbl-Click", "Focus Point"),
            ("WASD / Arrows", "Move"),
            ("Q / E", "Down / Up"),
            ("Shift", "Speed 2.2×"),
            ("R", "Reset"),
        )
        for key_text, desc_text in items:
            badge = QLabel(key_text)
            badge.setObjectName("KeyBadge")
            desc = QLabel(desc_text)
            desc.setObjectName("GuideText")
            lay.addWidget(badge)
            lay.addWidget(desc)

        lay.addStretch(1)
        return strip

    @staticmethod
    def _make_group_card(title: str) -> tuple[QFrame, QVBoxLayout]:
        card = QFrame()
        card.setObjectName("PanelGroup")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(10, 9, 10, 10)
        lay.setSpacing(6)
        lbl = QLabel(title)
        lbl.setObjectName("PanelSectionTitle")
        lay.addWidget(lbl)
        return card, lay

    def _build_left_panel(self) -> QFrame:
        panel = QFrame()
        panel.setObjectName("LeftPanel")
        panel.setFixedWidth(280)
        outer = QVBoxLayout(panel)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        inner = QWidget()
        inner.setObjectName("LeftPanelContent")
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(10, 10, 12, 10)
        lay.setSpacing(8)

        # Group 1: Active File
        file_card, file_lay = self._make_group_card("Active File")
        self.lbl_active_file = QLabel("No file loaded")
        self.lbl_active_file.setObjectName("ActiveFileLabel")
        self.lbl_active_file.setWordWrap(True)
        file_lay.addWidget(self.lbl_active_file)
        lay.addWidget(file_card)

        # Group 2: Primary Actions
        act_card, act_lay = self._make_group_card("File & Render")
        self.btn_upload = QPushButton("⇪  Upload Point Cloud")
        self.btn_upload.setObjectName("PrimaryButton")
        self.btn_upload.setToolTip("Open a .ply, .las, .laz, or .pcd point cloud file (loads in background).")
        self.btn_render = QPushButton("▶  Render")
        self.btn_render.setObjectName("PrimaryButton")
        self.btn_render.setToolTip("Draw the loaded point cloud in interactive 3D view.")
        act_lay.addWidget(self.btn_upload)
        act_lay.addWidget(self.btn_render)
        lay.addWidget(act_card)

        # Group 3: Camera Navigation
        nav_card, nav_lay = self._make_group_card("Camera")
        self.btn_reset_view = QPushButton("⟲  Reset View")
        self.btn_reset_view.setToolTip("Return the camera to the initial overview pose (shortcut: R).")
        self.btn_zoom_in = QPushButton("+  Zoom In")
        self.btn_zoom_in.setObjectName("CompactButton")
        self.btn_zoom_in.setToolTip("Step closer to the cloud (matches scroll wheel forward).")
        self.btn_zoom_out = QPushButton("−  Zoom Out")
        self.btn_zoom_out.setObjectName("CompactButton")
        self.btn_zoom_out.setToolTip("Step farther from the cloud (matches scroll wheel backward).")
        nav_lay.addWidget(self.btn_reset_view)
        zoom_row = QHBoxLayout()
        zoom_row.setSpacing(5)
        zoom_row.addWidget(self.btn_zoom_in)
        zoom_row.addWidget(self.btn_zoom_out)
        nav_lay.addLayout(zoom_row)

        presets_grid = QGridLayout()
        presets_grid.setSpacing(4)
        self.btn_view_top = QPushButton("Top")
        self.btn_view_front = QPushButton("Front")
        self.btn_view_side = QPushButton("Side")
        self.btn_view_iso = QPushButton("Iso")
        preset_tips = {
            self.btn_view_top: "Look straight down from above (XY plan view).",
            self.btn_view_front: "Look horizontally along the front elevation (XZ view).",
            self.btn_view_side: "Look horizontally along the side elevation (YZ view).",
            self.btn_view_iso: "Return to angled 3D isometric overview.",
        }
        for btn, tip in preset_tips.items():
            btn.setObjectName("CompactButton")
            btn.setToolTip(tip)
        presets_grid.addWidget(self.btn_view_top, 0, 0)
        presets_grid.addWidget(self.btn_view_front, 0, 1)
        presets_grid.addWidget(self.btn_view_side, 1, 0)
        presets_grid.addWidget(self.btn_view_iso, 1, 1)
        nav_lay.addLayout(presets_grid)
        lay.addWidget(nav_card)

        # Group 4: Inspection & Records
        data_card, data_lay = self._make_group_card("Inspection & Records")
        self.btn_output = QPushButton("▤  Output")
        self.btn_output.setToolTip("Show or hide full-resolution bounds, elevation, RGB, and point counts.")
        self.btn_send = QPushButton("⛨  Send to Server")
        self.btn_send.setObjectName("AccentOutlineButton")
        self.btn_send.setToolTip("Save this upload's record to local SQLite (updates same row if render status changes).")
        self.btn_history = QPushButton("◷  Saved History")
        self.btn_history.setToolTip("View all saved SQLite records and export them to CSV.")
        data_lay.addWidget(self.btn_output)
        data_lay.addWidget(self.btn_send)
        data_lay.addWidget(self.btn_history)
        lay.addWidget(data_card)

        # Group 5: Display Options
        vis_card, vis_lay = self._make_group_card("Display Options")
        color_row = QHBoxLayout()
        lbl_col = QLabel("Color:")
        lbl_col.setStyleSheet(f"background: transparent; color: {TEXT_SECONDARY}; font-size: 12px;")
        self.combo_color_mode = QComboBox()
        self.combo_color_mode.addItem("Original RGB", "rgb")
        self.combo_color_mode.addItem("Elevation", "elevation")
        self.combo_color_mode.setToolTip("Switch between original point colors and height (Z) colormap.")
        color_row.addWidget(lbl_col)
        color_row.addWidget(self.combo_color_mode, stretch=1)

        size_row = QHBoxLayout()
        self.lbl_point_size = QLabel(f"Pt Size: {DEFAULT_POINT_SIZE:.0f}")
        self.lbl_point_size.setStyleSheet(f"background: transparent; color: {TEXT_SECONDARY}; font-size: 12px;")
        self.slider_point_size = QSlider(Qt.Orientation.Horizontal)
        self.slider_point_size.setRange(1, 8)
        self.slider_point_size.setValue(int(DEFAULT_POINT_SIZE))
        self.slider_point_size.setToolTip("Change rendered point pixel size.")
        size_row.addWidget(self.lbl_point_size)
        size_row.addWidget(self.slider_point_size, stretch=1)

        lod_row = QHBoxLayout()
        lbl_lod = QLabel("LOD:")
        lbl_lod.setStyleSheet(f"background: transparent; color: {TEXT_SECONDARY}; font-size: 12px;")
        self.spin_lod_budget = QSpinBox()
        self.spin_lod_budget.setRange(100_000, 10_000_000)
        self.spin_lod_budget.setSingleStep(100_000)
        self.spin_lod_budget.setValue(DEFAULT_LOD_BUDGET)
        self.spin_lod_budget.setToolTip("Preview point count used while moving; full resolution restores when idle.")
        self.btn_apply_lod = QPushButton("Set")
        self.btn_apply_lod.setObjectName("CompactButton")
        self.btn_apply_lod.setFixedWidth(44)
        self.btn_apply_lod.setToolTip("Rebuild interactive LOD preview with the selected point budget.")
        lod_row.addWidget(lbl_lod)
        lod_row.addWidget(self.spin_lod_budget, stretch=1)
        lod_row.addWidget(self.btn_apply_lod)

        self.chk_edl = QCheckBox("Eye-Dome Lighting (EDL)")
        self.chk_edl.setToolTip("Adds depth shading to highlight road edges and poles (may reduce FPS).")
        self.chk_hud = QCheckBox("FPS / Points Overlay")
        self.chk_hud.setChecked(True)
        self.chk_hud.setToolTip("Show or hide the FPS and point count box in the top-left of the 3D view.")

        vis_lay.addLayout(color_row)
        vis_lay.addLayout(size_row)
        vis_lay.addLayout(lod_row)
        vis_lay.addWidget(self.chk_edl)
        vis_lay.addWidget(self.chk_hud)
        lay.addWidget(vis_card)

        # Group 6: Mouse Mode & Measure
        tools_card, tools_lay = self._make_group_card("Mouse Mode & Measure")
        tool_grid = QGridLayout()
        tool_grid.setSpacing(4)
        self.btn_tool_nav = QPushButton("Orbit")
        self.btn_tool_pan = QPushButton("Pan")
        self.btn_tool_pick = QPushButton("Pick")
        self.btn_tool_measure = QPushButton("Measure")
        tool_tips = {
            self.btn_tool_nav: "Left-drag rotates 360° around the view center.",
            self.btn_tool_pan: "Left-drag moves horizontally/vertically (no Shift needed).",
            self.btn_tool_pick: "Click a point to show its real world X, Y, Z coordinates.",
            self.btn_tool_measure: "Click two points to measure exact 3D distance and ΔX, ΔY, ΔZ.",
        }
        for btn, tip in tool_tips.items():
            btn.setObjectName("ToggleButton")
            btn.setCheckable(True)
            btn.setToolTip(tip)
        self.btn_tool_nav.setChecked(True)
        self._tool_group = QButtonGroup(self)
        self._tool_group.setExclusive(True)
        self._tool_group.addButton(self.btn_tool_nav)
        self._tool_group.addButton(self.btn_tool_pan)
        self._tool_group.addButton(self.btn_tool_pick)
        self._tool_group.addButton(self.btn_tool_measure)
        tool_grid.addWidget(self.btn_tool_nav, 0, 0)
        tool_grid.addWidget(self.btn_tool_pan, 0, 1)
        tool_grid.addWidget(self.btn_tool_pick, 1, 0)
        tool_grid.addWidget(self.btn_tool_measure, 1, 1)

        self.btn_clear_markers = QPushButton("×  Clear Markers")
        self.btn_clear_markers.setObjectName("CompactButton")
        self.btn_clear_markers.setToolTip(
            "Remove temporary spheres and measurement line placed by Pick or Measure."
        )

        self.lbl_tool_readout = QLabel("Use Pick for XYZ coordinates or Measure for 2-point distance.")
        self.lbl_tool_readout.setObjectName("ToolReadout")
        self.lbl_tool_readout.setWordWrap(True)
        self.lbl_tool_readout.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

        tools_lay.addLayout(tool_grid)
        tools_lay.addWidget(self.btn_clear_markers)
        tools_lay.addWidget(self.lbl_tool_readout)
        lay.addWidget(tools_card)

        lay.addStretch(1)
        scroll.setWidget(inner)
        outer.addWidget(scroll)
        return panel

    def _build_center_area(self) -> QFrame:
        container = QFrame()
        container.setObjectName("ViewportContainer")
        lay = QVBoxLayout(container)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        self.viewport_stack = QStackedWidget()

        # Page 0: Lightweight placeholder shown before rendering
        placeholder = QFrame()
        placeholder.setStyleSheet(f"background-color: {BG_DARKEST};")
        p_lay = QVBoxLayout(placeholder)
        p_lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        p_lay.setSpacing(10)

        self.lbl_placeholder_title = QLabel("No Point Cloud Rendered")
        self.lbl_placeholder_title.setStyleSheet(
            "background: transparent; color: #E6EDF3; font-size: 18px; font-weight: 600;"
        )
        self.lbl_placeholder_title.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.lbl_placeholder_hint = QLabel(
            "Click 'Upload Point Cloud' to load a .ply, .las, .laz, or .pcd file,\n"
            "then click 'Render' to explore it in interactive 3D."
        )
        self.lbl_placeholder_hint.setObjectName("ViewportPlaceholder")
        self.lbl_placeholder_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)

        p_lay.addWidget(self.lbl_placeholder_title)
        p_lay.addWidget(self.lbl_placeholder_hint)
        self.viewport_stack.addWidget(placeholder)

        # Page 1: Real embedded PyVista QtInteractor (created lazily on first Render)
        self.viewport: PointCloudViewport | None = None

        lay.addWidget(self.viewport_stack, stretch=1)
        return container

    def _build_status_bar(self) -> None:
        sb = QStatusBar()
        self.setStatusBar(sb)

        self.lbl_state = QLabel("Ready — Upload a point cloud file to begin")
        self.lbl_state.setStyleSheet("background: transparent; padding-left: 4px;")
        sb.addWidget(self.lbl_state, stretch=1)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setFixedWidth(180)
        self.progress_bar.setVisible(False)
        sb.addPermanentWidget(self.progress_bar)

        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.setObjectName("CancelButton")
        self.btn_cancel.setVisible(False)
        sb.addPermanentWidget(self.btn_cancel)

        self.lbl_fps = QLabel("FPS: —")
        self.lbl_fps.setObjectName("StatusMetric")
        sb.addPermanentWidget(self.lbl_fps)

        self.lbl_points = QLabel("Points: 0 / 0")
        self.lbl_points.setObjectName("StatusMetric")
        sb.addPermanentWidget(self.lbl_points)

    def _connect_signals(self) -> None:
        self.btn_guide.clicked.connect(self._on_guide_clicked)
        self.btn_upload.clicked.connect(self._on_upload_clicked)
        self.btn_render.clicked.connect(self._on_render_clicked)
        self.btn_reset_view.clicked.connect(self._on_reset_view)
        self.btn_zoom_in.clicked.connect(self._on_zoom_in)
        self.btn_zoom_out.clicked.connect(self._on_zoom_out)
        self.btn_view_top.clicked.connect(lambda: self._on_view_preset("top"))
        self.btn_view_front.clicked.connect(lambda: self._on_view_preset("front"))
        self.btn_view_side.clicked.connect(lambda: self._on_view_preset("side"))
        self.btn_view_iso.clicked.connect(lambda: self._on_view_preset("isometric"))
        self.btn_output.clicked.connect(self._on_output_clicked)
        self.btn_send.clicked.connect(self._on_send_clicked)
        self.btn_history.clicked.connect(self._on_history_clicked)
        self.btn_cancel.clicked.connect(self._on_cancel_clicked)
        self.output_panel.close_requested.connect(lambda: self.output_panel.setVisible(False))

        # Phase 5 display & tool signals
        self.combo_color_mode.currentIndexChanged.connect(self._on_color_mode_changed)
        self.slider_point_size.valueChanged.connect(self._on_point_size_changed)
        self.btn_apply_lod.clicked.connect(self._on_apply_lod)
        self.chk_edl.toggled.connect(self._on_edl_toggled)
        self.chk_hud.toggled.connect(self._on_hud_toggled)
        self.btn_tool_nav.clicked.connect(lambda: self._on_tool_selected("navigate"))
        self.btn_tool_pan.clicked.connect(lambda: self._on_tool_selected("pan"))
        self.btn_tool_pick.clicked.connect(lambda: self._on_tool_selected("pick"))
        self.btn_tool_measure.clicked.connect(lambda: self._on_tool_selected("measure"))
        self.btn_clear_markers.clicked.connect(self._on_clear_markers)

    # ------------------------------------------------------------------
    # Viewport Lazy Creation
    # ------------------------------------------------------------------
    def _ensure_viewport(self) -> PointCloudViewport:
        if self.viewport is None:
            self.viewport = PointCloudViewport(
                lod_budget=self.spin_lod_budget.value(),
                point_size=float(self.slider_point_size.value()),
            )
            self.viewport.display_changed.connect(self._on_display_changed)
            self.viewport.fps_updated.connect(self._on_fps_updated)
            self.viewport.measure_updated.connect(self._on_measure_updated)
            self.viewport.set_hud_visible(self.chk_hud.isChecked())
            self.viewport_stack.addWidget(self.viewport)
            self._viewport_initialized = True
        return self.viewport

    # ------------------------------------------------------------------
    # State Machine
    # ------------------------------------------------------------------
    def _sync_button_states(self) -> None:
        has_cloud = self._cloud is not None
        status = self._cloud.rendering_status if has_cloud and self._cloud is not None else None
        is_rendered = status == RenderStatus.RENDERED

        busy = self._is_loading or self._is_rendering
        self.btn_upload.setEnabled(not busy)
        self.btn_render.setEnabled((not busy) and has_cloud and (not is_rendered))
        self.btn_reset_view.setEnabled((not busy) and is_rendered)
        self.btn_zoom_in.setEnabled((not busy) and is_rendered)
        self.btn_zoom_out.setEnabled((not busy) and is_rendered)
        for btn in (self.btn_view_top, self.btn_view_front, self.btn_view_side, self.btn_view_iso):
            btn.setEnabled((not busy) and is_rendered)
        self.btn_output.setEnabled((not busy) and has_cloud)

        has_rgb = bool(has_cloud and self._cloud is not None and self._cloud.stats.has_rgb)
        self.combo_color_mode.setEnabled((not busy) and is_rendered and has_rgb)
        self.slider_point_size.setEnabled((not busy) and is_rendered)
        self.spin_lod_budget.setEnabled(not busy)
        self.btn_apply_lod.setEnabled((not busy) and is_rendered)
        self.chk_edl.setEnabled((not busy) and is_rendered)
        self.chk_hud.setEnabled((not busy) and is_rendered)
        for btn in (
            self.btn_tool_nav,
            self.btn_tool_pan,
            self.btn_tool_pick,
            self.btn_tool_measure,
            self.btn_clear_markers,
        ):
            btn.setEnabled((not busy) and is_rendered)
        # Decision #3: enabled on load; disabled only while current status is already saved.
        needs_save = has_cloud and (
            self._saved_upload_id is None or status != self._saved_upload_status
        )
        self.btn_send.setEnabled((not busy) and needs_save)
        self.btn_history.setEnabled(not busy)

        self.progress_bar.setVisible(self._is_loading)
        self.btn_cancel.setVisible(self._is_loading)

    def _release_current_cloud(self) -> None:
        if self.viewport is not None:
            self.viewport.clear_scene()
        self.viewport_stack.setCurrentIndex(0)
        if self._cloud is not None:
            self._cloud.release()
            self._cloud = None
        self._saved_upload_id = None
        self._saved_upload_status = None
        self.output_panel.clear()
        self.output_panel.setVisible(False)
        self._fps = 0.0
        self._displayed_pts = 0
        self._total_pts = 0
        self._is_preview = False
        self.lbl_fps.setText("FPS: —")
        self.lbl_points.setText("Points: 0 / 0")
        gc.collect()

    # ------------------------------------------------------------------
    # Actions: Upload & Background Loading
    # ------------------------------------------------------------------
    def _on_upload_clicked(self) -> None:
        file_str, _ = QFileDialog.getOpenFileName(
            self,
            "Select Point Cloud File",
            str(Path.cwd()),
            _FILE_DIALOG_FILTER,
        )
        if not file_str:
            return
        self.start_load_file(Path(file_str))

    def start_load_file(self, file_path: Path) -> None:
        """Start loading ``file_path`` on a background worker thread."""
        if self._is_loading or self._is_rendering:
            return

        # Release previous cloud memory BEFORE loading a new one (8 GB RAM discipline)
        self._release_current_cloud()

        ext = file_path.suffix.lower()
        if ext not in SUPPORTED_EXTENSIONS:
            self.lbl_active_file.setText("No file loaded")
            self.lbl_state.setText("Unsupported file format")
            QMessageBox.warning(
                self,
                "Unsupported File Format",
                f"'{file_path.name}' is not supported.\n"
                f"Supported formats: {', '.join(SUPPORTED_EXTENSIONS)}",
            )
            self._sync_button_states()
            return

        self._is_loading = True
        self.progress_bar.setValue(0)
        self.btn_cancel.setEnabled(True)
        self.lbl_active_file.setText(f"Loading:\n{file_path.name}")
        self.lbl_placeholder_title.setText(f"Loading {file_path.name}…")
        self.lbl_placeholder_hint.setText("You can cancel at any time from the status bar below.")
        self.lbl_state.setText(f"Loading {file_path.name}…")
        self._sync_button_states()

        thread = QThread(self)
        worker = PointCloudLoadWorker(file_path)
        worker.moveToThread(thread)

        thread.started.connect(worker.run)
        worker.progress.connect(self._on_load_progress)
        worker.finished.connect(self._on_load_finished)
        worker.failed.connect(self._on_load_failed)
        worker.cancelled.connect(self._on_load_cancelled)

        # Ensure thread exits cleanly after any terminal signal
        worker.finished.connect(thread.quit)
        worker.failed.connect(thread.quit)
        worker.cancelled.connect(thread.quit)
        thread.finished.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)
        thread.finished.connect(self._on_load_thread_closed)

        self._load_thread = thread
        self._load_worker = worker
        thread.start()

    def _on_load_progress(self, percent: int, message: str) -> None:
        self.progress_bar.setValue(percent)
        self.lbl_state.setText(message)

    def _on_cancel_clicked(self) -> None:
        if self._load_worker is not None and not self._load_worker.is_cancelled:
            self.btn_cancel.setEnabled(False)
            self.lbl_state.setText("Cancelling load…")
            self._load_worker.request_cancel()

    def _on_load_finished(self, cloud: PointCloudData) -> None:
        self._is_loading = False
        self._cloud = cloud
        stats = cloud.stats
        self._total_pts = stats.total_points
        self._displayed_pts = 0

        warn_suffix = (
            f"\n⚠ {stats.skipped_invalid_points:,} invalid pts skipped"
            if stats.skipped_invalid_points > 0
            else ""
        )
        self.lbl_active_file.setText(
            f"{stats.file_name}\n({stats.file_format} • {stats.total_points:,} pts){warn_suffix}"
        )
        if stats.skipped_invalid_points > 0:
            self.lbl_active_file.setStyleSheet(
                f"background-color: #2C2516; color: #FDE68A; border: 1px solid {ACCENT_AMBER}; "
                "border-radius: 6px; padding: 8px; font-size: 12px;"
            )
        else:
            self.lbl_active_file.setStyleSheet("")

        self.output_panel.update_stats(stats, cloud.rendering_status)
        self.lbl_placeholder_title.setText(f"Ready to Render: {stats.file_name}")
        self.lbl_placeholder_hint.setText(
            f"{stats.total_points:,} valid points loaded ({stats.file_format}).\n"
            "Click 'Render' to display the interactive 3D point cloud."
        )
        self.lbl_state.setText(f"Loaded {stats.file_name} — {cloud.rendering_status.value}")
        self.lbl_points.setText(f"Points: 0 / {stats.total_points:,}")
        self._sync_button_states()

    def _on_load_failed(self, title: str, message: str) -> None:
        self._is_loading = False
        self._cloud = None
        self.lbl_active_file.setText("No file loaded")
        self.lbl_active_file.setStyleSheet("")
        self.lbl_placeholder_title.setText("No Point Cloud Rendered")
        self.lbl_placeholder_hint.setText(
            "Click 'Upload Point Cloud' to load a .ply, .las, .laz, or .pcd file,\n"
            "then click 'Render' to explore it in interactive 3D."
        )
        self.lbl_state.setText(f"Load failed: {title}")
        self._sync_button_states()
        QMessageBox.critical(self, title, message)

    def _on_load_cancelled(self) -> None:
        self._is_loading = False
        self._cloud = None
        self.lbl_active_file.setText("No file loaded")
        self.lbl_active_file.setStyleSheet("")
        self.lbl_placeholder_title.setText("No Point Cloud Rendered")
        self.lbl_placeholder_hint.setText(
            "Loading was cancelled. Click 'Upload Point Cloud' to choose another file."
        )
        self.lbl_state.setText("Load cancelled")
        self._sync_button_states()

    def _on_load_thread_closed(self) -> None:
        self._load_thread = None
        self._load_worker = None

    # ------------------------------------------------------------------
    # Actions: Rendering, Camera, Output, Send to Server
    # ------------------------------------------------------------------
    def _on_render_clicked(self) -> None:
        if self._cloud is None or self._is_loading or self._is_rendering:
            return

        self._is_rendering = True
        self._cloud.rendering_status = RenderStatus.RENDERING
        self.output_panel.update_render_status(RenderStatus.RENDERING)
        self.lbl_state.setText(f"Rendering {self._cloud.stats.file_name}…")
        self._sync_button_states()

        # Paint the status change before creating/uploading VTK buffers.
        from PySide6.QtWidgets import QApplication

        QApplication.processEvents()

        try:
            vp = self._ensure_viewport()
            self.viewport_stack.setCurrentWidget(vp)
            vp.render_cloud(
                self._cloud,
                lod_budget=self.spin_lod_budget.value(),
            )
            self._is_rendering = False
            # Sync UI controls to actual rendered state
            self.combo_color_mode.blockSignals(True)
            mode_idx = 0 if vp.manager.color_mode == "rgb" else 1
            self.combo_color_mode.setCurrentIndex(mode_idx)
            self.combo_color_mode.blockSignals(False)
            self.chk_edl.blockSignals(True)
            self.chk_edl.setChecked(vp.manager.edl_enabled)
            self.chk_edl.blockSignals(False)
            self.btn_tool_nav.setChecked(True)
            self.lbl_tool_readout.setText(
                "Use Pick for XYZ coordinates or Measure for 2-point distance."
            )
            self.output_panel.update_render_status(self._cloud.rendering_status)
            self.lbl_state.setText(f"Rendered — {self._cloud.stats.file_name}")
        except Exception as exc:
            logger.exception("Rendering failed for '%s'.", self._cloud.stats.file_name)
            self._is_rendering = False
            self._cloud.rendering_status = RenderStatus.FAILED
            self.viewport_stack.setCurrentIndex(0)
            self.lbl_placeholder_title.setText("Rendering Failed")
            self.lbl_placeholder_hint.setText(str(exc))
            self.output_panel.update_render_status(RenderStatus.FAILED)
            self.lbl_state.setText("Rendering failed")
            QMessageBox.critical(
                self,
                "Rendering Failed",
                f"Could not render '{self._cloud.stats.file_name}':\n{exc}",
            )
        finally:
            self._sync_button_states()

    def _on_reset_view(self) -> None:
        if self.viewport is not None:
            self.viewport.reset_view()

    def _on_zoom_in(self) -> None:
        if self.viewport is not None:
            self.viewport.zoom_in()

    def _on_zoom_out(self) -> None:
        if self.viewport is not None:
            self.viewport.zoom_out()

    def _on_view_preset(self, preset: str) -> None:
        if self.viewport is not None:
            self.viewport.set_view_preset(preset)  # type: ignore[arg-type]

    def _on_color_mode_changed(self, _index: int) -> None:
        if self.viewport is not None:
            mode = self.combo_color_mode.currentData()
            self.viewport.set_color_mode(mode)

    def _on_point_size_changed(self, value: int) -> None:
        self.lbl_point_size.setText(f"Pt Size: {value}")
        if self.viewport is not None:
            self.viewport.set_point_size(float(value))

    def _on_apply_lod(self) -> None:
        if self.viewport is not None:
            budget = self.spin_lod_budget.value()
            self.viewport.set_lod_budget(budget)
            self.lbl_state.setText(f"LOD preview budget updated to {budget:,} points")

    def _on_edl_toggled(self, checked: bool) -> None:
        if self.viewport is None:
            return
        actual = self.viewport.set_edl_enabled(checked)
        if actual != checked:
            self.chk_edl.blockSignals(True)
            self.chk_edl.setChecked(actual)
            self.chk_edl.blockSignals(False)

    def _on_hud_toggled(self, checked: bool) -> None:
        if self.viewport is not None:
            self.viewport.set_hud_visible(checked)

    def _on_tool_selected(self, tool: str) -> None:
        if self.viewport is not None:
            self.viewport.set_tool(tool)  # type: ignore[arg-type]

    def _on_clear_markers(self) -> None:
        if self.viewport is not None:
            self.viewport.clear_annotations()

    def _on_measure_updated(self, text: str) -> None:
        if text:
            self.lbl_tool_readout.setText(text)
            self.lbl_state.setText(text)
        else:
            self.lbl_tool_readout.setText(
                "Use Pick for XYZ coordinates or Measure for 2-point distance."
            )

    def _on_guide_clicked(self) -> None:
        dialog = ControlsGuideDialog(self)
        dialog.exec()

    def _on_output_clicked(self) -> None:
        if self._cloud is None:
            return
        self.output_panel.update_stats(self._cloud.stats, self._cloud.rendering_status)
        self.output_panel.setVisible(not self.output_panel.isVisible())

    def _on_send_clicked(self) -> None:
        if self._cloud is None or self._is_loading or self._is_rendering:
            return
        # Disable immediately to guard against rapid double-clicks.
        self.btn_send.setEnabled(False)
        try:
            row_id, action = self._repository.save_or_update(
                self._cloud.stats,
                self._cloud.rendering_status,
                existing_id=self._saved_upload_id,
            )
            self._saved_upload_id = row_id
            self._saved_upload_status = self._cloud.rendering_status
        except Exception as exc:
            logger.exception("Failed saving upload record to SQLite.")
            self._sync_button_states()
            QMessageBox.critical(
                self,
                "Database Save Failed",
                f"Could not save the record to the local SQLite database:\n{exc}",
            )
            return

        verb = "Saved new record" if action == "inserted" else "Updated existing record"
        self.lbl_state.setText(
            f"{verb} #{row_id} ({self._cloud.rendering_status.value}) in local SQLite"
        )
        self._sync_button_states()
        QMessageBox.information(
            self,
            "Record Saved (Local SQLite)",
            f"{verb} #{row_id} in the local SQLite database (no remote server).\n\n"
            f"File: {self._cloud.stats.file_name}\n"
            f"Format: {self._cloud.stats.file_format}\n"
            f"Points: {self._cloud.stats.total_points:,}\n"
            f"Rendering Status: {self._cloud.rendering_status.value}\n\n"
            f"Database: {self._repository.db_path}",
        )

    def _on_history_clicked(self) -> None:
        dialog = HistoryDialog(self._repository, self)
        dialog.exec()

    # ------------------------------------------------------------------
    # Viewport Metrics
    # ------------------------------------------------------------------
    def _on_display_changed(self, displayed: int, total: int, is_preview: bool) -> None:
        self._displayed_pts = displayed
        self._total_pts = total
        self._is_preview = is_preview
        mode_tag = " (preview)" if is_preview else ""
        self.lbl_points.setText(f"Points: {displayed:,} / {total:,}{mode_tag}")

    def _on_fps_updated(self, fps: float) -> None:
        self._fps = fps
        self.lbl_fps.setText(f"FPS: {fps:.1f}")

    # ------------------------------------------------------------------
    # Clean Shutdown
    # ------------------------------------------------------------------
    def closeEvent(self, event) -> None:
        if self._load_worker is not None:
            self._load_worker.request_cancel()
        if self._load_thread is not None:
            self._load_thread.quit()
            self._load_thread.wait(5000)

        if self.viewport is not None:
            self.viewport.close_safely()
        if self._cloud is not None:
            self._cloud.release()
            self._cloud = None

        super().closeEvent(event)
