"""Regression tests with synthetic images and an isolated clipboard."""
import os
from pathlib import Path
import sys
import tempfile
import threading
from unittest import TestCase
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "windows"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox
from app import Window, encode_image
from capture import CaptureCoordinator, prepare_previews
import settings


class CaptureTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)

    def setUp(self):
        self.w = Window(preview=True, preferences={**settings.DEFAULTS, "capacity": 3})
        self.w.timer.stop()
        self.w.server = Mock()
        self.w.server.listener.getsockname.return_value = ("127.0.0.1", 1)
        self.w.server.status.return_value = {"connections": 1}
        self.w.allow_capture = True
        self.gate = threading.Event()
        self.w.executor.submit(self.gate.wait, 5)

    def tearDown(self):
        self.gate.set()
        self.w.shutdown()
        self.w.executor.shutdown(wait=True)
        self.w.network_executor.shutdown(wait=True)
        self.w.deleteLater()
        self.app.processEvents()

    def put(self, width, force=False):
        image = QImage(width, 50, QImage.Format.Format_RGB32)
        image.fill(QColor("red"))
        self.w.clipboard.setImage(image)
        if force:
            self.w.clipboard_changed(force=True)
        return image

    def finish(self):
        self.gate.set()
        for _ in range(300):
            QTest.qWait(10)
            if not self.w.capture_busy:
                return
        self.fail("Capture queue did not drain")

    def widths(self):
        return [entry["width"] for entry in self.w.store.history()["items"]]

    def manual_pair(self):
        self.w.preferences["manual_send"] = True
        self.put(100, True)
        self.put(200, True)

    def test_repeated_signal_during_and_after_processing(self):
        self.put(100)
        self.w.clipboard.dataChanged.emit()
        self.finish()
        self.w.clipboard.dataChanged.emit()
        self.finish()
        self.assertEqual(self.widths(), [100])
        self.w.clipboard_changed(force=True)
        self.finish()
        self.assertEqual(self.widths(), [100, 100])

    def test_manual_snapshots(self):
        self.manual_pair()
        self.put(300)
        self.finish()
        self.assertEqual(self.widths(), [200, 100])

    def test_clear_cancels_pending(self):
        self.manual_pair()
        self.w.clear_images()
        self.put(300)
        self.finish()
        self.assertEqual(self.widths(), [])

    def test_pause_resume_keeps_only_new_manual_request(self):
        self.manual_pair()
        self.w.toggle_pause()
        self.w.toggle_pause()
        self.put(300, True)
        self.put(400)
        self.finish()
        self.assertEqual(self.widths(), [300])

    def test_distinct_rapid_images(self):
        self.put(100)
        self.put(200)
        self.finish()
        self.assertEqual(self.widths(), [200, 100])

    def test_monitor_disabled_while_encoding(self):
        self.put(100)
        self.w.quick_monitor.setChecked(False)
        self.finish()
        self.assertEqual(self.widths(), [])
        self.assertNotIn("مفعّل", self.w.tray_auto.text())

    def test_delete_keeps_original_target(self):
        self.put(100)
        self.finish()
        def confirm(*_):
            self.put(200)
            self.finish()
            return QMessageBox.StandardButton.Yes
        with patch.object(QMessageBox, "question", confirm):
            self.w.delete_selected()
        self.assertEqual(self.widths(), [200])

    def test_export_keeps_original_target(self):
        original = self.put(100)
        self.finish()
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "test.png"
            def choose(*_):
                self.put(200)
                self.finish()
                return str(path), "PNG"
            with patch.object(QFileDialog, "getSaveFileName", choose):
                self.w.save_selected()
            self.assertEqual(path.read_bytes(), encode_image(original)[0])
            self.assertEqual(self.widths(), [200, 100])

    def test_no_export_of_replacement_when_original_gone(self):
        self.w.store.configure(300, 1)
        self.put(100)
        self.finish()
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "test.png"
            def choose(*_):
                self.put(200)
                self.finish()
                return str(path), "PNG"
            with patch.object(QFileDialog, "getSaveFileName", choose):
                self.w.save_selected()
            self.assertFalse(path.exists())

    def test_bounded_worker_previews_keep_original_and_reuse_pixels(self):
        import base64
        image = QImage(2560, 1440, QImage.Format.Format_ARGB32)
        image.fill(QColor(250, 120, 38, 180))
        threads = []

        def record_worker(original):
            threads.append(threading.get_ident())
            return prepare_previews(original)

        with patch("capture.prepare_previews", side_effect=record_worker), \
                patch.object(self.w, "register_image", side_effect=AssertionError("GUI decode")):
            self.w.clipboard.setImage(image)
            self.finish()
            self.w.refresh()
        self.assertEqual(len(threads), 1)
        self.assertNotEqual(threads[0], threading.get_ident())
        row = self.w.records[self.w.selected]
        self.assertEqual(row["preview"].size().toTuple(), (1280, 720))
        self.assertLessEqual(row["thumb"].width(), 440)
        self.assertEqual(row["preview"].toImage().pixelColor(0, 0).alpha(), 180)
        self.assertEqual(self.w.image_preview.pixmap.cacheKey(), self.w.history_preview.pixmap.cacheKey())
        raw = base64.b64decode(self.w.store.fetch(self.w.selected)["png"])
        self.assertEqual(raw, encode_image(image)[0])
        self.w.clear_images()
        self.assertFalse(self.w.records)
        self.assertTrue(self.w.image_preview.pixmap.isNull())
        self.assertTrue(self.w.history_preview.pixmap.isNull())

    def test_recent_selection_updates_gallery_without_timer(self):
        self.put(100)
        self.finish()
        self.put(200)
        self.finish()
        self.w.history.setCurrentRow(1)
        self.assertEqual(self.w.history_list.currentRow(), 1)
        self.assertTrue(self.w.history_open.isEnabled())
        for canvas in (self.w.image_preview, self.w.history_preview):
            self.assertEqual(canvas.pixmap.cacheKey(), self.w.records[self.w.selected]["preview"].cacheKey())
        self.assertEqual(self.w.store.fetch(self.w.selected)["width"], 100)

    def test_portrait_and_tiny_previews(self):
        for size, target in [((800, 1600), (360, 720)), ((44, 20), (44, 20))]:
            image = QImage(*size, QImage.Format.Format_RGB32)
            image.fill(QColor("blue"))
            display, thumb = prepare_previews(image)
            self.assertEqual(display.size().toTuple(), target)
            self.assertLessEqual(thumb.height(), min(size[1], 260))

    def test_clear_releases_thumbnail(self):
        self.put(100)
        self.finish()
        self.w.transfer_path.receipt(self.w.records[self.w.selected]["thumb"])
        self.w.clear_images()
        self.assertTrue(self.w.transfer_path.thumb.isNull())

    def test_history_preview_uses_one_read(self):
        self.put(100)
        self.finish()
        fetch = self.w.store.fetch
        def expire(iid):
            result = fetch(iid)
            self.w.store.remove(iid)
            return result
        with patch.object(self.w.store, "fetch", side_effect=expire) as read:
            self.w.update_history_actions()
            self.assertEqual(read.call_count, 1)
        self.w.refresh()
        self.assertTrue(self.w.history_preview.pixmap.isNull())


    def test_repeat_identical_image_outside_burst_is_new(self):
        now = [1.0]
        self.w.captures = CaptureCoordinator(lambda: now[0])
        self.put(100)
        self.finish()
        now[0] += 1
        self.put(100)
        self.finish()
        self.assertEqual(self.widths(), [100, 100])

    def test_same_sequence_across_worker_and_later_notifications(self):
        now = [1.0]
        c = CaptureCoordinator(lambda: now[0])
        image = QImage(2, 2, QImage.Format.Format_RGB32)
        image.fill(QColor("black"))
        self.assertEqual(c.enqueue(image, False, 14), "start")
        self.assertEqual(c.enqueue(image, False, 14), "duplicate")
        self.assertTrue(c.complete(c.running, b"same"))
        now[0] += 5
        self.assertEqual(c.enqueue(image, False, 14), "duplicate")
        self.assertEqual(c.enqueue(image, False, 15), "start")
        self.assertTrue(c.complete(c.running, b"same"))
        self.assertEqual(c.enqueue(image, False, 16), "start")
        self.assertFalse(c.complete(c.running, b"same"))
        self.assertEqual(c.enqueue(image, True, 16), "start")
        self.assertTrue(c.complete(c.running, b"same"))

    def test_stop_cancels_both_before_reconnect(self):
        self.manual_pair()
        self.w.stop()
        self.w.server = Mock()
        self.w.server.listener.getsockname.return_value = ("127.0.0.1", 1)
        self.w.server.status.return_value = {"connections": 1}
        self.w.allow_capture = True
        self.put(300)
        self.finish()
        self.assertEqual(self.widths(), [])

    def test_manual_priority_over_automatic(self):
        self.put(100)
        self.w.preferences["manual_send"] = True
        self.put(200, True)
        self.w.preferences["manual_send"] = False
        self.put(300)
        self.finish()
        self.assertEqual(self.widths(), [200, 100])

    def test_open_system_startup_and_keep_unsaved_toggle(self):
        self.w.preview_mode = False
        with patch("app.os") as platform, patch.object(settings, "read_startup", return_value=None), \
                patch("app.QDesktopServices.openUrl", return_value=True) as launch:
            platform.name = "nt"
            self.w.auto_start.setChecked(True)
            self.w.refresh_startup()
            self.assertTrue(self.w.auto_start.isChecked())
            self.w.open_startup_apps()
            self.assertEqual(launch.call_args.args[0].toString(), "ms-settings:startupapps")


