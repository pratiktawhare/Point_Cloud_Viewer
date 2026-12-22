"""Qt widget wrapping a PyVista ``QtInteractor`` with LOD switching and picking."""

from __future__ import annotations

import logging
import time
from typing import Literal

import numpy as np
from PySide6.QtCore import QEvent, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QApplication,
    QComboBox,
    QLineEdit,
    QVBoxLayout,
    QWidget,
)
from pyvistaqt import QtInteractor

from app.core.models import PointCloudData
from app.core.sampling import DEFAULT_LOD_BUDGET, SamplingMethod
from app.rendering.manager import (
    DEFAULT_POINT_SIZE,
    ColorMode,
    PointCloudSceneManager,
    ViewPreset,
)
from app.rendering.navigation import CameraNavigationController
from app.ui.overlays import ViewportHudOverlay

logger = logging.getLogger(__name__)

DEFAULT_IDLE_RESTORE_MS = 300
InteractionTool = Literal["navigate", "pan", "pick", "measure"]


class PointCloudViewport(QWidget):
    """Embedded 3D point cloud viewport suitable for any PySide6 layout.

    Switches automatically to the LOD preview actor during mouse orbit, pan,
    and wheel zooming, then restores full resolution after a short idle debounce.
    """

    display_changed = Signal(int, int, bool)  # displayed_points, total_points, is_preview
    fps_updated = Signal(float)
    point_picked = Signal(float, float, float)  # real float64 world x, y, z
    measure_updated = Signal(str)  # formatted status/result text

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        lod_budget: int = DEFAULT_LOD_BUDGET,
        sampling_method: SamplingMethod = "random",
        point_size: float = DEFAULT_POINT_SIZE,
        idle_restore_ms: int = DEFAULT_IDLE_RESTORE_MS,
    ) -> None:
        super().__init__(parent)
        self._closed = False
        self._interacting = False
        self._tool: InteractionTool = "navigate"
        self._press_pos: tuple[int, int] | None = None
        self._fps_val = 0.0
        self._displayed_val = 0
        self._total_val = 0
        self._is_preview_val = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self._interactor = QtInteractor(self)
        self._interactor.setMinimumSize(320, 240)
        self._interactor.interactor.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        layout.addWidget(self._interactor.interactor)

        # Optional translucent HUD overlay anchored to top-left corner
        self._hud = ViewportHudOverlay(self)
        self._hud.move(12, 12)
        self._hud.setVisible(True)

        self._restore_timer = QTimer(self)
        self._restore_timer.setSingleShot(True)
        self._restore_timer.setInterval(int(idle_restore_ms))
        self._restore_timer.timeout.connect(self._restore_full_resolution)

        # Smooth camera focus animation (double-click fly-to-location)
        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(16)
        self._anim_timer.timeout.connect(self._step_focus_animation)
        self._anim_steps = 0
        self._anim_idx = 0
        self._anim_start_pos: np.ndarray | None = None
        self._anim_end_pos: np.ndarray | None = None
        self._anim_start_fp: np.ndarray | None = None
        self._anim_end_fp: np.ndarray | None = None

        # Smooth dt-based held-key flight loop (WASD / Arrows / Q / E)
        self._held_keys: set[int] = set()
        self._last_key_tick_t: float | None = None
        self._key_timer = QTimer(self)
        self._key_timer.setInterval(16)  # ~60 Hz smooth motion
        self._key_timer.timeout.connect(self._step_key_movement)
        self._MOVE_KEY_MAP = {
            int(Qt.Key.Key_W): (1.0, 0.0, 0.0),
            int(Qt.Key.Key_Up): (1.0, 0.0, 0.0),
            int(Qt.Key.Key_S): (-1.0, 0.0, 0.0),
            int(Qt.Key.Key_Down): (-1.0, 0.0, 0.0),
            int(Qt.Key.Key_A): (0.0, -1.0, 0.0),
            int(Qt.Key.Key_Left): (0.0, -1.0, 0.0),
            int(Qt.Key.Key_D): (0.0, 1.0, 0.0),
            int(Qt.Key.Key_Right): (0.0, 1.0, 0.0),
            int(Qt.Key.Key_E): (0.0, 0.0, 1.0),
            int(Qt.Key.Key_PageUp): (0.0, 0.0, 1.0),
            int(Qt.Key.Key_Q): (0.0, 0.0, -1.0),
            int(Qt.Key.Key_PageDown): (0.0, 0.0, -1.0),
        }
        self._app = QApplication.instance()
        if self._app is not None:
            self._app.installEventFilter(self)

        self._manager = PointCloudSceneManager(
            self._interactor,
            lod_budget=lod_budget,
            sampling_method=sampling_method,
            point_size=point_size,
            on_display_change=self._emit_display_changed,
            on_fps_update=self._emit_fps_updated,
        )

        self._nav = CameraNavigationController(
            self._interactor,
            get_tool=lambda: self._tool,
            on_interaction_start=self._on_interaction_start,
            on_interaction_end=self._on_interaction_end,
            on_wheel_activity=self._on_wheel_activity,
            on_click_pick=self._handle_click_pick,
            on_double_click_focus=self._handle_double_click_focus,
            on_reset_view=self.reset_view,
        )

    @property
    def manager(self) -> PointCloudSceneManager:
        return self._manager

    @property
    def interactor(self) -> QtInteractor:
        return self._interactor

    @property
    def tool(self) -> InteractionTool:
        return self._tool

    def render_cloud(
        self,
        cloud: PointCloudData,
        *,
        lod_budget: int | None = None,
        sampling_method: SamplingMethod | None = None,
    ) -> dict[str, float]:
        self._restore_timer.stop()
        timings = self._manager.render_cloud(
            cloud,
            lod_budget=lod_budget,
            sampling_method=sampling_method,
        )
        self._hud.raise_()
        return timings

    def clear_scene(self) -> None:
        self._stop_key_movement()
        self._restore_timer.stop()
        self._tool = "navigate"
        self._manager.clear_scene()

    def reset_view(self) -> None:
        self._restore_timer.stop()
        self._manager.set_preview_mode(False, render=False)
        self._manager.reset_view()

    def set_view_preset(self, preset: ViewPreset) -> None:
        self._restore_timer.stop()
        self._manager.set_preview_mode(False, render=False)
        self._manager.set_view_preset(preset)

    def zoom_in(self) -> None:
        self._manager.zoom_in()

    def zoom_out(self) -> None:
        self._manager.zoom_out()

    def set_color_mode(self, mode: ColorMode) -> None:
        self._manager.set_color_mode(mode)

    def set_point_size(self, size: float) -> None:
        self._manager.set_point_size(size)

    def set_edl_enabled(self, enabled: bool) -> bool:
        return self._manager.set_edl_enabled(enabled)

    def set_lod_budget(self, budget: int, *, sampling_method: SamplingMethod | None = None) -> None:
        self._restore_timer.stop()
        self._manager.set_lod_budget(budget, sampling_method=sampling_method)

    def set_hud_visible(self, visible: bool) -> None:
        self._hud.setVisible(visible)
        if visible:
            self._hud.raise_()

    def set_tool(self, tool: InteractionTool) -> None:
        self._tool = tool
        # Update cursor immediately so active mouse mode is unmistakable.
        cursor_map = {
            "navigate": Qt.CursorShape.ArrowCursor,
            "pan": Qt.CursorShape.OpenHandCursor,
            "pick": Qt.CursorShape.CrossCursor,
            "measure": Qt.CursorShape.CrossCursor,
        }
        self._interactor.interactor.setCursor(cursor_map.get(tool, Qt.CursorShape.ArrowCursor))
        if tool == "navigate":
            self.measure_updated.emit("")
        elif tool == "pan":
            self.measure_updated.emit("Pan mode: Left-drag to move horizontally/vertically")
        elif tool == "pick":
            self.measure_updated.emit("Pick mode: click a point to inspect world coordinates")
        elif tool == "measure":
            self.measure_updated.emit("Measure mode: click first point")

    def clear_annotations(self) -> None:
        self._manager.clear_annotations()
        if self._tool == "measure":
            self.measure_updated.emit("Measure mode: click first point")
        else:
            self.measure_updated.emit("")

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._hud.move(12, 12)
        self._hud.raise_()

    def close_safely(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._stop_key_movement()
        self._restore_timer.stop()
        self._anim_timer.stop()
        if self._app is not None:
            try:
                self._app.removeEventFilter(self)
            except Exception:
                pass
        self._nav.cleanup()
        self._manager.cleanup()
        try:
            self._interactor.close()
        except Exception:
            pass

    def closeEvent(self, event) -> None:
        self.close_safely()
        super().closeEvent(event)

    # ------------------------------------------------------------------
    # Smooth Held-Key Flight (Qt Application Event Filter)
    # ------------------------------------------------------------------
    def _should_capture_keys(self) -> bool:
        if self._closed or not self.isVisible() or not self._manager.is_rendered:
            return False
        win = self.window()
        if win is None or not win.isActiveWindow():
            return False
        # Ignore when a modal dialog (e.g., History / FileDialog / QMessageBox) is open
        if QApplication.activeModalWidget() is not None:
            return False
        focus = QApplication.focusWidget()
        if isinstance(focus, (QLineEdit, QAbstractSpinBox, QComboBox)):
            return False
        return True

    def eventFilter(self, watched, event) -> bool:
        etype = event.type()
        if etype == QEvent.Type.WindowDeactivate:
            self._stop_key_movement()
            return False

        if etype == QEvent.Type.KeyPress:
            if not self._should_capture_keys():
                return False
            # Skip Ctrl/Alt shortcuts so system/app shortcuts keep working
            if event.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier):
                return False
            key = int(event.key())
            if key == int(Qt.Key.Key_R) and not event.isAutoRepeat():
                self.reset_view()
                return True
            if key in self._MOVE_KEY_MAP:
                if not event.isAutoRepeat():
                    self._held_keys.add(key)
                    if not self._key_timer.isActive():
                        self._anim_timer.stop()
                        self._restore_timer.stop()
                        self._manager.set_preview_mode(True, render=False)
                        self._last_key_tick_t = time.perf_counter()
                        self._key_timer.start()
                        # Move immediately on first tap (zero OS repeat delay)
                        self._apply_held_keys(0.03)
                return True

        elif etype == QEvent.Type.KeyRelease:
            key = int(event.key())
            if key in self._held_keys and not event.isAutoRepeat():
                self._held_keys.discard(key)
                if not self._held_keys:
                    self._stop_key_movement(restore_full=True)
                return True

        return super().eventFilter(watched, event)

    def _stop_key_movement(self, *, restore_full: bool = False) -> None:
        self._held_keys.clear()
        self._last_key_tick_t = None
        if self._key_timer.isActive():
            self._key_timer.stop()
        if restore_full and not self._closed and not self._interacting:
            self._restore_timer.start()

    def _step_key_movement(self) -> None:
        if self._closed or not self._held_keys or not self._manager.is_rendered:
            self._stop_key_movement(restore_full=True)
            return
        now = time.perf_counter()
        dt = 0.016 if self._last_key_tick_t is None else min(0.05, max(0.001, now - self._last_key_tick_t))
        self._last_key_tick_t = now
        self._apply_held_keys(dt)

    def _apply_held_keys(self, dt: float) -> None:
        fwd = 0.0
        right = 0.0
        up = 0.0
        for key in self._held_keys:
            df, dr, du = self._MOVE_KEY_MAP[key]
            fwd += df
            right += dr
            up += du
        if fwd == 0.0 and right == 0.0 and up == 0.0:
            return
        # Move smoothly at ~0.65 * current_camera_distance per second (Shift boosts 2.2x)
        mods = QApplication.keyboardModifiers()
        boost = 2.2 if (mods & Qt.KeyboardModifier.ShiftModifier) else 1.0
        self._nav.move_local(fwd, right, up, speed_factor=0.65 * boost * dt, render=True)

    # ------------------------------------------------------------------
    # Internal Event Handlers
    # ------------------------------------------------------------------
    def _on_interaction_start(self) -> None:
        self._anim_timer.stop()
        self._interacting = True
        self._restore_timer.stop()
        self._manager.set_preview_mode(True, render=False)

    def _on_interaction_end(self) -> None:
        self._interacting = False
        self._restore_timer.start()

    def _on_wheel_activity(self) -> None:
        self._anim_timer.stop()
        self._manager.set_preview_mode(True, render=False)
        self._restore_timer.start()

    def _handle_click_pick(self, rx: int, ry: int) -> None:
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            # Handle High-DPI Qt logical vs VTK framebuffer pixel scaling if they differ.
            pick_x, pick_y = int(rx), int(ry)
            ren_win = self._interactor.ren_win
            widget = self._interactor.interactor
            if ren_win is not None and widget is not None and widget.width() > 0 and widget.height() > 0:
                rw_w, rw_h = ren_win.GetSize()
                if rw_w > 0 and rw_h > 0:
                    sx = rw_w / widget.width()
                    sy = rw_h / widget.height()
                    # Only rescale if VTK reported coordinates appear in logical space (e.g., 125/150% DPI)
                    if sx > 1.05 and pick_x <= widget.width() and pick_y <= widget.height():
                        pick_x = int(round(pick_x * sx))
                        pick_y = int(round(pick_y * sy))
            world_pt = self._manager.pick_world_point(pick_x, pick_y)
        finally:
            QApplication.restoreOverrideCursor()

        if world_pt is None or self._manager.cloud is None:
            self.measure_updated.emit("No point hit — try clicking directly on the cloud")
            return

        unit = self._manager.cloud.stats.unit_label
        wx, wy, wz = float(world_pt[0]), float(world_pt[1]), float(world_pt[2])
        self.point_picked.emit(wx, wy, wz)

        if self._tool == "pick":
            self._manager.show_picked_marker(world_pt)
            self.measure_updated.emit(
                f"Picked: X={wx:.3f}, Y={wy:.3f}, Z={wz:.3f} {unit}"
            )
        elif self._tool == "measure":
            res = self._manager.add_measure_point(world_pt)
            if res is None:
                self.measure_updated.emit(
                    f"Point A: ({wx:.3f}, {wy:.3f}, {wz:.3f}) — click Point B"
                )
            else:
                p1, p2, dist = res
                dx, dy, dz = p2 - p1
                self.measure_updated.emit(
                    f"Distance: {dist:.3f} {unit}  (ΔX={dx:.3f}, ΔY={dy:.3f}, ΔZ={dz:.3f})"
                )

    def _handle_double_click_focus(self, rx: int, ry: int) -> None:
        world_pt = self._manager.pick_world_point(rx, ry)
        if world_pt is None:
            return
        targets = self._manager.compute_focus_camera(world_pt, zoom_ratio=0.55)
        if targets is None:
            return
        new_pos, new_fp = targets
        cam = self._interactor.camera
        self._anim_start_pos = np.array(cam.GetPosition(), dtype=np.float64)
        self._anim_start_fp = np.array(cam.GetFocalPoint(), dtype=np.float64)
        self._anim_end_pos = new_pos
        self._anim_end_fp = new_fp
        self._anim_steps = 12
        self._anim_idx = 0
        self._manager.set_preview_mode(True, render=False)
        self._anim_timer.start()

        if self._manager.cloud is not None:
            u = self._manager.cloud.stats.unit_label
            self.measure_updated.emit(
                f"Focused: ({world_pt[0]:.2f}, {world_pt[1]:.2f}, {world_pt[2]:.2f}) {u}"
            )

    def _step_focus_animation(self) -> None:
        if (
            self._closed
            or self._anim_start_pos is None
            or self._anim_end_pos is None
            or self._anim_start_fp is None
            or self._anim_end_fp is None
        ):
            self._anim_timer.stop()
            return
        self._anim_idx += 1
        t = min(1.0, self._anim_idx / max(1, self._anim_steps))
        # Smooth cubic ease-out
        ease = 1.0 - (1.0 - t) ** 3
        pos = self._anim_start_pos + (self._anim_end_pos - self._anim_start_pos) * ease
        fp = self._anim_start_fp + (self._anim_end_fp - self._anim_start_fp) * ease
        cam = self._interactor.camera
        cam.SetPosition(*pos)
        cam.SetFocalPoint(*fp)
        self._interactor.reset_camera_clipping_range()
        self._interactor.render()

        if t >= 1.0:
            self._anim_timer.stop()
            self._restore_timer.start()

    def _restore_full_resolution(self) -> None:
        if not self._closed and not self._interacting:
            self._manager.set_preview_mode(False, render=True)

    def _emit_display_changed(self, displayed: int, total: int, is_preview: bool) -> None:
        self._displayed_val = displayed
        self._total_val = total
        self._is_preview_val = is_preview
        self._hud.update_metrics(self._fps_val, displayed, total, is_preview)
        self.display_changed.emit(displayed, total, is_preview)

    def _emit_fps_updated(self, fps: float) -> None:
        self._fps_val = fps
        self._hud.update_metrics(fps, self._displayed_val, self._total_val, self._is_preview_val)
        self.fps_updated.emit(fps)
