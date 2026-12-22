"""Background Qt worker threads for non-blocking point cloud loading.

All heavy file I/O, bounds scanning, NaN filtering, and float64->float32 origin
shifting run off the GUI thread. Updates reach the UI strictly via Qt signals
delivered onto the main thread.
"""

from __future__ import annotations

import logging
import threading
from pathlib import Path

from PySide6.QtCore import QObject, Signal, Slot

from app.core.exceptions import (
    CorruptFileError,
    EmptyPointCloudError,
    InsufficientMemoryError,
    LoadCancelledError,
    PointCloudError,
    UnsupportedFormatError,
)
from app.loaders.factory import load_point_cloud

logger = logging.getLogger(__name__)


class PointCloudLoadWorker(QObject):
    """Worker object intended to be moved onto a dedicated ``QThread``."""

    progress = Signal(int, str)  # percent (0..100), stage message
    finished = Signal(object)  # PointCloudData
    failed = Signal(str, str)  # dialog title, user-friendly error message
    cancelled = Signal()

    def __init__(self, file_path: Path) -> None:
        super().__init__()
        self._file_path = Path(file_path)
        self._cancel_event = threading.Event()
        self._last_percent = -1
        self._last_message = ""

    def request_cancel(self) -> None:
        """Signal cooperative cancellation checked between loader chunks."""
        self._cancel_event.set()

    @property
    def is_cancelled(self) -> bool:
        return self._cancel_event.is_set()

    @Slot()
    def run(self) -> None:
        """Execute point cloud loading and emit exactly one terminal signal."""
        try:
            cloud = load_point_cloud(
                self._file_path,
                progress_callback=self._emit_progress,
                cancel_check=self._cancel_event.is_set,
            )
            if self._cancel_event.is_set():
                cloud.release()
                self.cancelled.emit()
                return
            self.finished.emit(cloud)
        except LoadCancelledError:
            logger.info("Load cancelled for '%s'.", self._file_path.name)
            self.cancelled.emit()
        except UnsupportedFormatError as exc:
            logger.warning("Unsupported format: %s", exc)
            self.failed.emit("Unsupported File Format", str(exc))
        except EmptyPointCloudError as exc:
            logger.warning("Empty point cloud: %s", exc)
            self.failed.emit("Empty Point Cloud", str(exc))
        except InsufficientMemoryError as exc:
            logger.error("Out of memory loading '%s': %s", self._file_path.name, exc)
            self.failed.emit(
                "Insufficient Memory",
                f"{exc}\n\nTry closing other applications to free RAM and load the file again.",
            )
        except FileNotFoundError as exc:
            logger.warning("File not found: %s", exc)
            self.failed.emit("File Not Found", str(exc))
        except (CorruptFileError, PointCloudError) as exc:
            logger.error("Failed loading '%s': %s", self._file_path.name, exc)
            self.failed.emit("Unable to Open File", str(exc))
        except Exception as exc:  # pragma: no cover - safety net for unexpected I/O errors
            logger.exception("Unexpected error loading '%s'.", self._file_path.name)
            self.failed.emit(
                "Unexpected Loading Error",
                f"An unexpected error occurred while reading '{self._file_path.name}':\n{exc}",
            )

    def _emit_progress(self, percent: int, message: str) -> None:
        # Throttle redundant updates to keep the Qt event loop light during fast loads.
        if percent != self._last_percent or message != self._last_message:
            self._last_percent = percent
            self._last_message = message
            self.progress.emit(percent, message)
