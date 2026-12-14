"""Synthetic Qt microbenchmark. No user data or time thresholds."""
from base64 import b64decode, b64encode
from concurrent.futures import ThreadPoolExecutor
from statistics import median
from time import perf_counter

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import QApplication
from app import encode_image
from capture import prepare_previews


def baseline(png, encoded):
    # Reproduce the dashboard, history and thumbnail path in 0.3.5.2.
    result = []
    for w, h in [(440, 260), (1280, 720), (1920, 1080)]:
        pix = QPixmap()
        if not pix.loadFromData(png if w == 440 else b64decode(encoded)):
            raise ValueError("PNG")
        result.append(pix.scaled(w, h, Qt.AspectRatioMode.KeepAspectRatio,
                                 Qt.TransformationMode.SmoothTransformation))
    return result


def measure(worker, width, height):
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(Qt.GlobalColor.darkCyan)
    png = encode_image(image)[0]
    encoded = b64encode(png)
    times = []
    for _ in range(6):
        start = perf_counter()
        original = baseline(png, encoded)
        middle = perf_counter()
        images = worker.submit(prepare_previews, image).result()
        ready = perf_counter()
        display, thumb = (QPixmap.fromImage(part) for part in images)
        end = perf_counter()
        assert not display.isNull() and thumb.size() == original[0].size()
        times.append((middle-start, ready-middle, end-ready))
        del original, images, display, thumb
    old, work, new = [1000 * median(col) for col in zip(*times[1:])]
    print(f'PREVIEW {width}x{height} samples=5 old_gui_ms={old:.3f} '
          f'worker_roundtrip_ms={work:.3f} new_gui_ms={new:.3f}')


if __name__ == '__main__':
    app = QApplication([])
    with ThreadPoolExecutor(max_workers=1) as pool:
        for dims in [(1920, 1080), (3840, 2160), (4000, 4000)]:
            measure(pool, *dims)
