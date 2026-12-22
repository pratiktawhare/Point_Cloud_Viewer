"""Chunked streaming LAS/LAZ loader using ``laspy[lazrs]``.

Features:
- Automatic ``lazrs`` decompression for ``.laz`` files.
- Two-pass chunked streaming to keep RAM low and compute exact ``float64`` bounds.
- Automatic detection and scaling of 16-bit LAS RGB (0..65535 -> 0..255 ``uint8``).
- Automatic header unit detection via GeoTIFF GeoKeys (VLR 34735) and WKT CRS
  (VLR 2112); falls back to ``"m (assumed)"`` when unspecified.
- NaN/Inf point filtering with separate skipped count reporting.
"""

from __future__ import annotations

import logging
import re
import struct
from pathlib import Path

import laspy
import numpy as np

from app.core.exceptions import (
    CorruptFileError,
    EmptyPointCloudError,
    InsufficientMemoryError,
)
from app.core.models import PointCloudData
from app.core.statistics import build_point_cloud_stats, compute_origin_center
from app.loaders.base import (
    DEFAULT_CHUNK_SIZE,
    BasePointCloudLoader,
    CancelCheck,
    ProgressCallback,
    check_cancelled,
    emit_progress,
    validate_file,
)

logger = logging.getLogger(__name__)

# Standard EPSG / GeoTIFF linear unit codes used in GeoKeyDirectoryTag (VLR 34735)
_GEOKEY_LINEAR_UNITS: dict[int, str] = {
    9001: "m",
    9002: "ft",
    9003: "US survey ft",
    9005: "ft (Clarke)",
    9014: "fathom",
    9030: "nmi",
    9036: "km",
}

_PROJ_LINEAR_UNITS_GEOKEY = 3076
_VERTICAL_UNITS_GEOKEY = 4099
_GEOKEY_DIR_RECORD_ID = 34735
_WKT_CRS_RECORD_ID = 2112

_WKT_UNIT_PATTERN = re.compile(r'UNIT\s*\[\s*"([^"]+)"', re.IGNORECASE)


def _normalize_wkt_unit(raw_unit: str) -> str:
    """Map verbose WKT unit names to concise display symbols."""
    lowered = raw_unit.strip().lower()
    if lowered in ("metre", "meter", "metres", "meters", "m"):
        return "m"
    if "us" in lowered and ("foot" in lowered or "feet" in lowered):
        return "US survey ft"
    if lowered in ("foot", "feet", "international foot", "ft"):
        return "ft"
    if lowered in ("kilometre", "kilometer", "km"):
        return "km"
    return raw_unit.strip()


def _get_vlr_bytes(vlr: object) -> bytes | None:
    """Safely extract raw bytes from either typed laspy VLR classes or generic VLRs."""
    if hasattr(vlr, "record_data_bytes"):
        return bytes(vlr.record_data_bytes())
    if hasattr(vlr, "record_data"):
        return bytes(vlr.record_data)
    return None


def _detect_las_units(header: laspy.LasHeader) -> tuple[str, bool]:
    """Inspect LAS/LAZ VLRs for explicit linear unit metadata.

    Returns ``(unit_label, unit_assumed)``.
    """
    # 1. Try GeoTIFF GeoKeyDirectoryTag (Record ID 34735)
    for vlr in header.vlrs:
        if vlr.record_id == _GEOKEY_DIR_RECORD_ID:
            found_proj: str | None = None
            found_vert: str | None = None

            if hasattr(vlr, "geo_keys"):
                for key in vlr.geo_keys:
                    if key.tiff_tag_location == 0 and key.count == 1:
                        if key.id == _PROJ_LINEAR_UNITS_GEOKEY and key.value_offset in _GEOKEY_LINEAR_UNITS:
                            found_proj = _GEOKEY_LINEAR_UNITS[key.value_offset]
                        elif key.id == _VERTICAL_UNITS_GEOKEY and key.value_offset in _GEOKEY_LINEAR_UNITS:
                            found_vert = _GEOKEY_LINEAR_UNITS[key.value_offset]
            else:
                raw = _get_vlr_bytes(vlr)
                if raw and len(raw) >= 8:
                    _key_dir_ver, _key_rev, _minor_rev, num_keys = struct.unpack_from("<HHHH", raw, 0)
                    for i in range(num_keys):
                        offset = 8 + i * 8
                        if offset + 8 > len(raw):
                            break
                        key_id, tiff_tag_loc, count, value_offset = struct.unpack_from("<HHHH", raw, offset)
                        if tiff_tag_loc == 0 and count == 1:
                            if key_id == _PROJ_LINEAR_UNITS_GEOKEY and value_offset in _GEOKEY_LINEAR_UNITS:
                                found_proj = _GEOKEY_LINEAR_UNITS[value_offset]
                            elif key_id == _VERTICAL_UNITS_GEOKEY and value_offset in _GEOKEY_LINEAR_UNITS:
                                found_vert = _GEOKEY_LINEAR_UNITS[value_offset]

            if found_proj:
                return found_proj, False
            if found_vert:
                return found_vert, False

    # 2. Try OGC WKT CRS VLR (Record ID 2112)
    for vlr in header.vlrs:
        if vlr.record_id == _WKT_CRS_RECORD_ID:
            try:
                if hasattr(vlr, "string"):
                    wkt = str(vlr.string)
                else:
                    raw = _get_vlr_bytes(vlr)
                    if not raw:
                        continue
                    wkt = raw.decode("utf-8", errors="ignore")
            except Exception:
                continue
            matches = _WKT_UNIT_PATTERN.findall(wkt)
            if matches:
                # Filter out angular degree units commonly present inside GEOGCS blocks
                for name in matches:
                    if name.strip().lower() not in ("degree", "degrees", "radian", "radians", "grad"):
                        return _normalize_wkt_unit(name), False

    return "m (assumed)", True


