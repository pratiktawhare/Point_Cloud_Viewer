"""Domain-specific exception hierarchy for the Point Cloud Viewer."""

from __future__ import annotations


class PointCloudError(Exception):
    """Base exception for recoverable point cloud loading and processing errors."""


class UnsupportedFormatError(PointCloudError):
    """Raised when a file extension is not among the supported formats."""


class CorruptFileError(PointCloudError):
    """Raised when a point cloud file is malformed, truncated, or unreadable."""


class EmptyPointCloudError(PointCloudError):
    """Raised when a file contains zero valid (finite) points."""


class LoadCancelledError(PointCloudError):
    """Raised when a cooperative cancellation check aborts a loading operation."""


class InsufficientMemoryError(PointCloudError):
    """Raised when allocating buffers for a point cloud exceeds available memory."""
