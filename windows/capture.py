"""Qt-thread-owned capture queue. Workers only see an immutable request."""
from dataclasses import dataclass
from hashlib import sha256
import time

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage
from core import PreparedImage


@dataclass(frozen=True)
class CaptureRequest:
    image: QImage
    manual: bool
    sequence: int
    timestamp: float


class CaptureCoordinator:
    # Some tools publish the same pixels in multiple clipboard formats.
    BURST_SECONDS = 0.65

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.running = None
        self.cancelled = False
        self.pending = None
        self.last_sequence = None
        self.last_pixels = None
        self.last_timestamp = 0.0

    def cancel(self, *, automatic_only=False):
        if self.running and (not automatic_only or not self.running.manual):
            self.cancelled = True
        if self.pending and (not automatic_only or not self.pending.manual):
            self.pending = None
        self.last_sequence = self.last_pixels = None

    def enqueue(self, image, manual, sequence):
        if not manual and sequence:
            if sequence == self.last_sequence:
                return "duplicate"
            if self.running and not self.cancelled and sequence == self.running.sequence:
                return "duplicate"
            if self.pending and sequence == self.pending.sequence:
                return "duplicate"
        # A waiting manual request must never silently change target.
        if self.pending and self.pending.manual:
            return "full"
        request = CaptureRequest(image.copy(), manual, sequence, self.clock())
        if self.running:
            self.pending = request
            return "queued"
        self.running = request
        return "start"

    def complete(self, request, digest):
        if request is not self.running:
            return False
        valid = not self.cancelled and digest is not None
        if valid and not request.manual:
            if (digest == self.last_pixels and
                    request.timestamp - self.last_timestamp <= self.BURST_SECONDS):
                valid = False
        if valid:
            self.last_pixels = digest
            self.last_timestamp = request.timestamp
        if digest is not None and not self.cancelled:
            self.last_sequence = request.sequence
        self.running, self.pending = self.pending, None
        self.cancelled = False
        return valid


def prepare_previews(image):
    """One shared display image for dashboard and history, plus the list icon."""
    def fit(source, width, height):
        if source.width() <= width and source.height() <= height:
            return QImage(source)
        return source.scaled(width, height, Qt.AspectRatioMode.KeepAspectRatio,
                             Qt.TransformationMode.SmoothTransformation)

    preview = fit(image, 1280, 720).convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
    preview.setDevicePixelRatio(1.0)
    thumb = fit(preview, 440, 260)
    if preview.isNull() or thumb.isNull():
        raise ValueError("Preview generation failed")
    return preview, thumb


def prepare_capture(request, encode):
    # Normalize on the worker so a format-only change cannot duplicate a shot.
    pixels = request.image.convertToFormat(QImage.Format.Format_RGBA8888)
    digest = (pixels.width(), pixels.height(), sha256(pixels.constBits()).digest())
    del pixels  # Release the normalized buffer before allocating the PNG.
    prepared = PreparedImage.from_png(*encode(request.image))
    return (prepared, prepare_previews(request.image)), digest
