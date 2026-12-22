"""Chunked streaming PLY loader supporting binary (LE/BE) and ASCII files.

For standard binary PLY files (including large survey datasets such as 8.6M+
points), this loader executes a two-pass chunked read using ``numpy.fromfile``:

1. **Pass 1:** Scan all vertex coordinates in ``float64``, exclude NaN/Inf
   points, accumulate exact full-resolution min/max bounds, and compute the
   ``float64`` origin (bounding-box center). Also detects 16-bit RGB channels.
2. **Pass 2:** Allocate the exact final ``float32`` positions and ``uint8``
   color arrays once, then fill them chunk-by-chunk while subtracting the
   ``float64`` origin *before* downcasting to ``float32``.

Using ``file.seek`` + ``fromfile`` avoids holding the entire file in RAM and
avoids persistent Windows file locks caused by open ``np.memmap`` objects.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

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

_MAX_HEADER_BYTES = 1024 * 1024  # 1 MB guard against corrupt non-PLY files

_PLY_TYPE_TO_NUMPY: dict[str, str] = {
    "char": "i1",
    "int8": "i1",
    "uchar": "u1",
    "uint8": "u1",
    "short": "i2",
    "int16": "i2",
    "ushort": "u2",
    "uint16": "u2",
    "int": "i4",
    "int32": "i4",
    "uint": "u4",
    "uint32": "u4",
    "float": "f4",
    "float32": "f4",
    "double": "f8",
    "float64": "f8",
}

_COLOR_NAME_CANDIDATES: tuple[tuple[str, str, str], ...] = (
    ("red", "green", "blue"),
    ("r", "g", "b"),
    ("diffuse_red", "diffuse_green", "diffuse_blue"),
)


@dataclass(frozen=True, slots=True)
class _PlyHeader:
    data_format: str  # "binary_little_endian", "binary_big_endian", or "ascii"
    header_end: int
    vertex_count: int
    vertex_properties: tuple[tuple[str, str], ...]  # (name, ply_type)
    has_vertex_list_prop: bool

    @property
    def endian_prefix(self) -> str:
        return "<" if self.data_format == "binary_little_endian" else ">"

    @property
    def rgb_names(self) -> tuple[str, str, str] | None:
        prop_names = {name for name, _ in self.vertex_properties}
        for candidate in _COLOR_NAME_CANDIDATES:
            if all(channel in prop_names for channel in candidate):
                return candidate
        return None


def _parse_ply_header(file_path: Path) -> _PlyHeader:
    """Read and validate the ASCII header of a PLY file."""
    with file_path.open("rb") as fh:
        raw_lines: list[bytes] = []
        bytes_read = 0
        found_end = False
        while bytes_read < _MAX_HEADER_BYTES:
            line = fh.readline()
            if not line:
                break
            bytes_read += len(line)
            raw_lines.append(line)
            if line.strip() == b"end_header":
                found_end = True
                break
        header_end = fh.tell()

    if not found_end:
        raise CorruptFileError(f"Invalid PLY header (missing 'end_header'): {file_path.name}")

    try:
        lines = [ln.decode("ascii").strip() for ln in raw_lines]
    except UnicodeDecodeError as exc:
        raise CorruptFileError(f"Invalid non-ASCII bytes in PLY header: {file_path.name}") from exc

    if not lines or lines[0].lower() != "ply":
        raise CorruptFileError(f"File does not start with 'ply' magic header: {file_path.name}")

    data_format: str | None = None
    in_vertex = False
    vertex_count: int | None = None
    vertex_props: list[tuple[str, str]] = []
    has_vertex_list = False

    for line in lines[1:]:
        if not line or line.startswith("comment ") or line.startswith("obj_info "):
            continue
        parts = line.split()
        keyword = parts[0]

        if keyword == "format":
            if len(parts) < 3:
                raise CorruptFileError(f"Malformed PLY format line: '{line}'")
            data_format = parts[1]
            if data_format not in ("binary_little_endian", "binary_big_endian", "ascii"):
                raise CorruptFileError(f"Unsupported PLY format '{data_format}' in {file_path.name}")
        elif keyword == "element":
            if len(parts) < 3:
                raise CorruptFileError(f"Malformed PLY element line: '{line}'")
            elem_name = parts[1]
            try:
                elem_count = int(parts[2])
            except ValueError as exc:
                raise CorruptFileError(f"Invalid element count in PLY header: '{line}'") from exc
            if elem_name == "vertex":
                in_vertex = True
                vertex_count = elem_count
            else:
                in_vertex = False
        elif keyword == "property" and in_vertex:
            if len(parts) >= 2 and parts[1] == "list":
                has_vertex_list = True
                continue
            if len(parts) < 3:
                raise CorruptFileError(f"Malformed PLY property line: '{line}'")
            prop_type, prop_name = parts[1], parts[2]
            if prop_type not in _PLY_TYPE_TO_NUMPY:
                raise CorruptFileError(f"Unsupported PLY property type '{prop_type}' in {file_path.name}")
            vertex_props.append((prop_name, prop_type))
        elif keyword == "end_header":
            break

    if data_format is None:
        raise CorruptFileError(f"PLY header missing 'format' declaration: {file_path.name}")
    if vertex_count is None:
        raise CorruptFileError(f"PLY header missing 'vertex' element: {file_path.name}")
    if vertex_count <= 0:
        raise EmptyPointCloudError(f"PLY file contains 0 vertices: {file_path.name}")

    prop_names = {name for name, _ in vertex_props}
    if not {"x", "y", "z"}.issubset(prop_names):
        raise CorruptFileError(f"PLY vertex element missing required x/y/z properties: {file_path.name}")

    return _PlyHeader(
        data_format=data_format,
        header_end=header_end,
        vertex_count=vertex_count,
        vertex_properties=tuple(vertex_props),
        has_vertex_list_prop=has_vertex_list,
    )


def _convert_rgb_chunk_to_uint8(
    r: np.ndarray,
    g: np.ndarray,
    b: np.ndarray,
    *,
    is_float: bool,
    is_16bit: bool,
) -> np.ndarray:
    """Convert a chunk of PLY RGB channels to contiguous ``uint8`` ``(M, 3)``."""
    out = np.empty((r.shape[0], 3), dtype=np.uint8)
    if is_float:
        r_tmp = np.clip(np.rint(r.astype(np.float32, copy=False)), 0, 255)
        g_tmp = np.clip(np.rint(g.astype(np.float32, copy=False)), 0, 255)
        b_tmp = np.clip(np.rint(b.astype(np.float32, copy=False)), 0, 255)
        out[:, 0] = r_tmp.astype(np.uint8)
        out[:, 1] = g_tmp.astype(np.uint8)
        out[:, 2] = b_tmp.astype(np.uint8)
    elif is_16bit:
        out[:, 0] = np.right_shift(np.clip(r.astype(np.int64, copy=False), 0, 65535).astype(np.uint16), 8)
        out[:, 1] = np.right_shift(np.clip(g.astype(np.int64, copy=False), 0, 65535).astype(np.uint16), 8)
        out[:, 2] = np.right_shift(np.clip(b.astype(np.int64, copy=False), 0, 65535).astype(np.uint16), 8)
    else:
        out[:, 0] = np.clip(r, 0, 255).astype(np.uint8, copy=False) if r.dtype != np.uint8 else r
        out[:, 1] = np.clip(g, 0, 255).astype(np.uint8, copy=False) if g.dtype != np.uint8 else g
        out[:, 2] = np.clip(b, 0, 255).astype(np.uint8, copy=False) if b.dtype != np.uint8 else b
    return out


class PlyLoader(BasePointCloudLoader):
    """Loader for ``.ply`` point cloud files."""

    supported_extensions: tuple[str, ...] = (".ply",)

    def load(
        self,
        file_path: Path,
        progress_callback: ProgressCallback | None = None,
        cancel_check: CancelCheck | None = None,
        chunk_size: int = DEFAULT_CHUNK_SIZE,
    ) -> PointCloudData:
        file_size = validate_file(file_path)
        emit_progress(progress_callback, 1, "Parsing PLY header...")
        header = _parse_ply_header(file_path)

        try:
            if header.data_format in ("binary_little_endian", "binary_big_endian") and not header.has_vertex_list_prop:
                return self._load_binary_streamed(
                    file_path, file_size, header, progress_callback, cancel_check, chunk_size
                )
            return self._load_with_plyfile(file_path, file_size, header, progress_callback, cancel_check)
        except MemoryError as exc:
            raise InsufficientMemoryError(
                f"Not enough memory to load '{file_path.name}' ({header.vertex_count:,} vertices)."
            ) from exc

    def _load_binary_streamed(
        self,
        file_path: Path,
        file_size: int,
        header: _PlyHeader,
        progress_callback: ProgressCallback | None,
        cancel_check: CancelCheck | None,
        chunk_size: int,
    ) -> PointCloudData:
        endian = header.endian_prefix
        dtype_fields = [(name, f"{endian}{_PLY_TYPE_TO_NUMPY[ply_type]}") for name, ply_type in header.vertex_properties]
        vertex_dtype = np.dtype(dtype_fields)

        expected_data_bytes = header.vertex_count * vertex_dtype.itemsize
        available_data_bytes = file_size - header.header_end
        if available_data_bytes < expected_data_bytes:
            raise CorruptFileError(
                f"PLY file '{file_path.name}' appears truncated: expected at least "
                f"{expected_data_bytes:,} vertex bytes, found {available_data_bytes:,}."
            )

        rgb_names = header.rgb_names
        has_rgb = rgb_names is not None
        rgb_is_float = False
        rgb_is_16bit = False
        if has_rgb and rgb_names is not None:
            prop_type_map = dict(header.vertex_properties)
            rgb_types = [prop_type_map[c] for c in rgb_names]
            rgb_is_float = any(t in ("float", "float32", "double", "float64") for t in rgb_types)
            rgb_is_16bit = any(t in ("ushort", "uint16", "short", "int16", "int", "int32", "uint", "uint32") for t in rgb_types)

        total_vertices = header.vertex_count
        min_vals = np.array([np.inf, np.inf, np.inf], dtype=np.float64)
        max_vals = np.array([-np.inf, -np.inf, -np.inf], dtype=np.float64)
        valid_count = 0
        skipped_count = 0
        observed_max_rgb = 0.0
        rgb_all_normalized_float = rgb_is_float

        logger.info(
            "Streaming binary PLY '%s': %s vertices, format=%s, rgb=%s",
            file_path.name,
            f"{total_vertices:,}",
            header.data_format,
            has_rgb,
        )

        # ---- Pass 1: exact float64 bounds, finite count, RGB range check ----
        with file_path.open("rb") as fh:
            fh.seek(header.header_end)
            processed = 0
            while processed < total_vertices:
                check_cancelled(cancel_check)
                count = min(chunk_size, total_vertices - processed)
                chunk = np.fromfile(fh, dtype=vertex_dtype, count=count)
                if chunk.shape[0] != count:
                    raise CorruptFileError(f"Unexpected end of file while reading '{file_path.name}'.")

                x = np.asarray(chunk["x"], dtype=np.float64)
                y = np.asarray(chunk["y"], dtype=np.float64)
                z = np.asarray(chunk["z"], dtype=np.float64)
                finite_mask = np.isfinite(x) & np.isfinite(y) & np.isfinite(z)

                n_valid = int(np.count_nonzero(finite_mask))
                valid_count += n_valid
                skipped_count += count - n_valid

                if n_valid > 0:
                    if n_valid < count:
                        x = x[finite_mask]
                        y = y[finite_mask]
                        z = z[finite_mask]
                    min_vals[0] = min(min_vals[0], float(x.min()))
                    min_vals[1] = min(min_vals[1], float(y.min()))
                    min_vals[2] = min(min_vals[2], float(z.min()))
                    max_vals[0] = max(max_vals[0], float(x.max()))
                    max_vals[1] = max(max_vals[1], float(y.max()))
                    max_vals[2] = max(max_vals[2], float(z.max()))

                    if has_rgb and rgb_names is not None and (rgb_is_float or rgb_is_16bit):
                        for ch in rgb_names:
                            ch_arr = chunk[ch] if n_valid == count else chunk[ch][finite_mask]
                            ch_max = float(np.nanmax(ch_arr))
                            if ch_max > observed_max_rgb:
                                observed_max_rgb = ch_max
                        if observed_max_rgb > 1.0:
                            rgb_all_normalized_float = False

                processed += count
                emit_progress(progress_callback, 2 + int(43 * processed / total_vertices), "Scanning bounds (pass 1/2)...")

        if valid_count == 0:
            raise EmptyPointCloudError(f"PLY file '{file_path.name}' contains zero valid (finite) points.")

        origin = compute_origin_center(min_vals, max_vals)
        scale_16bit = has_rgb and (not rgb_is_float) and (observed_max_rgb > 255.0)
        scale_norm_float = has_rgb and rgb_is_float and rgb_all_normalized_float

        # ---- Pass 2: single exact allocation + float64->float32 origin shift ----
        positions = np.empty((valid_count, 3), dtype=np.float32)
        colors: np.ndarray | None = np.empty((valid_count, 3), dtype=np.uint8) if has_rgb else None

        write_idx = 0
        with file_path.open("rb") as fh:
            fh.seek(header.header_end)
            processed = 0
            while processed < total_vertices:
                check_cancelled(cancel_check)
                count = min(chunk_size, total_vertices - processed)
                chunk = np.fromfile(fh, dtype=vertex_dtype, count=count)
                if chunk.shape[0] != count:
                    raise CorruptFileError(f"Unexpected end of file while reading '{file_path.name}'.")

                x = np.asarray(chunk["x"], dtype=np.float64)
                y = np.asarray(chunk["y"], dtype=np.float64)
                z = np.asarray(chunk["z"], dtype=np.float64)
                finite_mask = np.isfinite(x) & np.isfinite(y) & np.isfinite(z)
                n_valid = int(np.count_nonzero(finite_mask))

                if n_valid > 0:
                    if n_valid < count:
                        x = x[finite_mask]
                        y = y[finite_mask]
                        z = z[finite_mask]

                    end_idx = write_idx + n_valid
                    # Subtract origin in float64 BEFORE downcasting to float32
                    positions[write_idx:end_idx, 0] = (x - origin[0]).astype(np.float32)
                    positions[write_idx:end_idx, 1] = (y - origin[1]).astype(np.float32)
                    positions[write_idx:end_idx, 2] = (z - origin[2]).astype(np.float32)

                    if colors is not None and rgb_names is not None:
                        for c_idx, ch in enumerate(rgb_names):
                            ch_arr = chunk[ch] if n_valid == count else chunk[ch][finite_mask]
                            if scale_norm_float:
                                colors[write_idx:end_idx, c_idx] = np.clip(
                                    np.rint(ch_arr.astype(np.float32, copy=False) * 255.0), 0, 255
                                ).astype(np.uint8)
                            elif rgb_is_float:
                                colors[write_idx:end_idx, c_idx] = np.clip(
                                    np.rint(ch_arr.astype(np.float32, copy=False)), 0, 255
                                ).astype(np.uint8)
                            elif scale_16bit:
                                colors[write_idx:end_idx, c_idx] = np.right_shift(
                                    np.clip(ch_arr.astype(np.int64, copy=False), 0, 65535).astype(np.uint16), 8
                                ).astype(np.uint8)
                            elif ch_arr.dtype == np.uint8:
                                colors[write_idx:end_idx, c_idx] = ch_arr
                            else:
                                colors[write_idx:end_idx, c_idx] = np.clip(ch_arr, 0, 255).astype(np.uint8)

                    write_idx = end_idx

                processed += count
                emit_progress(progress_callback, 45 + int(53 * processed / total_vertices), "Loading points (pass 2/2)...")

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
            unit_label="m (assumed)",
            unit_assumed=True,
        )
        emit_progress(progress_callback, 100, "PLY loaded.")
        return PointCloudData(positions=positions, colors=colors, origin=origin, stats=stats)

    def _load_with_plyfile(
        self,
        file_path: Path,
        file_size: int,
        header: _PlyHeader,
        progress_callback: ProgressCallback | None,
        cancel_check: CancelCheck | None,
    ) -> PointCloudData:
        """Fallback reader for ASCII PLY files or binary PLY files with list properties."""
        from plyfile import PlyData, PlyElementParseError

        emit_progress(progress_callback, 10, "Reading ASCII/complex PLY...")
        check_cancelled(cancel_check)
        try:
            ply = PlyData.read(str(file_path))
        except (PlyElementParseError, ValueError, OSError) as exc:
            raise CorruptFileError(f"Failed to parse PLY file '{file_path.name}': {exc}") from exc

        check_cancelled(cancel_check)
        if "vertex" not in ply:
            raise CorruptFileError(f"PLY file missing 'vertex' element: {file_path.name}")

        vertex_data = ply["vertex"].data
        x = np.asarray(vertex_data["x"], dtype=np.float64)
        y = np.asarray(vertex_data["y"], dtype=np.float64)
        z = np.asarray(vertex_data["z"], dtype=np.float64)

        finite_mask = np.isfinite(x) & np.isfinite(y) & np.isfinite(z)
        valid_count = int(np.count_nonzero(finite_mask))
        skipped_count = int(x.shape[0] - valid_count)
        if valid_count == 0:
            raise EmptyPointCloudError(f"PLY file '{file_path.name}' contains zero valid (finite) points.")

        if skipped_count > 0:
            x, y, z = x[finite_mask], y[finite_mask], z[finite_mask]

        min_vals = np.array([float(x.min()), float(y.min()), float(z.min())], dtype=np.float64)
        max_vals = np.array([float(x.max()), float(y.max()), float(z.max())], dtype=np.float64)
        origin = compute_origin_center(min_vals, max_vals)

        positions = np.empty((valid_count, 3), dtype=np.float32)
        positions[:, 0] = (x - origin[0]).astype(np.float32)
        positions[:, 1] = (y - origin[1]).astype(np.float32)
        positions[:, 2] = (z - origin[2]).astype(np.float32)

        colors: np.ndarray | None = None
        rgb_names = header.rgb_names
        if rgb_names is not None:
            r = vertex_data[rgb_names[0]][finite_mask] if skipped_count > 0 else vertex_data[rgb_names[0]]
            g = vertex_data[rgb_names[1]][finite_mask] if skipped_count > 0 else vertex_data[rgb_names[1]]
            b = vertex_data[rgb_names[2]][finite_mask] if skipped_count > 0 else vertex_data[rgb_names[2]]
            is_float = np.issubdtype(r.dtype, np.floating)
            max_val = float(max(r.max(), g.max(), b.max()))
            if is_float and max_val <= 1.0:
                colors = np.column_stack(
                    (
                        np.clip(np.rint(r * 255.0), 0, 255).astype(np.uint8),
                        np.clip(np.rint(g * 255.0), 0, 255).astype(np.uint8),
                        np.clip(np.rint(b * 255.0), 0, 255).astype(np.uint8),
                    )
                )
            elif is_float:
                colors = _convert_rgb_chunk_to_uint8(r, g, b, is_float=True, is_16bit=False)
            else:
                colors = _convert_rgb_chunk_to_uint8(r, g, b, is_float=False, is_16bit=max_val > 255.0)

        if skipped_count > 0:
            logger.warning("Excluded %s NaN/Inf points from '%s'.", f"{skipped_count:,}", file_path.name)

        stats = build_point_cloud_stats(
            file_path=file_path,
            file_size_bytes=file_size,
            min_vals=min_vals,
            max_vals=max_vals,
            valid_count=valid_count,
            skipped_invalid_points=skipped_count,
            has_rgb=colors is not None,
            unit_label="m (assumed)",
            unit_assumed=True,
        )
        emit_progress(progress_callback, 100, "PLY loaded.")
        return PointCloudData(positions=positions, colors=colors, origin=origin, stats=stats)
