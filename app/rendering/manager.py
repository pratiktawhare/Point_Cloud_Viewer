"""PyVista/VTK scene manager for interactive 3D point cloud visualization.

Responsibilities:
- Build zero-copy ``pv.PolyData`` objects from origin-shifted ``float32`` positions
  and ``uint8`` RGB colors (or world-elevation scalars when RGB is unavailable).
- Maintain two lightweight actors — a spatially even LOD preview actor (default
  1.5M points) for fluid mouse interaction and a full-resolution actor restored
  automatically when the camera becomes idle.
- Provide color mode switching (RGB / Elevation with scalar bar), camera presets
  (Top / Front / Side / Isometric), point size control, Eye-Dome Lighting (EDL)
  toggle, world-coordinate point picking, and two-point distance measurement.
- Track real FPS and explicitly release GPU/CPU buffers when clearing/closing.

All methods touching VTK/PyVista objects MUST be called on the main Qt thread.
"""

from __future__ import annotations

import gc
import logging
import time
from collections import deque
from collections.abc import Callable
from typing import Literal

import numpy as np
import pyvista as pv
import vtk

from app.core.models import PointCloudData, RenderStatus
from app.core.sampling import DEFAULT_LOD_BUDGET, SamplingMethod, compute_lod_indices

logger = logging.getLogger(__name__)

ColorMode = Literal["rgb", "elevation"]
ViewPreset = Literal["top", "front", "side", "isometric"]
DisplayCallback = Callable[[int, int, bool], None]  # (displayed, total, is_preview)
FpsCallback = Callable[[float], None]

DEFAULT_POINT_SIZE = 2.0
DEFAULT_ZOOM_STEP = 1.25
DEFAULT_ELEVATION_CMAP = "turbo"
DEFAULT_BG_COLOR = "#14181F"


def _build_polydata(
    positions: np.ndarray,
    colors: np.ndarray | None,
    elevation: np.ndarray,
) -> pv.PolyData:
    """Create a ``pv.PolyData`` point cloud with minimal extra copies."""
    pos_contig = np.ascontiguousarray(positions, dtype=np.float32)
    mesh = pv.PolyData(pos_contig)
    if colors is not None:
        mesh.point_data["RGB"] = np.ascontiguousarray(colors, dtype=np.uint8)
    mesh.point_data["Elevation"] = np.ascontiguousarray(elevation, dtype=np.float32)
    return mesh