class LasLoader(BasePointCloudLoader):
    """Loader for ``.las`` and ``.laz`` point cloud files."""

    supported_extensions: tuple[str, ...] = (".las", ".laz")

    def load(
        self,
        file_path: Path,
        progress_callback: ProgressCallback | None = None,
        cancel_check: CancelCheck | None = None,
        chunk_size: int = DEFAULT_CHUNK_SIZE,
    ) -> PointCloudData:
        file_size = validate_file(file_path)
        emit_progress(progress_callback, 1, f"Opening {file_path.suffix.upper()} header...")

        try:
            with laspy.open(str(file_path)) as reader:
                header = reader.header
                total_points_raw = int(header.point_count)
                if total_points_raw <= 0:
                    raise EmptyPointCloudError(f"File contains 0 points: {file_path.name}")

                dim_names = set(header.point_format.dimension_names)
                rgb_fields_present = {"red", "green", "blue"}.issubset(dim_names)
                unit_label, unit_assumed = _detect_las_units(header)

                logger.info(
                    "Streaming %s '%s': %s points, point_format=%s, rgb_fields=%s, unit=%s",
                    file_path.suffix.upper(),
                    file_path.name,
                    f"{total_points_raw:,}",
                    header.point_format.id,
                    rgb_fields_present,
                    unit_label,
                )

                # ---- Pass 1: exact float64 bounds, finite count, RGB presence & bit depth ----
                min_vals = np.array([np.inf, np.inf, np.inf], dtype=np.float64)
                max_vals = np.array([-np.inf, -np.inf, -np.inf], dtype=np.float64)
                valid_count = 0
                skipped_count = 0
                max_rgb_value = 0
                has_nonzero_rgb = False
                processed = 0

                for chunk in reader.chunk_iterator(chunk_size):
                    check_cancelled(cancel_check)
                    count = len(chunk)
                    x = np.asarray(chunk.x, dtype=np.float64)
                    y = np.asarray(chunk.y, dtype=np.float64)
                    z = np.asarray(chunk.z, dtype=np.float64)
                    finite_mask = np.isfinite(x) & np.isfinite(y) & np.isfinite(z)

                    n_valid = int(np.count_nonzero(finite_mask))
                    valid_count += n_valid
                    skipped_count += count - n_valid

                    if n_valid > 0:
                        if n_valid < count:
                            x, y, z = x[finite_mask], y[finite_mask], z[finite_mask]
                        min_vals[0] = min(min_vals[0], float(x.min()))
                        min_vals[1] = min(min_vals[1], float(y.min()))
                        min_vals[2] = min(min_vals[2], float(z.min()))
                        max_vals[0] = max(max_vals[0], float(x.max()))
                        max_vals[1] = max(max_vals[1], float(y.max()))
                        max_vals[2] = max(max_vals[2], float(z.max()))

                        if rgb_fields_present:
                            r = np.asarray(chunk.red)
                            g = np.asarray(chunk.green)
                            b = np.asarray(chunk.blue)
                            if n_valid < count:
                                r, g, b = r[finite_mask], g[finite_mask], b[finite_mask]
                            c_max = int(max(r.max(), g.max(), b.max()))
                            if c_max > max_rgb_value:
                                max_rgb_value = c_max
                            if c_max > 0:
                                has_nonzero_rgb = True

                    processed += count
                    emit_progress(
                        progress_callback,
                        2 + int(43 * processed / total_points_raw),
                        "Scanning bounds (pass 1/2)...",
                    )

            if valid_count == 0:
                raise EmptyPointCloudError(f"File '{file_path.name}' contains zero valid (finite) points.")

            has_rgb = rgb_fields_present and has_nonzero_rgb
            is_16bit_rgb = has_rgb and (max_rgb_value > 255)
            if rgb_fields_present and not has_nonzero_rgb:
                logger.info("RGB dimensions present in '%s' but all values are 0; treating RGB as unavailable.", file_path.name)
            elif is_16bit_rgb:
                logger.info("Detected 16-bit RGB in '%s' (max=%d); scaling down to uint8.", file_path.name, max_rgb_value)

            origin = compute_origin_center(min_vals, max_vals)

            # ---- Pass 2: exact allocation + origin shift + uint8 RGB packing ----
            positions = np.empty((valid_count, 3), dtype=np.float32)
            colors: np.ndarray | None = np.empty((valid_count, 3), dtype=np.uint8) if has_rgb else None

            write_idx = 0
            processed = 0
            with laspy.open(str(file_path)) as reader:
                for chunk in reader.chunk_iterator(chunk_size):
                    check_cancelled(cancel_check)
                    count = len(chunk)
                    x = np.asarray(chunk.x, dtype=np.float64)
                    y = np.asarray(chunk.y, dtype=np.float64)
                    z = np.asarray(chunk.z, dtype=np.float64)
                    finite_mask = np.isfinite(x) & np.isfinite(y) & np.isfinite(z)
                    n_valid = int(np.count_nonzero(finite_mask))

                    if n_valid > 0:
                        if n_valid < count:
                            x, y, z = x[finite_mask], y[finite_mask], z[finite_mask]

                        end_idx = write_idx + n_valid
                        positions[write_idx:end_idx, 0] = (x - origin[0]).astype(np.float32)
                        positions[write_idx:end_idx, 1] = (y - origin[1]).astype(np.float32)
                        positions[write_idx:end_idx, 2] = (z - origin[2]).astype(np.float32)

                        if colors is not None:
                            r = np.asarray(chunk.red)
                            g = np.asarray(chunk.green)
                            b = np.asarray(chunk.blue)
                            if n_valid < count:
                                r, g, b = r[finite_mask], g[finite_mask], b[finite_mask]
                            if is_16bit_rgb:
                                colors[write_idx:end_idx, 0] = np.right_shift(r.astype(np.uint16, copy=False), 8).astype(np.uint8)
                                colors[write_idx:end_idx, 1] = np.right_shift(g.astype(np.uint16, copy=False), 8).astype(np.uint8)
                                colors[write_idx:end_idx, 2] = np.right_shift(b.astype(np.uint16, copy=False), 8).astype(np.uint8)
                            else:
                                colors[write_idx:end_idx, 0] = r.astype(np.uint8, copy=False)
                                colors[write_idx:end_idx, 1] = g.astype(np.uint8, copy=False)
                                colors[write_idx:end_idx, 2] = b.astype(np.uint8, copy=False)

                        write_idx = end_idx

                    processed += count
                    emit_progress(
                        progress_callback,
                        45 + int(53 * processed / total_points_raw),
                        "Loading points (pass 2/2)...",
                    )

        except MemoryError as exc:
            raise InsufficientMemoryError(
                f"Not enough memory to load '{file_path.name}'."
            ) from exc
        except (EmptyPointCloudError, InsufficientMemoryError):
            raise
        except Exception as exc:
            if exc.__class__.__name__ == "LoadCancelledError":
                raise
            raise CorruptFileError(f"Failed to read LAS/LAZ file '{file_path.name}': {exc}") from exc

        if skipped_count > 0:
            logger.warning("Excluded %s NaN/Inf points from '%s'.", f"{skipped_count:,}", file_path.name)

        stats = build_point_cloud_stats(
            file_path=file_path,
            file_size_bytes=file_size,
            min_vals=min_vals,
            max_vals=max_vals,
            valid_count=valid_count,
            skipped_invalid_points=skipped_count,
            has_rgb=has_rgb,
            unit_label=unit_label,
            unit_assumed=unit_assumed,
        )
        emit_progress(progress_callback, 100, f"{file_path.suffix.lstrip('.').upper()} loaded.")
        return PointCloudData(positions=positions, colors=colors, origin=origin, stats=stats)
