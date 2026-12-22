"""Spatially even Level-of-Detail (LOD) sampling for large point clouds.

For interactive camera movement on modest hardware (8 GB RAM, Intel Iris Xe),
rendering a smaller preview subset (default 1.5M points) keeps orbit/pan/zoom
responsive while full resolution is restored automatically when idle.

Why not simple stride (``points[::k]``)?
    Mobile LiDAR and road survey files are often ordered along scan lines or
    GPS time; fixed-stride slicing introduces visible striping/aliasing.

Default strategy (``method="voxel"``):
    Projects points onto an integer 3D grid whose cell size is tuned quickly on
    a small pilot sample so that occupied cells approximate ``budget``, then
    retains one representative point per voxel. This yields visually uniform
    spatial coverage across both dense road surfaces and sparse structures.
"""

from __future__ import annotations

import logging
from typing import Literal

import numpy as np

logger = logging.getLogger(__name__)

DEFAULT_LOD_BUDGET = 1_500_000
MIN_LOD_BUDGET = 10_000
MAX_LOD_BUDGET = 20_000_000

SamplingMethod = Literal["voxel", "random"]


def _pack_voxel_keys(
    positions: np.ndarray,
    bounds_min: np.ndarray,
    cell_size: float,
) -> np.ndarray:
    """Quantize 3D positions into 64-bit packed integer voxel keys."""
    inv_cell = np.float32(1.0 / cell_size)
    ix = np.floor((positions[:, 0] - bounds_min[0]) * inv_cell).astype(np.int64)
    iy = np.floor((positions[:, 1] - bounds_min[1]) * inv_cell).astype(np.int64)
    iz = np.floor((positions[:, 2] - bounds_min[2]) * inv_cell).astype(np.int64)

    # Shift to non-negative and pack 21 bits per axis (up to ~2M cells per axis)
    ix = np.clip(ix, 0, (1 << 21) - 1)
    iy = np.clip(iy, 0, (1 << 21) - 1)
    iz = np.clip(iz, 0, (1 << 21) - 1)
    return (ix << 42) | (iy << 21) | iz


def _estimate_voxel_size(
    positions: np.ndarray,
    bounds_min: np.ndarray,
    bounds_max: np.ndarray,
    budget: int,
    rng: np.random.Generator,
) -> float:
    """Estimate a voxel edge length that yields roughly ``budget`` occupied cells.

    Starts from the 2D horizontal footprint (well suited to road/terrain surveys
    that are much wider than tall) and scales based on a fast pilot count.
    """
    extents = np.maximum(bounds_max - bounds_min, 1e-3).astype(np.float64)
    # Sort extents so we use the two largest dimensions for initial sheet estimate.
    sorted_ext = np.sort(extents)
    footprint_area = float(sorted_ext[1] * sorted_ext[2])
    cell_size = float(np.sqrt(max(footprint_area, 1e-6) / float(budget)))

    n_total = positions.shape[0]
    pilot_n = min(n_total, 200_000)
    pilot_idx = rng.choice(n_total, size=pilot_n, replace=False) if n_total > pilot_n else np.arange(n_total)
    pilot_pts = positions[pilot_idx]

    # Single refinement using occupancy ratio on the pilot sample.
    pilot_keys = _pack_voxel_keys(pilot_pts, bounds_min, cell_size)
    occupied_pilot = int(np.unique(pilot_keys).size)
    if occupied_pilot > 0:
        # Scale gently (0.6 exponent handles mixed 2D/3D density distributions well).
        target_pilot = min(pilot_n * 0.9, budget * (pilot_n / n_total))
        ratio = max(occupied_pilot / max(target_pilot, 1.0), 0.1)
        cell_size *= float(ratio ** 0.55)

    return max(cell_size, float(sorted_ext[2]) / 100_000.0)


def compute_lod_indices(
    positions: np.ndarray,
    budget: int = DEFAULT_LOD_BUDGET,
    *,
    method: SamplingMethod = "voxel",
    seed: int = 42,
) -> np.ndarray:
    """Return sorted ``uint32`` point indices for a spatially even LOD preview.

    If ``positions.shape[0] <= budget``, returns an empty-bypass ``arange`` of
    all indices so callers can treat small clouds uniformly without duplicating data.
    """
    n_total = int(positions.shape[0])
    target = max(1, int(budget))
    if n_total <= target:
        return np.arange(n_total, dtype=np.uint32)

    rng = np.random.default_rng(seed)

    if method == "random":
        chosen = rng.choice(n_total, size=target, replace=False).astype(np.uint32, copy=False)
        chosen.sort()
        return chosen

    # Fast spatially even grid-hash sampling (bucketed by quantized voxel key).
    bounds_min = positions.min(axis=0).astype(np.float32)
    bounds_max = positions.max(axis=0).astype(np.float32)
    cell_size = _estimate_voxel_size(positions, bounds_min, bounds_max, target, rng)

    keys = _pack_voxel_keys(positions, bounds_min, cell_size)
    _unique_keys, first_indices = np.unique(keys, return_index=True)
    del keys, _unique_keys

    chosen = first_indices.astype(np.uint32, copy=False)
    n_chosen = chosen.shape[0]

    # If voxel grid returned more points than the budget, trim deterministically.
    if n_chosen > target:
        keep_pos = rng.choice(n_chosen, size=target, replace=False)
        chosen = chosen[keep_pos]
        chosen.sort()
    # If voxel grid was overly coarse (e.g., dense vertical pillar), top up evenly.
    elif n_chosen < int(target * 0.85):
        mask = np.ones(n_total, dtype=bool)
        mask[chosen] = False
        remaining = np.flatnonzero(mask)
        needed = min(target - n_chosen, remaining.shape[0])
        if needed > 0:
            extra = rng.choice(remaining, size=needed, replace=False).astype(np.uint32, copy=False)
            chosen = np.concatenate((chosen, extra))
            chosen.sort()
    else:
        chosen.sort()

    logger.info(
        "LOD sampling (%s): %s -> %s points (cell_size=%.3f)",
        method,
        f"{n_total:,}",
        f"{chosen.shape[0]:,}",
        cell_size,
    )
    return chosen
