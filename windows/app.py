from __future__ import annotations
import base64
import io
import os
import sys
import threading
from datetime import datetime
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from PySide6.QtCore import Qt, QTimer, QBuffer, QIODevice, QObject, Signal, QEvent, QSize
from PySide6.QtGui import QIcon, QPixmap, QImage, QPainter, QColor, QPen, QFont, QDesktopServices, QKeySequence, QShortcut, QLinearGradient
from PySide6.QtCore import QUrl, Slot
from PySide6.QtNetwork import QNetworkInterface
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QComboBox, QLineEdit, QTextEdit, QMessageBox, QSystemTrayIcon, QMenu,
    QScrollArea, QDialog, QFileDialog)
import qrcode
from core import ClipServer, ImageStore, MAX_IMAGE, MAX_PIXELS, PORT, fingerprint, pairing_text, private_ipv4
from identity import load_identity
from ui import DesktopUI
from native import accessibility_preferences, clipboard_sequence, native_hidden
from capture import CaptureCoordinator, prepare_capture, prepare_previews
from design import icon
import settings
from startup_log import ignore_event
from diagnostics import INVALID_HOST, classify_start_failure

BUILD_URL = "https://github.com/alwaleedalharti/MrALW-Clips-Public/releases"

def brand_icon(size=128):
    image = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(size / 128, size / 128)
    p.setPen(Qt.PenStyle.NoPen)
    gradient=QLinearGradient(0,0,128,128); gradient.setColorAt(0,QColor("#164884")); gradient.setColorAt(1,QColor("#0B1220"))
    p.setBrush(gradient); p.drawRoundedRect(0,0,128,128,28,28)
    p.setBrush(Qt.BrushStyle.NoBrush); p.setPen(QPen(QColor("#5EEAD4"),7))
    p.drawRoundedRect(30,29,48,48,9,9)
    p.setPen(Qt.PenStyle.NoPen); p.setBrush(QColor("#9DF4EB")); p.drawRoundedRect(55,54,48,48,9,9)
    p.end()
    return QIcon(QPixmap.fromImage(image))


def encode_image(image):
    if image.width() * image.height() > MAX_PIXELS:
        raise ValueError("الصورة تتجاوز ١٦ مليون بكسل")
    buffer = QBuffer(); buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if not image.save(buffer, "PNG"):
        raise ValueError("تعذّر تجهيز الصورة")
    png = bytes(buffer.data())
    if len(png) > MAX_IMAGE: raise ValueError("الصورة تتجاوز ٨ ميغابايت")
    return png, image.width(), image.height()


class Bridge(QObject):
    captured = Signal(object)
    started = Signal(object)