class StartupTests(TestCase):
    def test_path_with_spaces_and_startup_flag(self):
        with patch.object(sys, 'executable', r'C:\My Apps\MrALWClip.exe'), patch.object(sys, 'frozen', True, create=True):
            self.assertEqual(settings.startup_command(), r'"C:\My Apps\MrALWClip.exe" --startup')

    def test_save_restores_previous_registration_on_error(self):
        previous = ("old-path --startup", 1)
        with patch.dict(sys.modules, winreg=Mock(REG_SZ=1)), patch.object(settings, "os", name="nt") as platform, \
                patch.object(settings, "read_startup", side_effect=[previous, None]), \
                patch.object(settings, "_write_startup") as write, \
                patch.object(settings, "save", side_effect=OSError):
            platform.name = "nt"
            with self.assertRaises(OSError):
                settings.save_with_startup({"auto_start": False})
            self.assertEqual([c.args[0] for c in write.call_args_list], [None, previous])

    def test_registration_toggle_does_not_touch_system_approval(self):
        from unittest.mock import MagicMock
        reg = MagicMock(REG_SZ=1)
        with patch.dict(sys.modules, winreg=reg), patch.object(settings, "os") as platform, \
                patch.object(settings, "startup_command", return_value="app --startup"), \
                patch.object(settings, "save"):
            platform.name = "nt"
            reg.QueryValueEx.side_effect = [FileNotFoundError, ("app --startup", 1),
                                            ("app --startup", 1), FileNotFoundError]
            settings.save_with_startup({"auto_start": True})
            settings.save_with_startup({"auto_start": False})
            key = reg.CreateKey.return_value.__enter__.return_value
            reg.SetValueEx.assert_called_once_with(key, "MrALWClip", 0, 1, "app --startup")
            reg.DeleteValue.assert_called_once_with(key, "MrALWClip")
            for call in reg.CreateKey.call_args_list:
                self.assertEqual(call.args, (reg.HKEY_CURRENT_USER, settings.RUN_KEY))