class PointCloudSceneManager:
    """Owns the active point cloud's VTK actors, LOD switching, and camera state."""

    def __init__(
        self,
        plotter: pv.BasePlotter,
        *,
        lod_budget: int = DEFAULT_LOD_BUDGET,
        sampling_method: SamplingMethod = "random",
        point_size: float = DEFAULT_POINT_SIZE,
        bg_color: str = DEFAULT_BG_COLOR,
        on_display_change: DisplayCallback | None = None,
        on_fps_update: FpsCallback | None = None,
    ) -> None:
        self._plotter = plotter
        self._lod_budget = max(10_000, int(lod_budget))
        self._sampling_method: SamplingMethod = sampling_method
        self._point_size = float(point_size)
        self._color_mode: ColorMode = "rgb"
        self._edl_enabled = False
        self._on_display_change = on_display_change
        self._on_fps_update = on_fps_update

        self._cloud: PointCloudData | None = None
        self._full_mesh: pv.PolyData | None = None
        self._preview_mesh: pv.PolyData | None = None
        self._full_actor = None
        self._preview_actor = None
        self._lod_indices: np.ndarray | None = None
        self._scalar_bar_actor = None

        # Measurement / picking overlay actors (always-visible markers, line, and labels)
        self._marker_actors: list[object] = []
        self._measure_points_world: list[np.ndarray] = []

        self._use_lod = False
        self._showing_preview = False
        self._initial_camera_pos = None
        self._elevation_range: tuple[float, float] = (0.0, 1.0)
        self._picker = vtk.vtkPointPicker()
        self._picker.SetTolerance(0.008)

        # Rolling frame-time tracking (measured from VTK render events)
        self._frame_times: deque[float] = deque(maxlen=20)
        self._last_fps: float = 0.0

        self._plotter.set_background(bg_color)

        self._render_window = self._plotter.ren_win
        self._render_end_observer_id = None
        self._render_start_observer_id = None
        self._frame_t0: float | None = None
        if self._render_window is not None:
            self._render_start_observer_id = self._render_window.AddObserver(
                "StartEvent", self._on_vtk_render_start
            )
            self._render_end_observer_id = self._render_window.AddObserver(
                "EndEvent", self._on_vtk_render_end
            )

    # ------------------------------------------------------------------
    # Properties
    # ------------------------------------------------------------------
    @property
    def cloud(self) -> PointCloudData | None:
        return self._cloud

    @property
    def is_rendered(self) -> bool:
        return self._full_actor is not None

    @property
    def is_showing_preview(self) -> bool:
        return self._showing_preview

    @property
    def lod_budget(self) -> int:
        return self._lod_budget

    @property
    def sampling_method(self) -> SamplingMethod:
        return self._sampling_method

    @property
    def point_size(self) -> float:
        return self._point_size

    @property
    def color_mode(self) -> ColorMode:
        return self._color_mode

    @property
    def edl_enabled(self) -> bool:
        return self._edl_enabled

    @property
    def last_fps(self) -> float:
        return self._last_fps

    @property
    def displayed_points(self) -> int:
        if self._cloud is None or self._full_actor is None:
            return 0
        if self._showing_preview and self._lod_indices is not None:
            return int(self._lod_indices.shape[0])
        return int(self._cloud.stats.total_points)

    @property
    def total_points(self) -> int:
        return int(self._cloud.stats.total_points) if self._cloud is not None else 0

    # ------------------------------------------------------------------
    # Rendering & Memory Lifecycle
    # ------------------------------------------------------------------
    def _remove_actor_safe(self, actor: object | None) -> None:
        if actor is None:
            return
        try:
            mapper = actor.GetMapper() if hasattr(actor, "GetMapper") else None
            self._plotter.remove_actor(actor, render=False)
            if mapper is not None:
                mapper.RemoveAllInputs()
        except Exception:
            pass

    def clear_scene(self) -> None:
        """Remove all actors, drop mesh references, and release GPU/CPU buffers."""
        self.clear_annotations(render=False)
        self._remove_scalar_bar()
        if self._edl_enabled:
            try:
                self._plotter.disable_eye_dome_lighting()
            except Exception:
                pass
            self._edl_enabled = False

        self._remove_actor_safe(self._full_actor)
        self._remove_actor_safe(self._preview_actor)
        self._full_actor = None
        self._preview_actor = None
        self._full_mesh = None
        self._preview_mesh = None
        self._lod_indices = None
        self._use_lod = False
        self._showing_preview = False
        self._initial_camera_pos = None
        self._frame_times.clear()
        self._last_fps = 0.0
        self._cloud = None

        self._plotter.clear()
        self._plotter.set_background(DEFAULT_BG_COLOR)
        gc.collect()
        self._notify_display()

    def render_cloud(
        self,
        cloud: PointCloudData,
        *,
        lod_budget: int | None = None,
        sampling_method: SamplingMethod | None = None,
        show_axes: bool = True,
    ) -> dict[str, float]:
        """Build VTK actors and render ``cloud`` at full resolution with LOD ready."""
        t_start = time.perf_counter()
        if lod_budget is not None:
            self._lod_budget = max(10_000, int(lod_budget))
        if sampling_method is not None:
            self._sampling_method = sampling_method

        cloud.rendering_status = RenderStatus.RENDERING
        self.clear_scene()
        self._cloud = cloud

        try:
            n_total = cloud.positions.shape[0]
            z_world = cloud.positions[:, 2].astype(np.float64) + float(cloud.origin[2])
            self._elevation_range = (float(cloud.stats.z_min), float(cloud.stats.z_max))
            elev_f32 = z_world.astype(np.float32)
            del z_world

            self._color_mode = "rgb" if cloud.stats.has_rgb and cloud.colors is not None else "elevation"

            t_mesh0 = time.perf_counter()
            self._full_mesh = _build_polydata(cloud.positions, cloud.colors, elev_f32)
            self._full_actor = self._add_cloud_actor(self._full_mesh, name="full_cloud")
            self._use_lod = n_total > self._lod_budget
            t_mesh_s = time.perf_counter() - t_mesh0

            t_lod0 = time.perf_counter()
            if self._use_lod:
                self._lod_indices = compute_lod_indices(
                    cloud.positions,
                    self._lod_budget,
                    method=self._sampling_method,
                )
                prev_pos = cloud.positions[self._lod_indices]
                prev_col = cloud.colors[self._lod_indices] if cloud.colors is not None else None
                prev_elev = elev_f32[self._lod_indices]
                self._preview_mesh = _build_polydata(prev_pos, prev_col, prev_elev)
                self._preview_actor = self._add_cloud_actor(self._preview_mesh, name="preview_cloud")
                self._preview_actor.SetVisibility(False)
                del prev_pos, prev_col, prev_elev
            del elev_f32
            t_lod_s = time.perf_counter() - t_lod0

            self._full_actor.SetVisibility(True)
            self._showing_preview = False

            if self._color_mode == "elevation":
                self._add_scalar_bar()

            if show_axes:
                self._plotter.add_axes(line_width=2, color="#CBD5E1")

            self._plotter.view_isometric()
            self._plotter.reset_camera(bounds=self._full_mesh.bounds)
            self._plotter.camera.zoom(1.05)
            self._plotter.reset_camera_clipping_range()
            self._initial_camera_pos = self._plotter.camera_position

            t_ren0 = time.perf_counter()
            self._plotter.render()
            t_ren_s = time.perf_counter() - t_ren0

            cloud.rendering_status = RenderStatus.RENDERED
            self._notify_display()

            total_s = time.perf_counter() - t_start
            logger.info(
                "Rendered %s (%s pts, lod=%s, mode=%s) in %.3fs (mesh=%.3fs, lod=%.3fs, first_render=%.3fs)",
                cloud.stats.file_name,
                f"{n_total:,}",
                f"{self._lod_indices.shape[0]:,}" if self._lod_indices is not None else "off",
                self._color_mode,
                total_s,
                t_mesh_s,
                t_lod_s,
                t_ren_s,
            )
            return {
                "mesh_build_s": t_mesh_s,
                "lod_build_s": t_lod_s,
                "first_render_s": t_ren_s,
                "total_s": total_s,
            }
        except Exception:
            cloud.rendering_status = RenderStatus.FAILED
            self.clear_scene()
            raise

    def _add_cloud_actor(self, mesh: pv.PolyData, name: str):
        """Add a flat-point actor (no spheres) configured for current color mode."""
        use_rgb = (self._color_mode == "rgb") and ("RGB" in mesh.point_data)
        if use_rgb:
            return self._plotter.add_points(
                mesh,
                name=name,
                scalars="RGB",
                rgb=True,
                render_points_as_spheres=False,
                point_size=self._point_size,
                show_scalar_bar=False,
                reset_camera=False,
                lighting=False,
            )
        return self._plotter.add_points(
            mesh,
            name=name,
            scalars="Elevation",
            cmap=DEFAULT_ELEVATION_CMAP,
            clim=self._elevation_range,
            render_points_as_spheres=False,
            point_size=self._point_size,
            show_scalar_bar=False,
            reset_camera=False,
            lighting=False,
        )

    def _add_scalar_bar(self) -> None:
        self._remove_scalar_bar()
        if self._full_actor is None or self._cloud is None:
            return
        try:
            title = f"Elevation ({self._cloud.stats.unit_label})"
            self._scalar_bar_actor = self._plotter.add_scalar_bar(
                title=title,
                mapper=self._full_actor.GetMapper(),
                color="#E6EDF3",
                title_font_size=14,
                label_font_size=12,
                vertical=True,
                position_x=0.90,
                position_y=0.18,
                height=0.62,
                width=0.07,
                n_labels=5,
                fmt="%.1f",
            )
        except Exception as exc:
            logger.warning("Could not add elevation scalar bar: %s", exc)

    def _remove_scalar_bar(self) -> None:
        if self._scalar_bar_actor is not None:
            try:
                self._plotter.remove_scalar_bar()
            except Exception:
                pass
            self._scalar_bar_actor = None

    # ------------------------------------------------------------------
    # Appearance Controls (Color Mode, Point Size, EDL)
    # ------------------------------------------------------------------
    def set_color_mode(self, mode: ColorMode) -> None:
        """Switch between ``"rgb"`` (when available) and ``"elevation"`` coloring."""
        if self._cloud is None or self._full_mesh is None:
            return
        if mode == "rgb" and not (self._cloud.stats.has_rgb and "RGB" in self._full_mesh.point_data):
            mode = "elevation"
        if mode == self._color_mode:
            return

        self._color_mode = mode
        was_preview = self._showing_preview

        self._remove_scalar_bar()
        self._remove_actor_safe(self._full_actor)
        self._remove_actor_safe(self._preview_actor)

        self._full_actor = self._add_cloud_actor(self._full_mesh, name="full_cloud")
        if self._preview_mesh is not None:
            self._preview_actor = self._add_cloud_actor(self._preview_mesh, name="preview_cloud")
            self._preview_actor.SetVisibility(was_preview)
            self._full_actor.SetVisibility(not was_preview)
        else:
            self._full_actor.SetVisibility(True)

        if self._color_mode == "elevation":
            self._add_scalar_bar()

        self._plotter.render()

    def set_point_size(self, size: float) -> None:
        """Adjust GL point size immediately across both full and preview actors."""
        self._point_size = max(1.0, min(12.0, float(size)))
        for actor in (self._full_actor, self._preview_actor):
            if actor is not None:
                actor.GetProperty().SetPointSize(self._point_size)
        if self._full_actor is not None:
            self._plotter.render()

    def set_edl_enabled(self, enabled: bool) -> bool:
        """Toggle Eye-Dome Lighting (EDL) for improved depth perception on dense clouds."""
        if self._full_actor is None:
            self._edl_enabled = False
            return False
        if enabled == self._edl_enabled:
            return self._edl_enabled
        try:
            if enabled:
                self._plotter.enable_eye_dome_lighting()
            else:
                self._plotter.disable_eye_dome_lighting()
            self._edl_enabled = bool(enabled)
            self._plotter.render()
        except Exception as exc:
            logger.warning("Eye-Dome Lighting toggle failed: %s", exc)
            self._edl_enabled = False
        return self._edl_enabled

    # ------------------------------------------------------------------
    # Level-of-Detail Switching
    # ------------------------------------------------------------------
    def set_preview_mode(self, enabled: bool, *, render: bool = False) -> None:
        """Toggle visibility between the LOD preview actor and full-resolution actor."""
        if not self._use_lod or self._full_actor is None or self._preview_actor is None:
            return
        if self._showing_preview == enabled:
            return

        self._showing_preview = enabled
        self._preview_actor.SetVisibility(enabled)
        self._full_actor.SetVisibility(not enabled)
        self._notify_display()
        if render:
            self._plotter.render()

    def set_lod_budget(self, budget: int, *, sampling_method: SamplingMethod | None = None) -> None:
        """Rebuild the LOD preview actor for a new point budget."""
        self._lod_budget = max(10_000, int(budget))
        if sampling_method is not None:
            self._sampling_method = sampling_method
        if self._cloud is None or self._full_mesh is None:
            return

        self._remove_actor_safe(self._preview_actor)
        self._preview_actor = None
        self._preview_mesh = None
        self._lod_indices = None

        n_total = self._cloud.positions.shape[0]
        self._use_lod = n_total > self._lod_budget
        if self._use_lod:
            self._lod_indices = compute_lod_indices(
                self._cloud.positions,
                self._lod_budget,
                method=self._sampling_method,
            )
            elev = self._full_mesh.point_data["Elevation"]
            prev_pos = self._cloud.positions[self._lod_indices]
            prev_col = self._cloud.colors[self._lod_indices] if self._cloud.colors is not None else None
            prev_elev = elev[self._lod_indices]
            self._preview_mesh = _build_polydata(prev_pos, prev_col, prev_elev)
            self._preview_actor = self._add_cloud_actor(self._preview_mesh, name="preview_cloud")
            self._preview_actor.SetVisibility(False)
            del prev_pos, prev_col, prev_elev

        self._showing_preview = False
        if self._full_actor is not None:
            self._full_actor.SetVisibility(True)
        self._notify_display()
        self._plotter.render()

    # ------------------------------------------------------------------
    # Camera Controls & Presets
    # ------------------------------------------------------------------
    def set_view_preset(self, preset: ViewPreset) -> None:
        """Move camera to a standard orthographic-aligned orientation."""
        if self._full_mesh is None:
            return
        if preset == "top":
            self._plotter.view_xy()
        elif preset == "front":
            self._plotter.view_xz()
        elif preset == "side":
            self._plotter.view_yz()
        else:
            self._plotter.view_isometric()
        self._plotter.reset_camera(bounds=self._full_mesh.bounds)
        self._plotter.camera.zoom(1.05)
        self._plotter.reset_camera_clipping_range()
        self._plotter.render()

    def reset_view(self) -> None:
        """Return the camera to the initial overview pose for the loaded cloud."""
        if self._full_mesh is None:
            return
        if self._initial_camera_pos is not None:
            self._plotter.camera_position = self._initial_camera_pos
        else:
            self._plotter.view_isometric()
            self._plotter.reset_camera(bounds=self._full_mesh.bounds)
        self._plotter.reset_camera_clipping_range()
        self._plotter.render()

    def compute_focus_camera(
        self,
        world_xyz: np.ndarray,
        *,
        zoom_ratio: float = 0.55,
    ) -> tuple[np.ndarray, np.ndarray] | None:
        """Compute target ``(new_pos, new_focal)`` centered on ``world_xyz``."""
        if self._cloud is None or self._full_mesh is None:
            return None
        cam = self._plotter.camera
        pos = np.array(cam.GetPosition(), dtype=np.float64)
        fp = np.array(cam.GetFocalPoint(), dtype=np.float64)
        offset = pos - fp
        dist = float(np.linalg.norm(offset))
        min_dist = max(2.0, float(self._full_mesh.length) * 0.02)
        new_dist = max(min_dist, dist * float(zoom_ratio))
        direction = (offset / dist) if dist > 1e-6 else np.array([1.0, 1.0, 0.8]) / np.sqrt(2.64)
        local_target = (np.asarray(world_xyz, dtype=np.float64) - self._cloud.origin)
        new_pos = local_target + direction * new_dist
        return new_pos, local_target

    def zoom_in(self, factor: float = DEFAULT_ZOOM_STEP) -> None:
        """Step the camera closer (matching forward mouse-wheel dolly)."""
        if self._full_mesh is None:
            return
        cam = self._plotter.camera
        if cam.GetParallelProjection():
            cam.SetParallelScale(cam.GetParallelScale() / float(factor))
        else:
            cam.Dolly(float(factor))
        self._plotter.reset_camera_clipping_range()
        self._plotter.render()

    def zoom_out(self, factor: float = DEFAULT_ZOOM_STEP) -> None:
        """Step the camera farther away (matching backward mouse-wheel dolly)."""
        if self._full_mesh is None:
            return
        cam = self._plotter.camera
        if cam.GetParallelProjection():
            cam.SetParallelScale(cam.GetParallelScale() * float(factor))
        else:
            cam.Dolly(1.0 / float(factor))
        self._plotter.reset_camera_clipping_range()
        self._plotter.render()

    # ------------------------------------------------------------------
    # Point Picking & Two-Point Distance Measurement
    # ------------------------------------------------------------------
    def pick_world_point(self, display_x: int, display_y: int) -> np.ndarray | None:
        """Pick the nearest cloud point under display coords ``(x, y)``.

        Returns exact ``float64`` world coordinates ``(local + origin)``, or
        ``None`` if no point was hit.
        """
        if self._cloud is None or self._full_actor is None:
            return None
        # Ensure full actor is visible for picking accuracy.
        if self._showing_preview:
            self.set_preview_mode(False, render=True)

        renderer = self._plotter.renderer
        self._picker.InitializePickList()
        self._picker.SetPickFromList(True)
        self._picker.AddPickList(self._full_actor)

        hit = self._picker.Pick(float(display_x), float(display_y), 0.0, renderer)
        if not hit:
            return None
        point_id = int(self._picker.GetPointId())
        if point_id < 0 or point_id >= self._full_mesh.n_points:
            return None
        local_xyz = np.asarray(self._full_mesh.points[point_id], dtype=np.float64)
        return local_xyz + self._cloud.origin

    def show_picked_marker(self, world_xyz: np.ndarray, *, color: str = "#00E5FF") -> None:
        """Clear old annotations and place an always-visible marker + label at ``world_xyz``."""
        self.clear_annotations(render=False)
        self._add_sphere_marker(world_xyz, color=color, label="Picked")
        self._plotter.render()

    def add_measure_point(self, world_xyz: np.ndarray) -> tuple[np.ndarray, np.ndarray, float] | None:
        """Record a measurement point; returns ``(p1, p2, distance)`` on the 2nd click."""
        if len(self._measure_points_world) >= 2:
            self.clear_annotations(render=False)

        self._measure_points_world.append(world_xyz.copy())
        is_first = len(self._measure_points_world) == 1
        marker_color = "#F59E0B" if is_first else "#22C55E"
        pin_label = "A" if is_first else "B"
        self._add_sphere_marker(world_xyz, color=marker_color, label=pin_label)

        if len(self._measure_points_world) == 2 and self._cloud is not None:
            p1, p2 = self._measure_points_world
            local_p1 = (p1 - self._cloud.origin).astype(np.float32)
            local_p2 = (p2 - self._cloud.origin).astype(np.float32)
            distance = float(np.linalg.norm(p2 - p1))
            unit = self._cloud.stats.unit_label

            line = pv.Line(local_p1, local_p2)
            line_actor = self._plotter.add_mesh(
                line,
                color="#FFE600",
                line_width=5,
                render_lines_as_tubes=False,
                lighting=False,
                pickable=False,
                reset_camera=False,
            )
            mapper = line_actor.GetMapper()
            if mapper is not None:
                mapper.SetResolveCoincidentTopologyToPolygonOffset()
                mapper.SetRelativeCoincidentTopologyPolygonOffsetParameters(-10, -10)
            self._marker_actors.append(line_actor)

            # Floating 2D distance label at the midpoint (always visible above terrain)
            midpoint = (local_p1 + local_p2) * 0.5
            lbl_actor = self._plotter.add_point_labels(
                np.array([midpoint], dtype=np.float32),
                [f"{distance:.2f} {unit}"],
                font_size=13,
                bold=True,
                text_color="#111827",
                shape="rounded_rect",
                shape_color="#FFE600",
                shape_opacity=0.95,
                point_size=1,
                show_points=False,
                always_visible=True,
                render_points_as_spheres=False,
                margin=4,
            )
            self._marker_actors.append(lbl_actor)
            self._plotter.render()
            return p1, p2, distance

        self._plotter.render()
        return None

    def _marker_radius_for_camera(self) -> float:
        """Scale marker spheres to current camera distance so pins stay visible at any zoom."""
        cam = self._plotter.camera
        pos = np.array(cam.GetPosition(), dtype=np.float64)
        fp = np.array(cam.GetFocalPoint(), dtype=np.float64)
        dist = float(np.linalg.norm(pos - fp))
        return max(0.25, dist * 0.011)

    def _add_sphere_marker(self, world_xyz: np.ndarray, *, color: str, label: str = "") -> None:
        if self._cloud is None or self._full_mesh is None:
            return
        local_xyz = (world_xyz - self._cloud.origin).astype(np.float32)
        radius = self._marker_radius_for_camera()
        sphere = pv.Sphere(radius=radius, center=local_xyz, theta_resolution=14, phi_resolution=14)
        actor = self._plotter.add_mesh(
            sphere,
            color=color,
            lighting=False,
            pickable=False,
            reset_camera=False,
        )
        mapper = actor.GetMapper()
        if mapper is not None:
            mapper.SetResolveCoincidentTopologyToPolygonOffset()
            mapper.SetRelativeCoincidentTopologyPolygonOffsetParameters(-10, -10)
        self._marker_actors.append(actor)

        if label:
            lbl_actor = self._plotter.add_point_labels(
                np.array([local_xyz], dtype=np.float32),
                [label],
                font_size=12,
                bold=True,
                text_color="#FFFFFF",
                shape="rounded_rect",
                shape_color=color,
                shape_opacity=0.92,
                point_size=1,
                show_points=False,
                always_visible=True,
                margin=3,
            )
            self._marker_actors.append(lbl_actor)

    def clear_annotations(self, *, render: bool = True) -> None:
        """Remove all pick/measure marker spheres and connecting lines."""
        for actor in self._marker_actors:
            self._remove_actor_safe(actor)
        self._marker_actors.clear()
        self._measure_points_world.clear()
        if render and self._full_actor is not None:
            self._plotter.render()

    # ------------------------------------------------------------------
    # Cleanup
    # ------------------------------------------------------------------
    def cleanup(self) -> None:
        """Detach VTK observers and release all scene resources."""
        if self._render_window is not None:
            if self._render_start_observer_id is not None:
                self._render_window.RemoveObserver(self._render_start_observer_id)
                self._render_start_observer_id = None
            if self._render_end_observer_id is not None:
                self._render_window.RemoveObserver(self._render_end_observer_id)
                self._render_end_observer_id = None
        self.clear_scene()

    # ------------------------------------------------------------------
    # Internal Observers & Callbacks
    # ------------------------------------------------------------------
    def _on_vtk_render_start(self, _obj, _event) -> None:
        self._frame_t0 = time.perf_counter()

    def _on_vtk_render_end(self, _obj, _event) -> None:
        if self._frame_t0 is None:
            return
        dt = time.perf_counter() - self._frame_t0
        self._frame_t0 = None
        if dt <= 0.0:
            return
        self._frame_times.append(dt)
        avg_dt = sum(self._frame_times) / len(self._frame_times)
        fps = (1.0 / avg_dt) if avg_dt > 0.0 else 0.0
        self._last_fps = fps
        if self._on_fps_update is not None:
            self._on_fps_update(fps)

    def _notify_display(self) -> None:
        if self._on_display_change is not None:
            self._on_display_change(self.displayed_points, self.total_points, self._showing_preview)
