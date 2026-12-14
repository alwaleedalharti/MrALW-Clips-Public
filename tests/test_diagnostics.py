import errno
import os
from pathlib import Path
import ssl
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "windows"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
from app import Window
from diagnostics import classify_start_failure
from startup_log import StartupLog, previous_session
import settings


class DiagnosticChecks(TestCase):
    def test_messages_use_fixed_categories_only(self):
        for code, expected in [(10048, "port-busy"), (10049, "address-unavailable"),
                               (10013, "access-denied"), (10050, "offline"),
                               (errno.EADDRINUSE, "port-busy"), (None, "unavailable")]:
            with self.subTest(code=code):
                problem = classify_start_failure(OSError(code, "private text"))
                self.assertEqual(problem.event, "network-" + expected)
                self.assertNotIn("private text", problem.message)
                self.assertNotIn("جدار الحماية", problem.message)
        self.assertEqual(classify_start_failure(ssl.SSLError("private")).event, "network-tls-error")

    def test_native_windows_error_takes_precedence(self):
        error = OSError(errno.EACCES, "private")
        error.winerror = 10049
        self.assertEqual(classify_start_failure(error).event, "network-address-unavailable")

    def test_no_crash_assumption_on_missing_exit(self):
        with TemporaryDirectory() as folder:
            log = StartupLog(folder, settings.VERSION)
            log.claim()
            self.assertIsNone(log.previous)
            log("stable")
            log("activated-existing")
            log.claim()
            self.assertIn("غير معروف", log.previous)
            log("closed")
            log("login-duplicate")
            log.claim()
            self.assertIn("طبيعية", log.previous)

    def test_reporting_ignores_unrelated_process_and_unknown_text(self):
        events = [b"1 1.0 5 0 owner-0", b"1 1.0 6 2 closed", b"unreadable",
                  b"1 1.0 5 0 arbitrary-message", b"2 2.0 5 0 closed"]
        self.assertIn("غير معروف", previous_session(events, "1.0"))
        self.assertIn("Qt", previous_session(events + [b"3 1.0 9 0 qt-load-error"], "1.0"))
        self.assertIsNone(previous_session(events, "3.0"))

    def test_failed_start_shows_specific_reason_until_retry(self):
        app = QApplication.instance() or QApplication([])
        app.setQuitOnLastWindowClosed(False)
        with TemporaryDirectory() as folder:
            trace = StartupLog(folder, settings.VERSION)
            trace.claim()
            trace.claim()
            w = Window(preview=True, trace=trace, preferences=settings.DEFAULTS)
            try:
                w.preview_mode = False
                w.host.setCurrentText("192.168.1.20")
                with patch("app.ClipServer", side_effect=OSError(10048, "private text")):
                    w.start()
                    for _ in range(200):
                        if not w.start_pending:
                            break
                        QTest.qWait(10)
                self.assertFalse(w.start_pending)
                self.assertEqual(w.start_failure.event, "network-port-busy")
                self.assertIn("45831", w.pair_state_description.text())
                self.assertNotIn("private text", trace.path.read_text())
                with patch("app.QMessageBox.information") as dialog:
                    w.diagnose()
                    self.assertIn("45831", dialog.call_args.args[2])
                    self.assertIn("غير معروف", dialog.call_args.args[2])
                w.stop()
                self.assertIsNone(w.start_failure)
                self.assertNotIn("45831", w.pair_state_description.text())
            finally:
                w.shutdown()
                w.deleteLater()
                app.processEvents()

    def test_message_box_text_contrasts_with_painted_background(self):
        from PySide6.QtWidgets import QLabel, QMessageBox
        from motion import contrast_ratio
        app = QApplication.instance() or QApplication([])
        w = Window(preview=True, preferences=settings.DEFAULTS.copy())
        try:
            w.high_contrast = False
            for theme in ("dark", "light"):
                w.preferences["theme"] = theme
                w.apply_theme()
                box = QMessageBox(QMessageBox.Icon.Information, "حالة الاتصال",
                                  "أُغلقت الجلسة السابقة بصورة طبيعية.", parent=w)
                box.show()
                try:
                    app.processEvents()
                    label = next(item for item in box.findChildren(QLabel) if item.text() == box.text())
                    pixels = box.grab().toImage()
                    corner = label.mapTo(box, label.rect().topLeft())
                    scale = pixels.devicePixelRatio()
                    background = pixels.pixelColor(round(corner.x()*scale), round(corner.y()*scale))
                    foreground = label.palette().color(label.foregroundRole())
                    self.assertGreaterEqual(contrast_ratio(foreground, background), 4.5, theme)
                finally:
                    box.close()
                    box.deleteLater()
        finally:
            w.shutdown()
            w.deleteLater()
            app.processEvents()
