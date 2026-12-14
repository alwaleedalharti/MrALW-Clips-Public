"""Local, fixed messages only. Never echo exception text or session data."""
from dataclasses import dataclass
import errno
import ssl

from core import PORT


@dataclass(frozen=True)
class StartFailure:
    event: str
    message: str


INVALID_HOST = StartFailure(
    "network-invalid-address",
    "العنوان غير صالح. حدّث عناوين الشبكة واختر عنوان IPv4 المحلي للكمبيوتر.",
)


def classify_start_failure(error):
    """Classify only observed failures. A bind error does not identify a firewall."""
    if isinstance(error, ssl.SSLError):
        return StartFailure("network-tls-error", "تعذّر تجهيز TLS محليًا. راجع سجل التشغيل قبل تغيير الاقتران.")
    if isinstance(error, OSError):
        code = getattr(error, "winerror", None) or error.errno
        if code in (errno.EADDRINUSE, 10048):
            return StartFailure("network-port-busy", f"المنفذ {PORT} مستخدم. تحقق من إغلاق النسخة السابقة بالكامل ثم أعد المحاولة.")
        if code in (errno.EADDRNOTAVAIL, 10049):
            return StartFailure("network-address-unavailable", "عنوان الكمبيوتر لم يعد متاحًا. حدّث عناوين الشبكة واختر العنوان الحالي.")
        if code in (errno.ENETDOWN, errno.ENETUNREACH, 10050, 10051):
            return StartFailure("network-offline", "الشبكة غير متاحة. تحقّق من اتصال الكمبيوتر ثم حدّث العناوين.")
        if code in (errno.EACCES, errno.EPERM, 10013, 5):
            return StartFailure("network-access-denied", "رفض النظام الوصول أثناء بدء الاتصال. راجع أذونات التطبيق وسجل التشغيل.")
    return StartFailure("network-unavailable", "تعذّر بدء الاتصال المحلي. راجع سجل التشغيل ثم أعد المحاولة.")
