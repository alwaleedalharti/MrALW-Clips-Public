import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "windows"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QRect, QSize
from PySide6.QtWidgets import QApplication
from app import Window
from placement import initial_size, position_window
from startup_log import StartupLog
import settings


class StartupLogTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def claim(self):
        log = StartupLog(self.folder, settings.VERSION)
        log("launch")
        return log.claim()

    def test_two_unfinished_owners_trigger_recovery_not_duplicate_requests(self):
        self.assertFalse(self.claim())
        trace = StartupLog(self.folder, settings.VERSION)
        trace("activated-existing")
        trace("login-duplicate")
        self.assertFalse(self.claim())
        self.assertTrue(self.claim())
        trace("closed")
        self.assertFalse(self.claim())

    def test_stable_owner_resets_early_failure_count(self):
        self.assertFalse(self.claim())
        self.assertFalse(self.claim())
        StartupLog(self.folder, settings.VERSION)("stable")
        self.assertFalse(self.claim())
        self.assertFalse(self.claim())

    def test_old_version_stale_and_corrupt_records_do_not_trigger_recovery(self):
        with patch("startup_log.time.time", return_value=1):
            self.claim()
            self.claim()
        log = StartupLog(self.folder, settings.VERSION)
        self.assertFalse(log.claim())
        self.assertEqual(log.early_exits, 0)
        log.path.write_bytes(b"not a valid record\n\xff\xfe")
        self.assertFalse(self.claim())
        self.assertFalse(StartupLog(self.folder, "other").claim())

    def test_unavailable_log_does_not_block_launch(self):
        unavailable = self.folder / "file"
        unavailable.write_bytes(b"")
        log = StartupLog(unavailable, settings.VERSION)
        self.assertFalse(log.claim())
        log("closed")


class DesktopStartupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)

    def window(self, **kwargs):
        w = Window(preview=True, **kwargs)
        self.addCleanup(w.deleteLater)
        self.addCleanup(w.shutdown)
        return w

    def test_work_area_with_taskbar_and_frame(self):
        frame = QSize(16, 39)
        self.assertEqual(initial_size(QRect(0, 0, 1920, 1040), frame), QSize(1280, 860))
        for area in (QRect(-1366, 12, 1366, 728), QRect(0, 0, 1024, 688),
                     QRect(120, -800, 800, 600)):
            size = initial_size(area, frame)
            self.assertLessEqual(size.width() + frame.width(), area.width())
            self.assertLessEqual(size.height() + frame.height(), area.height())

    def test_position_once_and_keep_user_position_on_restore(self):
        w = self.window()
        position_window(w)
        w.show()
        self.app.processEvents()
        delta = w.frameGeometry().center() - w.screen().availableGeometry().center()
        self.assertLessEqual(delta.manhattanLength(), 4)
        w.move(10, 12)
        pos = w.pos()
        w.hide()
        w.restore_window()
        self.app.processEvents()
        self.assertEqual(w.pos(), pos)

    def test_recovery_suspends_auto_connect_without_writing_preferences(self):
        with patch("app.load_identity", return_value=None), patch("settings.save") as save:
            w = Window(recovery=True, preferences=settings.DEFAULTS)
            try:
                self.assertTrue(w.preferences["auto_connect"])
                self.assertFalse(w.auto_start_timer.isActive())
                self.assertFalse(w.motion_allowed())
                self.assertIn("بدء الاتصال", w.status.text())
                save.assert_not_called()
            finally:
                w.shutdown()
                w.deleteLater()

    def test_idle_ticks_do_not_rebuild_controls(self):
        w = self.window()
        with patch.object(w, "refresh_presentation", wraps=w.refresh_presentation) as redraw:
            for _ in range(10):
                w.refresh_tick()
            redraw.assert_not_called()
            w.last_connections = 1
            w.refresh_tick()
            redraw.assert_called_once()
            self.assertEqual(w.last_connections, 0)
