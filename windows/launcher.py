"""Try to activate an existing window before importing the application."""
import faulthandler
import os
from pathlib import Path
import sys
import time

from PySide6.QtCore import QStandardPaths
from PySide6.QtWidgets import QApplication, QMessageBox
from instance import InstanceGuard


def install_diagnostics():
    """Local crash stacks only. No arguments, clipboard data or exception messages."""
    if not getattr(sys, 'frozen', False):
        return
    try:
        folder = Path(os.environ["LOCALAPPDATA"]) / "MrALWClip"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / "crash.log"
        if path.exists() and path.stat().st_size > 128 * 1024:
            path.replace(folder / "previous-crash.log")
        log = path.open("a", encoding="utf-8", buffering=1)
        faulthandler.enable(file=log, all_threads=False)
    except (KeyError, OSError, RuntimeError):
        return

    previous_hook = sys.excepthook

    def report(kind, value, tb):
        try:
            import traceback
            log.write(time.strftime("%Y-%m-%d %H:%M:%S ") + kind.__name__ + "\n")
            for frame, line in traceback.walk_tb(tb):
                log.write(f"{Path(frame.f_code.co_filename).name}:{line} {frame.f_code.co_name}\n")
        except Exception:
            pass
        previous_hook(kind, value, tb)
    sys.excepthook = report


def main():
    smoke = "--smoke-test" in sys.argv
    preview = "--preview" in sys.argv or smoke
    if os.name != "nt" and not preview: raise SystemExit("Windows 10/11 required")
    app = QApplication(sys.argv); app.setQuitOnLastWindowClosed(False)
    app.setApplicationName("MrALWClip"); app.setOrganizationName("MrALW")
    folder = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
    os.makedirs(folder, exist_ok=True)
    guard = InstanceGuard(folder)
    if not preview and not guard.acquire(0):
        # Retry during the short gap between acquiring the lock and
        # opening the local channel. Never wait for a live owner to quit.
        deadline = time.monotonic() + 2.5
        while time.monotonic() < deadline:
            if guard.request_activation():
                return
            if guard.acquire(50):
                break
        # An exiting owner has no UI loop; let its queued cleanup release the
        # lock before treating a rapid restart as an unavailable instance.
        if not guard.lock.isLocked():
            QMessageBox.information(None, "MrALW Clip", guard.failure_message())
            return
    window = None
    try:
        if not preview:
            install_diagnostics()
        from app import Window, smoke_window
        import settings
        try: window = Window(preview=preview, preferences=settings.DEFAULTS.copy() if smoke else None)
        except Exception:
            if smoke: raise
            QMessageBox.critical(None, "MrALW Clip", "تعذّر قراءة بيانات الربط. تحقق من صلاحيات مستخدم Windows."); return
        app.aboutToQuit.connect(window.shutdown)
        if not preview:
            try: guard.listen(window)
            except RuntimeError:
                QMessageBox.critical(None, "MrALW Clip", "تعذّر إنشاء قناة استعادة نافذة البرنامج. أعد تشغيله."); return
        background = ("--startup" in sys.argv and not preview
                      and window.preferences["start_minimized"])
        if not background:
            window.show()
        elif not window.tray.isVisible():
            window.showMinimized()
        if smoke:
            smoke_window(app, window)
            return
        return app.exec()
    finally:
        try:
            if window is not None:
                window.shutdown()
                # Keep the lock until queued disposal and any in-flight start/encode
                # finish. A new process must not race an old listener or identity.
                window.network_executor.shutdown(wait=True)
                window.executor.shutdown(wait=True)
        finally:
            guard.release()


if __name__ == "__main__":
    sys.exit(main())
