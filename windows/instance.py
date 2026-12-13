"""One desktop instance per user/data folder, with local window activation.

Keep the existing lock filename for compatibility with older builds. Never
remove a live or unverifiable owner's lock, or infer staleness from file age.
"""
import ctypes
from ctypes import wintypes
import hashlib
import os
from pathlib import Path
from PySide6.QtCore import QLockFile, QSysInfo
from PySide6.QtNetwork import QLocalServer, QLocalSocket


def windows_process_dead(pid):
    """True only for a confirmed dead PID; denied/unknown is not dead."""
    if os.name != "nt" or pid <= 0:
        return None
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel.WaitForSingleObject.restype = wintypes.DWORD
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.restype = wintypes.BOOL
    handle = kernel.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE only
    if not handle:
        return True if ctypes.get_last_error() == 87 else None
    try:
        result = kernel.WaitForSingleObject(handle, 0)
        return True if result == 0 else False if result == 258 else None
    finally:
        kernel.CloseHandle(handle)


class InstanceGuard:
    def __init__(self, folder):
        self.path = Path(folder) / "instance.lock"
        self.lock = QLockFile(str(self.path))
        self.lock.setStaleLockTime(0)
        normalized = os.path.normcase(os.path.abspath(folder))
        self.name = "MrALWClip-" + hashlib.sha256(normalized.encode()).hexdigest()[:32]
        self.endpoint = None

    def acquire(self, timeout=100):
        if self.lock.tryLock(timeout):
            return True
        if self.lock.error() != QLockFile.LockError.LockFailedError:
            return False
        # Qt documents a Windows stale-lock edge case with non-ASCII hostnames.
        # Confirm local ownership and process termination independently before
        # attempting recovery. Qt/Windows still prevents deletion of a live lock.
        try:
            before = self.path.read_bytes()
            pid, host, _ = self.lock.getLockInfo()
            if (len(before) <= 4096 and pid > 0
                    and host.casefold() == QSysInfo.machineHostName().casefold()
                    and windows_process_dead(pid) is True
                    and self.path.read_bytes() == before
                    and self.lock.removeStaleLockFile()):
                return self.lock.tryLock(timeout)
        except OSError:
            pass
        return False

    def failure_message(self):
        if self.lock.error() == QLockFile.LockError.PermissionError:
            return "تعذّر الوصول إلى ملف تشغيل البرنامج. تحقق من صلاحيات مستخدم Windows."
        if self.lock.error() != QLockFile.LockError.LockFailedError:
            return "تعذّر إنشاء قفل تشغيل البرنامج. تحقق من مساحة القرص وصلاحيات المستخدم."
        pid, _, _ = self.lock.getLockInfo()
        detail = f" (PID: {pid})" if pid > 0 else ""
        return ("توجد نسخة أخرى أو قفل تشغيل لم يمكن التحقق منه" + detail + ".\n"
                "تعذّر استعادة نافذتها. إذا لم تظهر، أنهِ شجرة MrALWClip.exe من مدير المهام ثم افتح البرنامج مجددًا.")

    def request_activation(self):
        client = QLocalSocket()
        client.connectToServer(self.name)
        try:
            if not client.waitForConnected(500):
                return False
            if client.bytesAvailable() == 0 and not client.waitForReadyRead(1000):
                return False
            return bytes(client.readAll()) == b"restored"
        finally:
            client.abort()

    def listen(self, window):
        if not self.lock.isLocked():
            raise RuntimeError("Activation requires the instance lock")
        self.endpoint = QLocalServer(window)
        self.endpoint.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        self.endpoint.setMaxPendingConnections(4)
        if os.name != "nt":
            QLocalServer.removeServer(self.name)  # Exclusive owner; Unix crash residue only.
        self.endpoint.newConnection.connect(lambda: self._activate(window))
        if not self.endpoint.listen(self.name):
            raise RuntimeError("Could not create local activation endpoint")

    def _activate(self, window):
        while self.endpoint.hasPendingConnections():
            client = self.endpoint.nextPendingConnection()
            client.disconnected.connect(client.deleteLater)
            if not window.shutting_down:
                window.restore_window()
                client.write(b"restored")
            client.disconnectFromServer()

    def release(self):
        if self.endpoint is not None:
            self.endpoint.close()
        self.lock.unlock()
