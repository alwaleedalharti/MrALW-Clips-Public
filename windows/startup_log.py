"""Small local event history. Never log arguments, paths or payloads."""
import os
from pathlib import Path
import time


class StartupLog:
    def __init__(self, folder, version):
        self.path = Path(folder) / "startup.log"
        self.version = version
        self.start = time.monotonic()
        self.pid = os.getpid()
        self.early_exits = 0
        self.previous = None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            if self.path.exists() and self.path.stat().st_size > 128 * 1024:
                self.path.replace(self.path.with_name("previous-startup.log"))
        except OSError:
            pass  # A read-only or full disk must not block startup.

    def __call__(self, event):
        # Only fixed internal event names and numeric status codes go here.
        try:
            elapsed = int((time.monotonic() - self.start) * 1000)
            with self.path.open("a", encoding="ascii") as stream:
                stream.write(f"{int(time.time())} {self.version} {self.pid} {elapsed} {event}\n")
        except (OSError, UnicodeError):
            pass

    def claim(self):
        """Only the lock owner may arm recovery. Ignore duplicate launch attempts."""
        recent = 0
        try:
            with self.path.open("rb") as stream:
                stream.seek(max(0, os.fstat(stream.fileno()).st_size - 131072))
                lines = stream.read().splitlines()
            self.previous = previous_session(lines, self.version)
            for line in reversed(lines):
                fields = line.decode("ascii", errors="ignore").split()
                if len(fields) != 5 or fields[1] != self.version:
                    continue
                event = fields[-1]
                if event in ("stable", "closed", "initialization-error"):
                    break
                if event.startswith("owner-"):
                    if 0 <= time.time() - int(fields[0]) < 300:
                        recent = min(2, 1 + max(0, int(event[6:])))
                    break
        except (OSError, ValueError):
            pass
        self.early_exits = recent
        self(f"owner-{recent}")
        return recent >= 2


def ignore_event(event):
    pass


def previous_session(lines, version):
    """Report the last primary session, ignoring activation-only processes."""
    owner = None
    result = None
    for raw in lines:
        fields = raw.split()
        if len(fields) != 5 or fields[1] != version.encode("ascii") or not fields[2].isdigit():
            continue
        pid, event = fields[2], fields[4]
        if event in (b"owner-0", b"owner-1", b"owner-2"):
            owner = pid
            result = "لم يُسجّل انتهاء الجلسة السابقة. السبب غير معروف."
        elif event == b"qt-load-error":
            result = "تعذّر تحميل مكونات Qt. تحقّق من اكتمال ملفات التثبيت."
        elif owner and pid == owner:
            if event == b"initialization-error":
                result = "تعذّر تجهيز النافذة أو قناة استعادة التطبيق."
            elif event == b"python-error":
                result = "سُجّل خطأ برمجي في الجلسة السابقة. راجع crash.log محليًا."
            elif event == b"closed":
                result = "أُغلقت الجلسة السابقة بصورة طبيعية."
                owner = None
    return result
