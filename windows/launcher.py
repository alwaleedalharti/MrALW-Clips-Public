"""Try to activate an existing window before importing the application."""
import faulthandler
import os
from pathlib import Path
import sys
import time

from startup_log import StartupLog, ignore_event
import settings


def install_diagnostics(trace):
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
            trace("python-error")
            import traceback
            log.write(time.strftime("%Y-%m-%d %H:%M:%S ") + kind.__name__ + "\n")
            for frame, line in traceback.walk_tb(tb):
                log.write(f"{Path(frame.f_code.co_filename).name}:{line} {frame.f_code.co_name}\n")
        except Exception:
            pass
        previous_hook(kind, value, tb)
    sys.excepthook = report
    import threading

    def thread_exception(args):
        report(args.exc_type, args.exc_value, args.exc_traceback)
    threading.excepthook = thread_exception
    return report


def main():
    smoke = "--smoke-test" in sys.argv
    preview = "--preview" in sys.argv or smoke
    if os.name != "nt" and not preview: raise SystemExit("Windows 10/11 required")
    startup = "--startup" in sys.argv
    trace = ignore_event
    if not preview:
        trace = StartupLog(settings.settings_path().parent, settings.VERSION)
        trace("login" if startup else "launch")

    try:
        from PySide6.QtCore import QStandardPaths, QTimer
        from PySide6.QtWidgets import QApplication, QMessageBox
        from instance import InstanceGuard
    except (ImportError, OSError):
        trace("qt-load-error")
        if preview:
            raise
        if os.name == "nt":
            import ctypes
            ctypes.windll.user32.MessageBoxW(
                None, "تعذّر تحميل مكونات Qt. تحقق من اكتمال التثبيت ومن وجود مجلد _internal بجوار البرنامج.",
                "MrALW Clip", 0x10)
        return 1
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    trace("qt-ready")
    app.setApplicationName("MrALWClip"); app.setOrganizationName("MrALW")
    folder = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
    os.makedirs(folder, exist_ok=True)
    guard = InstanceGuard(folder)
    if not preview and not guard.acquire(0):
        # A delayed login launch should never pop an existing window back up.
        if startup and guard.lock.error() == guard.lock.LockError.LockFailedError:
            trace("login-duplicate")
            return
        # Retry during the short gap between acquiring the lock and
        # opening the local channel. Never wait for a live owner to quit.
        deadline = time.monotonic() + 2.5
        while time.monotonic() < deadline:
            if guard.request_activation():
                trace("activated-existing")
                return
            if guard.acquire(50):
                break
        # An exiting owner has no UI loop; let its queued cleanup release the
        # lock before treating a rapid restart as an unavailable instance.
        if not guard.lock.isLocked():
            trace("lock-unavailable")
            QMessageBox.information(None, "MrALW Clip", guard.failure_message())
            return
    window = None
    recovery = False
    finished = False
    try:
        if not preview:
            recovery = trace.claim()
            install_diagnostics(trace)
            if recovery:
                app.setStyle("Fusion")
                trace("recovery")
        try:
            from app import Window, smoke_window
            from placement import position_window
            trace("window-creating")
            window = Window(preview=preview, preferences=settings.DEFAULTS.copy() if smoke else None,
                            trace=trace, recovery=recovery)
            position_window(window)
            trace("window-ready")
        except Exception:
            if smoke: raise
            trace("initialization-error")
            sys.excepthook(*sys.exc_info())
            QMessageBox.critical(None, "MrALW Clip", "تعذّر تجهيز التطبيق. راجع سجل التشغيل في مجلد MrALWClip داخل LocalAppData.")
            return 1
        app.aboutToQuit.connect(window.shutdown)
        if not preview:
            try: guard.listen(window)
            except RuntimeError:
                trace("initialization-error")
                QMessageBox.critical(None, "MrALW Clip", "تعذّر إنشاء قناة استعادة نافذة البرنامج. أعد تشغيله.")
                return 1
        background = (startup and not preview and not recovery
                      and window.preferences["start_minimized"])
        trace("background" if background else "foreground")
        if not background:
            window.show()
        elif not window.tray.isVisible():
            window.showMinimized()
        if smoke:
            smoke_window(app, window)
            return
        # A second short-lived instance must never mark this session stable.
        QTimer.singleShot(12000, window, lambda: trace("stable"))
        trace("loop-running")
        result = app.exec()
        trace(f"loop-exit-{result}")
        finished = result == 0
        return result
    finally:
        try:
            if window is not None:
                window.shutdown()
                # Keep the lock until queued disposal and any in-flight start/encode
                # finish. A new process must not race an old listener or identity.
                window.network_executor.shutdown(wait=True)
                window.executor.shutdown(wait=True)
                if finished:
                    trace("closed")
        finally:
            guard.release()


if __name__ == "__main__":
    sys.exit(main())
