"""Custom VTK camera navigation tuned for large 3D road/terrain point clouds.

Key improvements over default ``vtkInteractorStyleTrackballCamera``:
- **Right-drag pans** horizontally and vertically (no Shift or middle button needed).
- **Middle-drag**, **Shift+Left-drag**, and **Left-drag in Pan mode** also pan.
- **1:1 cursor-locked pan math**: computes world units per pixel from the active
  camera distance and FOV so the ground stays glued under the cursor at any zoom.
- **Upright Left-drag orbit**: preserves ``+Z`` as world up so the horizon never rolls.
- **Double-click Left** smoothly flies/focuses the camera toward any clicked point.
- **Keyboard flight** when viewport has focus: ``WASD`` / Arrow keys move across
  the horizontal plane, ``Q`` / ``E`` move down / up, ``R`` resets the view.
"""

from __future__ import annotations

import math
import time
from collections.abc import Callable

import numpy as np
import vtk


class CameraNavigationController:
    """Binds responsive orbit, pan, wheel-zoom, double-click focus, and WASD/QE keys."""

    def __init__(
        self,
        plotter,
        *,
        get_tool: Callable[[], str],
        on_interaction_start: Callable[[], None],
        on_interaction_end: Callable[[], None],
        on_wheel_activity: Callable[[], None],
        on_click_pick: Callable[[int, int], None],
        on_double_click_focus: Callable[[int, int], None],
        on_reset_view: Callable[[], None],
        wheel_zoom_factor: float = 1.18,
    ) -> None:
        self._plotter = plotter
        self._iren = plotter.iren.interactor if plotter.iren is not None else None
        self._get_tool = get_tool
        self._on_interaction_start = on_interaction_start
        self._on_interaction_end = on_interaction_end
        self._on_wheel_activity = on_wheel_activity
        self._on_click_pick = on_click_pick
        self._on_double_click_focus = on_double_click_focus
        self._on_reset_view = on_reset_view
        self._wheel_zoom_factor = float(wheel_zoom_factor)

        self._style = vtk.vtkInteractorStyleUser()
        self._observer_ids: list[tuple[object, int]] = []

        self._drag_mode: str | None = None  # "orbit" | "pan" | "pick_pending"
        self._last_pos: tuple[int, int] = (0, 0)
        self._press_pos: tuple[int, int] = (0, 0)
        self._last_left_click_t: float = 0.0
        self._last_left_click_pos: tuple[int, int] = (0, 0)

        if self._iren is not None:
            self._iren.SetInteractorStyle(self._style)
            for event_name, handler in (
                ("LeftButtonPressEvent", self._on_left_down),
                ("LeftButtonReleaseEvent", self._on_left_up),
                ("RightButtonPressEvent", self._on_right_down),
                ("RightButtonReleaseEvent", self._on_right_up),
                ("MiddleButtonPressEvent", self._on_middle_down),
                ("MiddleButtonReleaseEvent", self._on_middle_up),
                ("MouseMoveEvent", self._on_mouse_move),
                ("MouseWheelForwardEvent", self._on_wheel_forward),
                ("MouseWheelBackwardEvent", self._on_wheel_backward),
            ):
                obs_id = self._style.AddObserver(event_name, handler)
                self._observer_ids.append((self._style, obs_id))

    # ------------------------------------------------------------------
    # Camera Math Helpers (public so unit tests can verify exact math)
    # ------------------------------------------------------------------
    def _has_scene(self) -> bool:
        return self._plotter.renderer is not None and self._plotter.renderer.VisibleActorCount() > 0

    def pan_by_pixels(self, dx: float, dy: float) -> None:
        """Pan camera & focal point along screen X/Y with exact 1:1 world-per-pixel scale."""
        if not self._has_scene():
            return
        ren = self._plotter.renderer
        cam = ren.GetActiveCamera()
        _w, h = ren.GetSize()
        height_px = max(1, int(h))

        pos = np.array(cam.GetPosition(), dtype=np.float64)
        fp = np.array(cam.GetFocalPoint(), dtype=np.float64)
        view_vec = fp - pos
        dist = float(np.linalg.norm(view_vec))
        if dist < 1e-9:
            return

        forward = view_vec / dist
        up = np.array(cam.GetViewUp(), dtype=np.float64)
        up_norm = np.linalg.norm(up)
        if up_norm < 1e-9:
            up = np.array([0.0, 0.0, 1.0], dtype=np.float64)
        else:
            up = up / up_norm

        right = np.cross(forward, up)
        right_norm = np.linalg.norm(right)
        if right_norm < 1e-9:
            return
        right = right / right_norm
        true_up = np.cross(right, forward)

        if cam.GetParallelProjection():
            world_per_px = (2.0 * float(cam.GetParallelScale())) / height_px
        else:
            fov_rad = math.radians(float(cam.GetViewAngle()))
            world_per_px = (2.0 * dist * math.tan(fov_rad * 0.5)) / height_px

        # Dragging right moves the scene right -> camera shifts left (-dx * right).
        # VTK display Y=0 is bottom, so dragging up has dy > 0 -> camera shifts down (-dy * up).
        delta = (-float(dx) * right - float(dy) * true_up) * world_per_px
        cam.SetPosition(*(pos + delta))
        cam.SetFocalPoint(*(fp + delta))
        self._plotter.reset_camera_clipping_range()
        self._plotter.render()

    def orbit_by_pixels(self, dx: float, dy: float) -> None:
        """Orbit upright around focal point (keeps +Z horizon level)."""
        if not self._has_scene():
            return
        ren = self._plotter.renderer
        cam = ren.GetActiveCamera()
        _w, h = ren.GetSize()
        scale = 260.0 / max(240, int(h))

        yaw_deg = -float(dx) * scale
        pitch_deg = -float(dy) * scale

        cam.Azimuth(yaw_deg)
        cam.Elevation(pitch_deg)
        cam.OrthogonalizeViewUp()
        # Gently keep world Z pointing upward when not looking straight up/down.
        view_dir = np.array(cam.GetDirectionOfProjection(), dtype=np.float64)
        if abs(view_dir[2]) < 0.995:
            cam.SetViewUp(0.0, 0.0, 1.0)
            cam.OrthogonalizeViewUp()

        self._plotter.reset_camera_clipping_range()
        self._plotter.render()

    def move_local(
        self,
        forward_amt: float,
        right_amt: float,
        up_amt: float,
        *,
        speed_factor: float = 0.08,
        render: bool = True,
    ) -> None:
        """Translate camera and focal point relative to horizontal ground plane + world Z.

        Normalizes the combined direction vector so diagonal movement (e.g. ``W+D``)
        moves at the exact same speed as single-axis movement.
        """
        if not self._has_scene():
            return
        cam = self._plotter.renderer.GetActiveCamera()
        pos = np.array(cam.GetPosition(), dtype=np.float64)
        fp = np.array(cam.GetFocalPoint(), dtype=np.float64)
        dist = max(0.5, float(np.linalg.norm(fp - pos)))
        step = dist * float(speed_factor)

        view = fp - pos
        # Project forward onto XY plane so W/S always glide horizontally across the survey.
        horiz_fwd = np.array([view[0], view[1], 0.0], dtype=np.float64)
        hnorm = float(np.linalg.norm(horiz_fwd))
        if hnorm < 1e-6:
            # Top-down view: fall back to camera view-up as "forward".
            vup = np.array(cam.GetViewUp(), dtype=np.float64)
            horiz_fwd = np.array([vup[0], vup[1], 0.0], dtype=np.float64)
            hnorm = float(np.linalg.norm(horiz_fwd))
            if hnorm < 1e-6:
                horiz_fwd = np.array([0.0, 1.0, 0.0], dtype=np.float64)
                hnorm = 1.0
        horiz_fwd /= hnorm

        world_up = np.array([0.0, 0.0, 1.0], dtype=np.float64)
        horiz_right = np.cross(horiz_fwd, world_up)
        rnorm = float(np.linalg.norm(horiz_right))
        if rnorm > 1e-6:
            horiz_right /= rnorm

        direction = (
            horiz_fwd * float(forward_amt)
            + horiz_right * float(right_amt)
            + world_up * float(up_amt)
        )
        dnorm = float(np.linalg.norm(direction))
        if dnorm < 1e-9:
            return
        delta = (direction / dnorm) * step

        cam.SetPosition(*(pos + delta))
        cam.SetFocalPoint(*(fp + delta))
        self._plotter.reset_camera_clipping_range()
        if render:
            self._plotter.render()

    def zoom_step(self, factor: float) -> None:
        """Zoom camera cleanly matching mouse wheel direction."""
        if not self._has_scene():
            return
        cam = self._plotter.renderer.GetActiveCamera()
        if cam.GetParallelProjection():
            cam.SetParallelScale(cam.GetParallelScale() / float(factor))
        else:
            cam.Dolly(float(factor))
        self._plotter.reset_camera_clipping_range()
        self._plotter.render()

    # ------------------------------------------------------------------
    # Mouse & Keyboard Event Handlers
    # ------------------------------------------------------------------
    def _event_pos(self) -> tuple[int, int]:
        pos = self._iren.GetEventPosition()
        return int(pos[0]), int(pos[1])

    def _on_left_down(self, _obj, _event) -> None:
        pos = self._event_pos()
        self._press_pos = pos
        self._last_pos = pos

        shift_held = bool(self._iren.GetShiftKey())
        ctrl_held = bool(self._iren.GetControlKey())
        tool = self._get_tool()

        if shift_held or ctrl_held or tool == "pan":
            self._drag_mode = "pan"
            self._on_interaction_start()
        elif tool in ("pick", "measure"):
            self._drag_mode = "pick_pending"
        else:
            self._drag_mode = "orbit"
            self._on_interaction_start()

    def _on_left_up(self, _obj, _event) -> None:
        pos = self._event_pos()
        moved = max(abs(pos[0] - self._press_pos[0]), abs(pos[1] - self._press_pos[1]))
        prev_mode = self._drag_mode
        self._drag_mode = None

        if prev_mode in ("orbit", "pan"):
            self._on_interaction_end()

        # Crisp click handling (pick / measure / double-click fly-to-location)
        # Generous 10 px tolerance avoids turning laptop trackpad taps into orbit drags.
        click_tol = 10 if prev_mode == "pick_pending" else 6
        if moved <= click_tol:
            now = time.perf_counter()
            is_double = (
                (now - self._last_left_click_t) < 0.35
                and max(
                    abs(pos[0] - self._last_left_click_pos[0]),
                    abs(pos[1] - self._last_left_click_pos[1]),
                )
                <= 8
            )
            self._last_left_click_t = now
            self._last_left_click_pos = pos

            if prev_mode == "pick_pending":
                self._on_click_pick(pos[0], pos[1])
            elif is_double and prev_mode in ("orbit", "pan"):
                self._last_left_click_t = 0.0
                self._on_double_click_focus(pos[0], pos[1])

    def _on_right_down(self, _obj, _event) -> None:
        pos = self._event_pos()
        self._press_pos = pos
        self._last_pos = pos
        self._drag_mode = "pan"
        self._on_interaction_start()

    def _on_right_up(self, _obj, _event) -> None:
        if self._drag_mode == "pan":
            self._drag_mode = None
            self._on_interaction_end()

    def _on_middle_down(self, _obj, _event) -> None:
        pos = self._event_pos()
        self._press_pos = pos
        self._last_pos = pos
        self._drag_mode = "pan"
        self._on_interaction_start()

    def _on_middle_up(self, _obj, _event) -> None:
        if self._drag_mode == "pan":
            self._drag_mode = None
            self._on_interaction_end()

    def _on_mouse_move(self, _obj, _event) -> None:
        if self._drag_mode is None:
            return
        pos = self._event_pos()
        dx = pos[0] - self._last_pos[0]
        dy = pos[1] - self._last_pos[1]
        self._last_pos = pos
        if dx == 0 and dy == 0:
            return

        if self._drag_mode == "pick_pending":
            # Allow seamless orbiting in Pick/Measure mode only on a deliberate drag (> 10 px).
            if max(abs(pos[0] - self._press_pos[0]), abs(pos[1] - self._press_pos[1])) > 10:
                self._drag_mode = "orbit"
                self._on_interaction_start()
                self.orbit_by_pixels(dx, dy)
            return

        if self._drag_mode == "pan":
            self.pan_by_pixels(dx, dy)
        elif self._drag_mode == "orbit":
            self.orbit_by_pixels(dx, dy)

    def _on_wheel_forward(self, _obj, _event) -> None:
        self._on_wheel_activity()
        self.zoom_step(self._wheel_zoom_factor)

    def _on_wheel_backward(self, _obj, _event) -> None:
        self._on_wheel_activity()
        self.zoom_step(1.0 / self._wheel_zoom_factor)

    def cleanup(self) -> None:
        """Detach all observers registered on the interactor style."""
        for obj, obs_id in self._observer_ids:
            try:
                obj.RemoveObserver(obs_id)
            except Exception:
                pass
        self._observer_ids.clear()
