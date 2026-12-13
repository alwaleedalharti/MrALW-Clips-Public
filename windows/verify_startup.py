"""Isolated, accelerated first-click tests. Never package these fixtures."""
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication, QEvent, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

import app
from core import ClipServer, create_identity
import verify_motion


def run_scale():
    import unittest

    application = QApplication([])
    application.setQuitOnLastWindowClosed(False)
    verify_motion.APP = application
    errors = []
    previous = sys.excepthook

    def record(kind, value, tb):
        errors.append(kind.__name__)
        previous(kind, value, tb)

    def loopback(identity, store, host):
        return ClipServer(identity, store, "127.0.0.1", port=0, testing_loopback=True)

    suite = unittest.TestSuite([verify_motion.MotionChecks(
        "test_arabic_label_pixels_stay_fixed_through_hover_press_and_focus")])
    with patch.object(sys, "excepthook", record), \
            patch.object(app, "load_identity", return_value=create_identity()), \
            patch.object(app, "ClipServer", loopback):
        assert unittest.TextTestRunner().run(suite).wasSuccessful()
        for cycle in range(6):
            preferences = {**app.settings.DEFAULTS, "auto_connect": True,
                           "notifications": False, "monitor_clipboard": False, "host": "192.168.1.5",
                           "text_scale": (100, 115, 130)[cycle % 3]}
            window = app.Window(preferences=preferences)
            try:
                window.resize(1280, 800)
                window.show()
                window.activateWindow()
                if cycle % 2 == 0:
                    QTest.mouseClick(window.start_button, Qt.MouseButton.LeftButton)
                for turn in range(4):
                    for index, button, _ in window.nav:
                        QTest.mouseMove(button, button.rect().center())
                        QTest.mousePress(button, Qt.MouseButton.LeftButton)
                        QTest.qWait(5)
                        QTest.mouseRelease(button, Qt.MouseButton.LeftButton)
                        QTest.qWait(5)
                        assert window.stack.currentIndex() == index
                    if turn % 2 == 0:
                        window.hide()
                        window.restore_window()
                    QTest.mouseClick(window.settings_nav[turn], Qt.MouseButton.LeftButton)
                    assert window.settings_stack.currentIndex() == turn
                deadline = time.monotonic() + 3
                while not window.server and time.monotonic() < deadline:
                    QTest.qWait(10)
                assert window.server is not None and window.allow_capture
            finally:
                window.shutdown()
                window.network_executor.shutdown(wait=True)
                window.executor.shutdown(wait=True)
                window.hide()
                window.deleteLater()
                QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            assert not errors, errors
    print(f"PASS scale={os.environ['QT_SCALE_FACTOR']} starts=6 navigation/settings clicks=120")


if __name__ == "__main__":
    if "--child" in sys.argv:
        with TemporaryDirectory() as folder, patch.dict(os.environ, {"LOCALAPPDATA": folder}):
            run_scale()
    else:
        # Qt reads the scale before the first QApplication instance.
        for factor in ("1", "1.25", "1.5", "1.75", "2"):
            subprocess.run([sys.executable, "-X", "faulthandler", str(Path(__file__).resolve()), "--child"],
                           env={**os.environ, "QT_SCALE_FACTOR": factor}, check=True, timeout=120)