class Window(DesktopUI, QMainWindow):
    def __init__(self, *, preview=False, preferences=None, trace=ignore_event, recovery=False):
        super().__init__()
        self.trace = trace
        self.recovery = recovery
        self.preview_mode = preview
        self.preferences = settings.validate(preferences if preferences is not None else settings.load())
        if not preview and os.name == "nt":
            try:
                self.preferences["auto_start"] = settings.read_startup() is not None
            except OSError:
                pass  # Show the read error in the startup panel.
        self.base_font_size = max(10.5, QApplication.font().pointSizeF())
        self.store = ImageStore(ttl=self.preferences["ttl"], capacity=self.preferences["capacity"])
        self.identity = None if preview else load_identity()
        self.trace("identity-ready")
        self.server = None; self.pending_server = None; self.start_pending = False; self.shutting_down = False
        self.start_failure = None
        self.server_lifecycle = threading.Lock()
        self.paused = False; self.epoch = 0; self.selected = ""; self.last_ids = []
        self.captures = CaptureCoordinator()
        self.own_clipboard_sequence = 0
        self.allow_capture = False; self.suppress_clipboard = False; self.own_clipboard_key = None
        self.preview_key = None; self.records = {}; self.record_order = 0
        self.viewer = None; self.viewer_id = ""
        self.session_captures = 0; self.session_deliveries = 0; self.last_success = ""
        self.reveal_pairing = False; self.last_connections = 0; self.qr_key = None; self.qr_source = QPixmap()
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="clip-encode")
        self.network_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="clip-network")
        self.bridge = Bridge(self)
        # Even a Future that finished before add_done_callback must hand
        # ownership back through the event loop, never re-enter the caller.
        self.bridge.captured.connect(self.capture_finished, Qt.ConnectionType.QueuedConnection)
        self.bridge.started.connect(self.server_started, Qt.ConnectionType.QueuedConnection)
        self.setWindowTitle("MrALW Clip · " + settings.VERSION)
        self.resize(1280, 860); self.setMinimumSize(820, 620)
        self.setWindowIcon(brand_icon()); self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.build_ui()
        self.trace("ui-built")
        self.setup_tray()
        self.trace("tray-ready")
        self.apply_theme()
        self.timer = QTimer(self); self.timer.timeout.connect(self.refresh_tick); self.timer.start(500)
        self.clipboard = QApplication.clipboard(); self.clipboard.dataChanged.connect(self.clipboard_changed)
        self.shortcuts = []
        for sequence, action in [("Ctrl+Shift+Return", lambda: self.clipboard_changed(force=True)),
                                 ("Alt+1", lambda: self.navigate(0)), ("Alt+2", lambda: self.navigate(1)),
                                 ("Alt+3", lambda: self.navigate(2)), ("Alt+4", lambda: self.navigate(4))]:
            shortcut = QShortcut(QKeySequence(sequence), self); shortcut.activated.connect(action); self.shortcuts.append(shortcut)
        self.image_shortcuts = []
        for sequence, action in [("Ctrl+C", self.copy_selected), ("Ctrl+S", self.save_selected), ("Ctrl+O", self.open_selected)]:
            shortcut = QShortcut(QKeySequence(sequence), self); shortcut.activated.connect(action); self.image_shortcuts.append(shortcut)
        QApplication.instance().focusChanged.connect(self.focus_changed)
        self.focus_changed(None, QApplication.focusWidget())
        self.refresh()
        self.auto_start_timer = QTimer(self)
        self.auto_start_timer.setSingleShot(True)
        self.auto_start_timer.timeout.connect(self.start)
        if recovery:
            self.status.setText("بدء احتياطي بعد انقطاع التشغيل مرتين. اضغط «بدء الاتصال» للنقل. لم تتغير إعداداتك.")
        elif self.preferences["auto_connect"] and not preview:
            self.auto_start_timer.start(100)

    def focus_changed(self, old, now):
        editing = isinstance(now, (QLineEdit, QTextEdit, QComboBox)) or isinstance(now.parent() if now else None, QComboBox)
        for shortcut in self.image_shortcuts: shortcut.setEnabled(not editing)

    def populate_hosts(self):
        current = self.host.currentText().strip() or self.preferences["host"]
        # Enumerate local interfaces without blocking first paint on DNS.
        hosts = sorted({address.toString() for address in QNetworkInterface.allAddresses()
                        if private_ipv4(address.toString())})
        self.host.clear(); self.host.addItems(hosts)
        if current: self.host.setCurrentText(current)

    def setup_tray(self):
        self.tray = QSystemTrayIcon(self.windowIcon(), self)
        menu = QMenu(self); title = menu.addAction(self.windowIcon(),"MrALW Clip"); title.setEnabled(False)
        self.tray_state = menu.addAction("الاتصال متوقف"); self.tray_state.setEnabled(False)
        self.tray_auto = menu.addAction("النقل التلقائي"); self.tray_auto.setEnabled(False)
        self.tray_last = menu.addAction("آخر وصول: —"); self.tray_last.setEnabled(False)
        self.tray_icons=[(self.tray_state,"phone"),(self.tray_auto,"bolt"),(self.tray_last,"clock")]
        def action(text,callback,symbol):
            item=menu.addAction(text,callback); self.tray_icons.append((item,symbol)); return item
        menu.addSeparator(); action("فتح MrALW Clip",self.restore_window,"open")
        self.tray_pause=action("إيقاف الالتقاط مؤقتًا",self.toggle_pause,"pause")
        action("بدء / إيقاف الاتصال",self.toggle_server,"wifi")
        action("ربط جهاز",lambda:(self.restore_window(),self.navigate(3)),"plus")
        menu.addSeparator(); action("خروج كامل",self.quit,"close")
        self.tray_menu = menu
        self.tray.setContextMenu(self.tray_menu)
        self.tray.activated.connect(lambda reason: self.restore_window() if reason in (
            QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick) else None)
        if QSystemTrayIcon.isSystemTrayAvailable() and not self.preview_mode: self.tray.show()

    def notify(self, text):
        if not self.preview_mode and self.preferences["notifications"] and self.tray.isVisible() and QSystemTrayIcon.supportsMessages():
            self.tray.showMessage("MrALW Clip", text, QSystemTrayIcon.MessageIcon.Information, 2500)

    def restore_window(self):
        # Native hiding can leave QWidget's visibility flag out of sync. Reset
        # it before showNormal so re-launch actually shows the existing HWND.
        if self.shutting_down:
            return
        self.trace("restore")
        if self.isVisible() and not self.isMinimized() and native_hidden(self):
            self.hide()
        if self.isMinimized():
            self.showNormal()
        elif not self.isVisible():
            self.show()
        self.raise_()
        self.activateWindow()

    def closeEvent(self, event):
        # QApplication.quit() sends Close events too. Explicit exit must bypass
        # the user preference, or Qt cancels quitting after the tray is hidden.
        if self.shutting_down: event.accept(); return
        self.trace("close-request")
        if self.preferences["close_action"] == "quit": self.quit(); event.accept(); return
        event.ignore()
        if self.preferences["close_action"] == "tray" and self.tray.isVisible():
            self.hide()
            if not self.preferences["background_hint_seen"]:
                self.notify("يستمر النقل في الخلفية. افتح البرنامج أو اختر خروج كامل من الأيقونة بجانب الساعة.")
                self.preferences["background_hint_seen"] = True; self.persist_preferences()
        else: self.showMinimized()

    def persist_preferences(self):
        if self.preview_mode: return True
        try: settings.save(self.preferences); return True
        except OSError:
            self.status.setText("تعمل التغييرات لهذه الجلسة؛ تعذّر حفظها للمرة القادمة."); return False

    def quick_preference(self, key, value):
        self.preferences[key] = value
        self.apply_capture_policy()
        control = self.preference_widgets[key]; control.blockSignals(True); control.setChecked(value); control.blockSignals(False)
        saved = self.persist_preferences(); self.refresh()
        if saved: self.status.setText("تم تحديث التحكم السريع.")

    def save_device_name(self):
        self.preferences["device_name"] = self.device_alias.text().strip() or "iPhone"
        self.device_alias.setText(self.preferences["device_name"]); self.persist_preferences(); self.rebuild_history(); self.refresh()

    def refresh_startup(self):
        if self.preview_mode or os.name != "nt":
            return
        try:
            entry = settings.read_startup()
        except OSError:
            self.startup_status.setText("تعذّر قراءة تسجيل بدء التشغيل من Windows.")
            return
        registered = entry is not None
        if self.auto_start.isChecked() == self.preferences["auto_start"]:
            self.auto_start.setChecked(registered)
            self.preferences["auto_start"] = registered
        if not registered:
            message = "غير مسجّل في بدء التشغيل."
        elif entry[0] != settings.startup_command():
            message = "مسجّل بمسار مختلف. احفظ الإعدادات لتحديث المسار."
        else:
            message = "مسجّل باسم MrALWClip. يمكنك تمكينه أو تعطيله من إدارة المهام."
        self.startup_status.setText(message)

    def open_startup_apps(self):
        if not QDesktopServices.openUrl(QUrl("ms-settings:startupapps")):
            self.settings_note.setText("افتح إدارة المهام ثم بدء التشغيل للعثور على MrALWClip.")

    def save_preferences(self):
        new = self.preferences.copy()
        for key, control in self.preference_widgets.items():
            new[key] = control.currentData() if isinstance(control, QComboBox) else control.isChecked()
        new["host"] = self.host.currentText().strip(); new = settings.validate(new)
        try:
            if not self.preview_mode:
                settings.save_with_startup(new)
        except settings.StartupRestoreError:
            self.refresh_startup()
            self.settings_note.setText("تعذّر الحفظ واستعادة التسجيل السابق. راجع بدء التشغيل في Windows.")
            return
        except OSError:
            self.settings_note.setText("تعذّر الحفظ؛ تحقق من صلاحيات مستخدم Windows."); return
        self.preferences = new
        self.refresh_startup()
        self.apply_capture_policy()
        self.store.configure(new["ttl"], new["capacity"])
        for control, checked in ((self.quick_auto, not new["manual_send"]), (self.quick_monitor, new["monitor_clipboard"]), (self.quick_notify, new["notifications"])):
            control.blockSignals(True); control.setChecked(checked); control.blockSignals(False)
        self.apply_theme(); self.refresh(); self.settings_note.setText("حُفظت الإعدادات. عنوان الشبكة الجديد يُستخدم عند بدء الاتصال التالي.")

    def toggle_server(self):
        if self.server or self.start_pending: self.stop()
        else: self.start()

    def start(self):
        self.auto_start_timer.stop()
        if self.preview_mode or self.shutting_down or self.start_pending: return
        host = self.host.currentText().strip()
        if not private_ipv4(host):
            self.report_start_failure(INVALID_HOST)
            self.navigate(3); self.host.setFocus(); return
        self.stop(); epoch = self.epoch; self.start_pending = True; identity = self.identity
        self.trace("network-start")
        self.status.setText("جاري بدء الاتصال المحلي…"); self.refresh()
        def create(): return ClipServer(identity, self.store, host)
        future = self.network_executor.submit(create)
        def completed(f):
            try: server, error = f.result(), None
            except Exception as exc:
                server, error = None, classify_start_failure(exc)
            with self.server_lifecycle:
                stale = self.shutting_down or epoch != self.epoch
                if not stale: self.pending_server = server
            if stale:
                if server: server.stop()
                return
            try: self.bridge.started.emit((epoch, server, error, host))
            except RuntimeError:
                if server: server.stop()
        future.add_done_callback(completed)

    def report_start_failure(self, error):
        self.start_failure = error
        self.reveal_pairing = False
        self.trace(error.event)
        self.status.setText(error.message)
        self.host_error.setText(error.message)
        self.refresh()

    @Slot(object)
    def server_started(self, result):
        epoch, server, error, host = result
        with self.server_lifecycle:
            owned = self.pending_server is server
            if owned: self.pending_server = None
        if epoch != self.epoch or self.shutting_down:
            # If ownership was already taken by stop(), its queued disposal
            # must not run a second time after a replacement server starts.
            if server and owned and not self.shutting_down: self.network_executor.submit(server.stop)
            return
        self.start_pending = False
        if error:
            self.report_start_failure(error)
            return
        self.server = server; self.allow_capture = True; self.preferences["host"] = host
        self.trace("network-ready")
        self.persist_preferences(); self.status.setText("جاهز لصورة جديدة. الربط محفوظ؛ امسح QR عند أول استخدام.")
        self.host_error.setText("عنوان محلي صالح؛ الاتصال يعمل.")
        self.show_qr.setChecked(self.reveal_pairing); self.reveal_pairing = False; self.display_qr(); self.refresh()

    def start_pairing(self):
        if self.server:
            self.show_qr.setChecked(True); self.display_qr()
        elif not self.start_pending:
            self.start(); self.reveal_pairing = self.start_pending

    def stop(self):
        self.auto_start_timer.stop()
        self.start_failure = None
        self.host_error.setText("اختر عنوان IPv4 المحلي للكمبيوتر لبدء الاتصال.")
        with self.server_lifecycle:
            self.allow_capture = False; self.epoch += 1; self.start_pending = False
            server, self.server = self.server, None
            pending, self.pending_server = self.pending_server, None
        if server: self.network_executor.submit(server.stop)
        if pending and pending is not server: self.network_executor.submit(pending.stop)
        self.clear_images(); self.show_qr.setChecked(False); self.display_qr()

    def toggle_pause(self):
        if not self.server: return
        self.paused = not self.paused; self.clear_images()
        self.status.setText("الالتقاط متوقف مؤقتًا؛ مُسحت الصور المؤقتة." if self.paused else "جاهز لصورة جديدة")

    def clear_images(self):
        self.captures.cancel()
        self.transfer_path.reset_receipt()
        self.store.clear()
        self.selected = ""
        self.refresh()

    def confirm_clear(self):
        if self.records and QMessageBox.question(self, "مسح السجل المؤقت", "مسح صور الجلسة من ذاكرة الكمبيوتر؟ لا يُحذف ما حفظته على الهاتف أو القرص.") == QMessageBox.StandardButton.Yes:
            self.clear_images(); self.status.setText("مُسح السجل المؤقت.")

    @property
    def capture_busy(self):
        return self.captures.running is not None

    def apply_capture_policy(self):
        if self.preferences["manual_send"] or not self.preferences["monitor_clipboard"]:
            self.captures.cancel(automatic_only=True)
            if self.captures.cancelled:
                self.status.setText("أُلغي الالتقاط التلقائي الجاري.")

    def clipboard_changed(self, force=False):
        if not self.allow_capture or not self.server or self.paused or self.shutting_down:
            return
        if not force and (self.suppress_clipboard or self.preferences["manual_send"]
                          or not self.preferences["monitor_clipboard"]):
            return
        mime = self.clipboard.mimeData()
        if mime is None or not mime.hasImage():
            if force:
                self.status.setText("لا توجد صورة في الحافظة؛ التقط أو انسخ صورة أولًا.")
            return
        image = self.clipboard.image()
        if image.isNull():
            return
        sequence = clipboard_sequence() if QApplication.platformName() == "windows" else 0
        if not force and ((sequence and sequence == self.own_clipboard_sequence)
                          or (not sequence and image.cacheKey() == self.own_clipboard_key)):
            return
        if image.width() * image.height() > MAX_PIXELS:
            self.status.setText("الصورة تتجاوز ١٦ مليون بكسل")
            return
        outcome = self.captures.enqueue(image, bool(force), sequence)
        if outcome == "start":
            self.start_capture()
        elif outcome == "queued":
            self.status.setText("الصورة في انتظار التجهيز…")
        elif outcome == "full":
            self.status.setText("يوجد طلب يدوي في الانتظار. أعد المحاولة بعد اكتماله.")

    def start_capture(self):
        request = self.captures.running
        self.status.setText("جاري تجهيز الصورة…")
        future = self.executor.submit(prepare_capture, request, encode_image)

        def completed(f):
            try:
                payload, digest = f.result()
            except Exception:
                payload = digest = None
            if not self.shutting_down:
                try:
                    self.bridge.captured.emit((request, payload, digest))
                except RuntimeError:
                    pass  # Window was destroyed while the worker was finishing.
        future.add_done_callback(completed)

    def register_image(self, iid, png):
        # Synthetic fixtures and records inserted directly into the store.
        self.register_previews(iid, len(png), prepare_previews(QImage.fromData(png)))

    def register_previews(self, iid, size, images):
        preview, thumb = images
        self.record_order += 1
        self.records[iid] = {
            "name": "لقطة " + str(self.record_order).zfill(2),
            "time": datetime.now().strftime("%H:%M:%S"),
            "bytes": size, "order": self.record_order,
            "preview": QPixmap.fromImage(preview), "thumb": QPixmap.fromImage(thumb),
            "stage": "pending", "acknowledged": False,
        }

    @Slot(object)
    def capture_finished(self, result):
        request, payload, digest = result
        if request is None or request is not self.captures.running:
            return
        cancelled = self.captures.cancelled
        accepted = self.captures.complete(request, digest)
        if self.allow_capture and not self.paused and not self.shutting_down and not cancelled:
            if not payload:
                self.status.setText("تعذّر تجهيز الصورة؛ الحد ٨ MiB و١٦ مليون بكسل.")
            elif accepted:
                prepared, images = payload
                self.selected = self.store.publish(prepared)
                self.register_previews(self.selected, prepared.size, images)
                self.session_captures += 1
                self.status.setText("الصورة جاهزة؛ ننتظر إقرار وصول الهاتف.")
                self.refresh(new_image=True)
            else:
                self.status.setText("تجاهلنا إشعارًا مكررًا للصورة نفسها.")
        if self.captures.running and not self.shutting_down:
            self.start_capture()

    def image_bytes(self):
        if not self.action_selection_available():
            return None
        return self.image_bytes_for(self.selected)

    def image_bytes_for(self, iid):
        item = self.store.fetch(iid)
        if item["type"] != "image":
            self.status.setText("الصورة لم تعد متاحة؛ ربما انتهت صلاحيتها.")
            self.refresh()
            return None
        return base64.b64decode(item["png"])

    def action_selection_available(self):
        if self.stack.currentIndex()==1:
            entry=self.history_list.currentItem()
            if entry is None or entry.data(Qt.ItemDataRole.UserRole)!=self.selected:
                self.status.setText("اختر صورة من نتائج السجل أولًا."); return False
        return True

    def copy_selected(self):
        png = self.image_bytes()
        if png is None: return
        self.suppress_clipboard = True
        try:
            self.clipboard.setImage(QImage.fromData(png, "PNG")); self.own_clipboard_key = self.clipboard.image().cacheKey()
            self.own_clipboard_sequence = clipboard_sequence() if QApplication.platformName() == "windows" else 0
        finally: self.suppress_clipboard = False
        self.status.setText("نُسخت الصورة إلى حافظة الكمبيوتر.")

    def export_selected(self, path, *, target=None):
        png = self.image_bytes() if target is None else self.image_bytes_for(target)
        if png is None: return False
        try: Path(path).write_bytes(png)
        except OSError:
            self.status.setText("تعذّر حفظ الصورة في هذا المكان."); return False
        self.status.setText("حُفظت نسخة PNG على القرص باختيارك."); return True

    def save_selected(self):
        if not self.action_selection_available(): return
        if self.store.fetch(self.selected)["type"] != "image": self.image_bytes(); return
        target = self.selected
        path, _ = QFileDialog.getSaveFileName(self, "حفظ الصورة", "MrALW-Clip-" + datetime.now().strftime("%Y%m%d-%H%M%S") + ".png", "PNG (*.png)")
        if path: self.export_selected(path, target=target)

    def open_selected(self):
        png = self.image_bytes()
        if png is None: return
        if self.viewer is not None: self.viewer.close()
        dialog = QDialog(self); dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.viewer = dialog; self.viewer_id = self.selected
        dialog.destroyed.connect(lambda: self.viewer_closed(dialog))
        dialog.setWindowTitle("MrALW Clip · معاينة الصورة"); dialog.resize(1000, 750)
        layout = QVBoxLayout(dialog); controls = QHBoxLayout()
        pix = QPixmap(); pix.loadFromData(png); image = QLabel(); image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        scroll = QScrollArea(); scroll.setWidget(image); scroll.setAlignment(Qt.AlignmentFlag.AlignCenter)
        scale = [1.0]
        def zoom(factor=None):
            scale[0] = min(4, max(.05, scale[0] * factor)) if factor else min(1, (scroll.viewport().width()-20)/max(1,pix.width()), (scroll.viewport().height()-20)/max(1,pix.height()))
            image.setPixmap(pix.scaled(max(1,int(pix.width()*scale[0])),max(1,int(pix.height()*scale[0])),Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation)); image.adjustSize()
        for name, action in [("ملاءمة", lambda: zoom()), ("100%", lambda: (scale.__setitem__(0,1),zoom(1))), ("تكبير", lambda: zoom(1.25)), ("تصغير", lambda: zoom(.8))]:
            # Dialog-owned buttons avoid retaining a viewer in the main UI registry.
            from design import MotionButton
            b=MotionButton(name,self); b.clicked.connect(action); controls.addWidget(b)
        info = QLabel(f"{pix.width()} × {pix.height()} px"); controls.addWidget(info); layout.addLayout(controls); layout.addWidget(scroll,1)
        dialog.show(); QTimer.singleShot(0, dialog, zoom)

    def viewer_closed(self, dialog):
        if self.viewer is dialog: self.viewer = None; self.viewer_id = ""

    def delete_selected(self):
        if not self.action_selection_available(): return
        target = self.selected
        if self.store.fetch(target)["type"] != "image": return
        if QMessageBox.question(self, "حذف من السجل المؤقت", "حذف الصورة المحددة من ذاكرة الكمبيوتر؟ لا تُحذف النسخ المحفوظة على الهاتف أو القرص.") == QMessageBox.StandardButton.Yes:
            removed = self.store.remove(target)
            self.refresh()
            self.status.setText("حُذفت الصورة من السجل المؤقت." if removed else "الصورة لم تعد متاحة.")

    def resend_selected(self):
        if not self.action_selection_available(): return
        if not self.server or self.paused:
            self.status.setText("ابدأ الاتصال واستأنف الالتقاط قبل إعادة الإرسال."); return
        old = self.selected; record = self.records.get(old); iid = self.store.republish(old)
        if not iid or not record: self.refresh(); self.status.setText("لم تعد الصورة متاحة لإعادة الإرسال."); return
        self.record_order += 1
        self.records[iid] = {**record, "name": record["name"].split(" · إعادة",1)[0] + " · إعادة", "order": self.record_order, "stage": "pending", "acknowledged": False}
        self.selected = iid; self.refresh(new_image=True); self.status.setText("أُعيد تجهيز الصورة للإرسال بصلاحيتها الأصلية.")

    def display_qr(self, *_):
        if not self.server or not self.identity:
            self.qr.clear(); self.qr.setText("الرمز مخفي"); self.pin.setText("ابدأ الاتصال لعرض البصمة"); return
        pin = "بصمة الربط: " + fingerprint(self.identity)[:16]; self.pin.setText(pin); self.identity_label.setText(pin)
        if not self.show_qr.isChecked(): self.qr.clear(); self.qr.setText("الرمز مخفي"); return
        key = (fingerprint(self.identity), self.server.listener.getsockname()[0])
        if key != self.qr_key:
            code=qrcode.make(pairing_text(self.identity,key[1])).convert("RGB")
            with io.BytesIO() as buf:
                code.save(buf,format="PNG"); self.qr_source=QPixmap(); self.qr_source.loadFromData(buf.getvalue())
            self.qr_key=key
        size=min(340,max(220,self.pair_form.width()-60)); self.qr.setPixmap(self.qr_source.scaled(size,size,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.FastTransformation))

    def revoke(self):
        if self.preview_mode: return
        if QMessageBox.question(self,"إبطال الربط","سيُفصل جميع الأجهزة التي تستخدم الرمز، وتحتاج مسح رمز جديد. المتابعة؟") == QMessageBox.StandardButton.Yes:
            self.stop()
            try: self.identity=load_identity(reset=True)
            except Exception: self.status.setText("تعذّر تجديد هوية الربط؛ تحقق من صلاحيات المستخدم."); return
            self.navigate(3); self.start_pairing()

    def select_history(self, current, previous=None):
        if current:
            self.selected = current.data(Qt.ItemDataRole.UserRole)
            # Keep both real lists synchronized without rebuilding them on selection.
            for target in (self.history,self.history_list):
                target.blockSignals(True)
                for n in range(target.count()):
                    entry=target.item(n)
                    if entry.data(Qt.ItemDataRole.UserRole)==self.selected: target.setCurrentItem(entry); break
                target.blockSignals(False)
            # History actions depend on the selected row in the gallery.
            # Render once both lists agree, including clicks on recent shots.
            self.render_selected()

    @Slot()
    def refresh_tick(self):
        # Do not clear canvases, touch the tray or re-layout idle controls twice
        # per second. Still poll live receipts, expiration and peer changes.
        if self.shutting_down:
            return
        if not self.last_ids and not self.store.history()["items"]:
            peers = self.server.status()["connections"] if self.server else 0
            if peers == self.last_connections:
                return
        self.refresh()

    def refresh(self, new_image=False):
        if self.shutting_down: return
        self.store.expire(); items=self.store.history()["items"]; ids=[item["id"] for item in items]
        if self.transfer_path.receipt_id and self.transfer_path.receipt_id not in ids:
            self.transfer_path.reset_receipt()
        if self.viewer is not None and self.viewer_id not in ids: self.viewer.close()
        changed=ids != self.last_ids
        self.records={iid:record for iid,record in self.records.items() if iid in ids}
        for iid in ids:
            if iid not in self.records:
                item=self.store.fetch(iid)
                if item["type"]=="image": self.register_image(iid,base64.b64decode(item["png"]))
        if self.selected not in ids: self.selected=ids[0] if ids else ""
        state=self.server.status() if self.server else {}
        for iid,record in self.records.items():
            receipt=self.server.status(iid) if self.server else {}
            stage="copied" if receipt.get("copied") else "received" if receipt.get("received") else "pending"
            if record["stage"]!=stage: record["stage"]=stage; changed=True
            if stage!="pending" and not record["acknowledged"]:
                record["acknowledged"]=True; self.session_deliveries+=1; self.last_success=datetime.now().strftime("%H:%M:%S")
                self.transfer_path.receipt(record["thumb"], iid); self.notify("وصلت الصورة إلى الهاتف.")
        if state.get("connections",0)==0:
            self.transfer_path.success=False
        if changed: self.rebuild_history(); self.last_ids=ids
        self.last_connections = state.get("connections", 0)
        self.refresh_presentation(state); self.render_selected(new_image)

    def diagnose(self):
        if self.start_pending:
            text = "جاري تجهيز الاتصال المحلي."
        elif not self.server:
            text = self.start_failure.message if self.start_failure else "الاتصال متوقف. اختر عنوان الشبكة في صفحة الربط وابدأ الاتصال."
        else:
            host,port=self.server.listener.getsockname(); count=self.server.status()["connections"]
            text=f"الخادم يعمل على {host}:{port}\nجلسات مصادقة ناجحة: {count}\n"
            text+="الاتصال بالهاتف مؤكد." if count else "تحقق من نفس الشبكة، صلاحية Local Network وجدار حماية Windows. لا يمكن تحديد سبب المنع بدقة هنا."
        previous = getattr(self.trace, "previous", None)
        if isinstance(previous, str) and previous:
            text += "\n\n" + previous
        QMessageBox.information(self,"حالة الاتصال",text)

    def open_diagnostics(self):
        folder = settings.settings_path().parent
        if not folder.is_dir() or not QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder))):
            self.settings_note.setText("افتح مجلد MrALWClip داخل LocalAppData لعرض سجلات التشغيل.")

    def open_updates(self): QDesktopServices.openUrl(QUrl(BUILD_URL))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self,"adapt_timer"): self.adapt_timer.start()

    def hideEvent(self, event):
        self.trace("hidden")
        if hasattr(self,"page_animation"): self.settle_motion()
        if hasattr(self,"timer"): self.timer.setInterval(1500)
        super().hideEvent(event)

    def showEvent(self, event):
        self.trace("shown")
        super().showEvent(event)
        if hasattr(self,"timer"): self.timer.setInterval(500)
        if hasattr(self,"adapt_timer"): self.adapt_timer.start()

    def changeEvent(self, event):
        super().changeEvent(event)
        if not hasattr(self,"timer"): return
        if event.type()==QEvent.Type.WindowStateChange:
            self.trace("minimized" if self.isMinimized() else "normal")
            if self.isMinimized(): self.settle_motion(); self.timer.setInterval(1500)
            else: self.timer.setInterval(500)
        if event.type()==QEvent.Type.ActivationChange and self.isActiveWindow():
            if self.stack.currentIndex() == 4 and self.settings_stack.currentIndex() == 4:
                self.refresh_startup()
            current=accessibility_preferences()
            if current!=(self.platform_reduce,self.high_contrast,self.platform_solid):
                self.platform_reduce,self.high_contrast,self.platform_solid=current
                self.system_palette=QApplication.palette(); self.apply_theme()

    def quit(self):
        self.trace("quit-request")
        self.shutdown()
        QApplication.instance().quit()

    def shutdown(self):
        """Idempotent cleanup for explicit exit and Windows/Qt session exit."""
        if self.shutting_down: return
        self.trace("shutdown")
        self.shutting_down=True; self.timer.stop(); self.adapt_timer.stop(); self.stop(); self.settle_motion(); self.tray.hide()
        if self.viewer is not None: self.viewer.close()
        self.clipboard.dataChanged.disconnect(self.clipboard_changed)
        QApplication.instance().focusChanged.disconnect(self.focus_changed)
        self.executor.shutdown(wait=False,cancel_futures=True)
        # A queued stop must run, including a server returned by an in-flight start.
        self.network_executor.shutdown(wait=False,cancel_futures=False)


def smoke_window(app, window):
    from visual_assets import ASSETS,phone_pixmap,laptop_pixmap,renderer
    assert phone_pixmap().hasAlphaChannel() and laptop_pixmap().hasAlphaChannel()
    assert len(list((ASSETS/"icons").glob("*.svg")))==34
    for path in (ASSETS/"icons").glob("*.svg"): assert renderer(path.stem,window.tokens["text"]).isValid()
    app.processEvents()
    assert window.preferences["close_action"] == "tray"
    window.tray.show(); window.close(); app.processEvents(); assert not window.isVisible()
    window.restore_window(); app.processEvents()
    window.preferences["close_action"] = "minimize"
    window.close(); app.processEvents(); assert window.isMinimized()
    window.restore_window(); app.processEvents(); assert window.isVisible()
    window.preferences["close_action"] = "quit"
    window.close(); app.processEvents()
    assert not window.timer.isActive() and not window.tray.isVisible() and window.server is None

if __name__ == "__main__":
    from launcher import main
    sys.exit(main())
