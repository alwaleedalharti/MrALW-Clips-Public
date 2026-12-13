"""Real Qt interaction/TLS checks and reproducible, explicitly labeled UI fixtures.

No preview state or synthetic screenshot is loaded by the production app.
Run: QT_QPA_PLATFORM=offscreen python windows/verify_ui.py --output build/previews
"""
import argparse
import base64
import hashlib
import io
import json
import socket
import ssl
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from PySide6.QtCore import Qt, QAbstractAnimation, QPoint, QSize
from PySide6.QtGui import QColor, QFont, QFontMetrics, QImage, QPainter, QLinearGradient, QPen, QPainterPath
from PySide6.QtWidgets import QApplication, QDialog, QLabel, QLineEdit, QMessageBox
from PySide6.QtTest import QTest
from app import Window, encode_image
from core import ClipServer, ImageStore, MAX_FRAME, create_identity, fingerprint, read_frame, send_frame, pairing_text
from design import COLORS
import settings

APP=None

def wait_until(predicate, timeout=3000):
    end=time.monotonic()+timeout/1000
    while not predicate() and time.monotonic()<end: QTest.qWait(10)
    assert predicate(), 'Timed out waiting for a real Qt/network state'


def screenshot_image(number=0):
    """Original vector landscape, explicitly test-only; never loaded by app.py."""
    image=QImage(960,540,QImage.Format.Format_RGB32)
    p=QPainter(image); p.setRenderHint(QPainter.RenderHint.Antialiasing)
    palettes=(('#182D56','#E99BA4','#FFCD9E'),('#0C2344','#397B9C','#8CBCC5'),('#152E35','#638A70','#C2CA9B'))
    top,middle,bottom=palettes[number%3]
    sky=QLinearGradient(0,0,0,390); sky.setColorAt(0,QColor(top)); sky.setColorAt(.65,QColor(middle)); sky.setColorAt(1,QColor(bottom)); p.fillRect(image.rect(),sky)
    p.setPen(Qt.PenStyle.NoPen); p.setBrush(QColor(bottom)); p.drawEllipse(720,65,72,72)
    ridges=[([(0,305),(100,242),(185,276),(300,165),(368,213),(475,84),(556,189),(620,152),(770,279),(852,220),(960,300)],'#65748C'),
            ([(0,330),(120,300),(220,316),(325,250),(410,279),(486,151),(575,299),(698,225),(784,323),(960,291)],'#253D5C'),
            ([(0,350),(110,317),(240,345),(380,306),(492,325),(620,302),(740,348),(870,298),(960,340)],'#152C44')]
    for points,color in ridges:
        path=QPainterPath(); path.moveTo(*points[0])
        for x,y in points[1:]: path.lineTo(x,y)
        path.lineTo(960,395); path.lineTo(0,395); path.closeSubpath(); p.setBrush(QColor(color)); p.drawPath(path)
    p.setBrush(QColor('#DFD8DE')); path=QPainterPath(); path.moveTo(475,84); path.lineTo(417,159); path.lineTo(460,143); path.lineTo(481,123); path.lineTo(514,162); path.closeSubpath(); p.drawPath(path)
    lake=QLinearGradient(0,370,0,540); lake.setColorAt(0,QColor('#365872')); lake.setColorAt(1,QColor('#0A1E36')); p.fillRect(0,367,960,173,lake)
    for y in range(385,530,12):
        c=QColor(bottom); c.setAlpha(max(8,60-(y-385)//3)); p.setPen(QPen(c,1)); p.drawLine(400-(y-385),y,700+(y-385),y)
    p.setPen(Qt.PenStyle.NoPen); p.setBrush(QColor('#0A1E29'))
    for x,h in ((20,100),(55,76),(94,105),(130,88),(205,70),(832,82),(878,114),(930,94)):
        tree=QPainterPath(); tree.moveTo(x,370-h); tree.lineTo(x-22,374); tree.lineTo(x+22,374); tree.closeSubpath(); p.drawPath(tree)
    p.setPen(QColor('#FFFFFF')); p.setFont(QFont('Segoe UI',10)); p.drawText(24,518,'Original UI test artwork '+str(number+1)+' / no personal data'); p.end(); return image


class DesktopChecks(unittest.TestCase):
    def setUp(self):
        self.w=Window(preview=True,preferences={**settings.DEFAULTS,'auto_connect':False,'capacity':3})
        self.w.timer.stop(); self.w.show(); self.w.activateWindow(); QTest.qWait(60)
        self.peers=[]
    def tearDown(self):
        for peer in self.peers: peer.close()
        self.w.quit(); self.w.network_executor.shutdown(wait=True); self.w.executor.shutdown(wait=True)
        self.w.hide(); self.w.deleteLater(); APP.processEvents()
    def seed(self):
        png,width,height=encode_image(screenshot_image())
        iid=self.w.store.put(png,width,height); self.w.register_image(iid,png); self.w.selected=iid
        self.w.refresh(new_image=True); return iid,png
    def live(self):
        self.w.identity=create_identity()
        self.w.server=ClipServer(self.w.identity,self.w.store,'127.0.0.1',port=0,testing_loopback=True)
        self.w.allow_capture=True; self.w.refresh()
        ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT); ctx.check_hostname=False; ctx.verify_mode=ssl.CERT_NONE
        peer=ctx.wrap_socket(socket.create_connection(('127.0.0.1',self.w.server.port),timeout=3),server_hostname='MrALW Clip')
        assert hashlib.sha256(peer.getpeercert(binary_form=True)).hexdigest()==fingerprint(self.w.identity)
        send_frame(peer,{'type':'hello','v':1,'features':2,'token':self.w.identity['token']})
        assert read_frame(peer)=={'type':'ready','features':2}
        self.peers.append(peer); return peer
    def ack(self,peer,iid,stage='received'):
        send_frame(peer,{'type':'ack','id':iid,'stage':stage}); self.assertEqual(read_frame(peer),{'type':'ok'}); self.w.refresh()
    def test_manual_connection_supersedes_pending_auto_start(self):
        from concurrent.futures import Future
        from types import SimpleNamespace
        w = self.w
        w.preview_mode = False
        w.host.setCurrentText('192.168.1.20')
        server = SimpleNamespace(listener=SimpleNamespace(getsockname=lambda: ('192.168.1.20', 45831)),
                                 status=lambda *a: {}, stop=lambda: None)
        ready = Future()
        ready.set_result(server)
        with patch.object(w.network_executor, 'submit', return_value=ready) as submit, \
                patch.object(w, 'persist_preferences', return_value=True):
            w.auto_start_timer.start(30)
            QTest.mouseClick(w.start_button, Qt.MouseButton.LeftButton)
            self.assertTrue(w.start_pending)  # No nested UI callback when already complete.
            self.assertFalse(w.auto_start_timer.isActive())
            QTest.qWait(130)
            self.assertIs(w.server, server)
            self.assertEqual(submit.call_count, 1)

    def test_host_refresh_preserves_input_and_never_calls_dns(self):
        self.w.host.setCurrentText('192.168.1.25')
        with patch('socket.gethostbyname_ex', side_effect=AssertionError('blocking DNS')):
            self.w.populate_hosts()
        self.assertEqual(self.w.host.currentText(), '192.168.1.25')

    def test_restore_visible_window_never_hides_or_rebuilds_it(self):
        with patch.object(self.w, 'hide', wraps=self.w.hide) as hide:
            for _ in range(5):
                self.w.restore_window()
            self.assertEqual(hide.call_count, 0)
        self.assertTrue(self.w.isVisible())

    def test_latin_and_arabic_glyphs_exist_in_real_ui_font(self):
        metrics=QFontMetrics(self.w.page_title.font())
        for letter in 'MrALWمرحبا': self.assertTrue(metrics.inFontUcs4(ord(letter)), 'Missing UI glyph: '+letter)
        self.assertGreater(metrics.horizontalAdvance('MrALW Clip'),0)

    def test_real_receipt_drives_motion_and_is_counted_only_once(self):
        # Hosted Windows sessions commonly disable client-area animations.
        # This explicitly exercises the enabled app branch; the platform
        # override is verified separately, without changing Windows settings.
        self.w.platform_reduce=False; self.w.high_contrast=False
        wait_until(lambda: self.w.transfer_path.isVisible() and not self.w.adapt_timer.isActive())
        peer=self.live(); iid,png=self.seed()
        self.assertEqual(self.w.session_deliveries,0); self.assertFalse(self.w.transfer_path.success)
        send_frame(peer,{'type':'fetch','id':iid}); self.assertEqual(base64.b64decode(read_frame(peer,MAX_FRAME)['png']),png)
        self.ack(peer,iid); self.assertEqual(self.w.session_deliveries,1); self.assertTrue(self.w.transfer_path.success)
        self.assertEqual(self.w.transfer_path.animation.state(),QAbstractAnimation.State.Running)
        self.ack(peer,iid,'copied'); self.assertEqual(self.w.session_deliveries,1)
        self.assertIn('نُسخت',self.w.image_stage.text())
    def test_copy_does_not_recapture_and_manual_works_when_monitoring_off(self):
        self.live(); self.w.preferences['monitor_clipboard']=False
        self.w.clipboard.setImage(screenshot_image()); QTest.qWait(50); self.assertEqual(self.w.session_captures,0)
        self.w.clipboard_changed(force=True); wait_until(lambda:not self.w.capture_busy)
        self.assertEqual(self.w.session_captures,1)
        self.w.preferences['monitor_clipboard']=True; self.w.copy_selected(); QTest.qWait(50)
        self.assertEqual(self.w.session_captures,1); self.assertFalse(self.w.clipboard.image().isNull())
    def test_pending_encoding_is_discarded_after_pause(self):
        self.live(); png,width,height=encode_image(screenshot_image()); epoch=self.w.epoch
        self.w.toggle_pause(); self.w.capture_finished((epoch,(png,width,height),None))
        self.assertEqual(self.w.store.history()['items'],[]); self.assertEqual(self.w.session_captures,0)
    def test_save_and_viewer_use_original_png(self):
        _,png=self.seed()
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'export.png'; self.assertTrue(self.w.export_selected(p)); self.assertEqual(p.read_bytes(),png)
        self.w.open_selected(); APP.processEvents(); dialogs=self.w.findChildren(QDialog)
        self.assertEqual(len(dialogs),1); labels=dialogs[0].findChildren(QLabel)
        self.assertTrue(any('960' in label.text() for label in labels)); dialogs[0].close()
    def test_viewer_cannot_outlive_or_switch_its_original_image(self):
        original,_=self.seed(); self.w.open_selected(); APP.processEvents(); viewer=self.w.viewer
        self.seed(); self.assertEqual(self.w.viewer_id,original); self.assertTrue(viewer.isVisible())
        self.w.store.remove(original); self.w.refresh(); self.assertFalse(viewer.isVisible())
        self.w.open_selected(); APP.processEvents()
        self.assertEqual(sum(d.isVisible() for d in self.w.findChildren(QDialog)),1)
    def test_resend_reaches_legacy_get_and_modern_fetch_with_original_ttl(self):
        peer=self.live(); old,png=self.seed(); before=self.w.store.fetch(old)['remaining']
        self.w.resend_selected(); new=self.w.selected; self.assertNotEqual(old,new)
        self.assertLessEqual(self.w.store.fetch(new)['remaining'],before)
        send_frame(peer,{'type':'fetch','id':new}); self.assertEqual(base64.b64decode(read_frame(peer,MAX_FRAME)['png']),png)
        self.ack(peer,new); self.assertEqual(self.w.session_deliveries,1)
        ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT); ctx.check_hostname=False; ctx.verify_mode=ssl.CERT_NONE
        legacy=ctx.wrap_socket(socket.create_connection(('127.0.0.1',self.w.server.port),timeout=3),server_hostname='MrALW Clip'); self.peers.append(legacy)
        send_frame(legacy,{'type':'hello','v':1,'token':self.w.identity['token']}); self.assertEqual(read_frame(legacy),{'type':'ready'})
        send_frame(legacy,{'type':'get','since':old}); self.assertEqual(read_frame(legacy,MAX_FRAME)['id'],new)
    def test_reduced_motion_hidden_window_and_navigation_interruptions(self):
        self.live(); iid,_=self.seed(); self.w.preferences['reduce_motion']=True; self.w.apply_theme()
        self.w.transfer_path.receipt(self.w.records[iid]['thumb']); self.w.navigate(1); self.w.navigate(2)
        self.assertEqual(self.w.page_animation.state(),QAbstractAnimation.State.Stopped)
        self.assertEqual(self.w.transfer_path.animation.state(),QAbstractAnimation.State.Stopped)
        self.assertEqual(self.w.stack.currentIndex(),2); self.assertEqual(self.w.fade_effect.opacity(),1)
        self.w.preferences['reduce_motion']=False; self.w.navigate(0); self.w.transfer_path.receipt(self.w.records[iid]['thumb'])
        self.w.hide(); self.assertEqual(self.w.timer.interval(),1500)
        self.assertEqual(self.w.transfer_path.animation.state(),QAbstractAnimation.State.Stopped)
        self.w.refresh(); self.assertEqual(self.w.selected,iid)
    def test_native_toggle_mouse_keyboard_and_settings_persistence(self):
        w=self.w; self.w.pages[0].ensureWidgetVisible(w.quick_auto); APP.processEvents()
        QTest.mouseClick(w.quick_auto,Qt.MouseButton.LeftButton,pos=QPoint(45,16))
        self.assertTrue(w.preferences['manual_send']); self.assertTrue(w.manual.isChecked())
        w.quick_auto.setFocus(); QTest.keyClick(w.quick_auto,Qt.Key.Key_Space); self.assertFalse(w.preferences['manual_send'])
        w.theme.setCurrentIndex(w.theme.findData('light')); w.capacity.setCurrentIndex(w.capacity.findData(5)); w.save_preferences()
        self.assertEqual(w.preferences['theme'],'light'); self.assertEqual(w.store.capacity,5)
        self.assertEqual(w.tokens['text'],COLORS['light']['text'])
    def test_history_search_filter_sort_and_delete_are_real(self):
        self.live(); first,_=self.seed(); second,_=self.seed(); self.w.records[first]['name']='First'
        self.w.rebuild_history(); self.w.search.setText('First'); self.assertEqual(self.w.history_list.count(),1)
        self.w.filter.setCurrentIndex(self.w.filter.findData('received')); self.assertEqual(self.w.history_list.count(),0)
        self.assertFalse(self.w.history_open.isEnabled()); self.assertFalse(self.w.history_resend.isEnabled())
        self.w.navigate(1); self.assertIsNone(self.w.image_bytes()); self.w.navigate(0)
        self.w.search.clear(); self.w.filter.setCurrentIndex(0); self.w.sort.setCurrentIndex(self.w.sort.findData('old'))
        self.assertEqual(self.w.history_list.item(0).data(Qt.ItemDataRole.UserRole),first)
        self.assertEqual(self.w.history.item(0).data(Qt.ItemDataRole.UserRole),second)
        self.w.view.setCurrentIndex(self.w.view.findData('list')); self.assertEqual(self.w.history_list.count(),2)
        self.w.selected=second
        with patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.Yes): self.w.delete_selected()
        self.assertEqual(self.w.store.fetch(second),{'type':'empty'}); self.assertEqual(len(self.w.records),1)
    def test_editor_ctrl_c_remains_text_copy_and_navigation_is_keyboard_accessible(self):
        self.seed(); self.w.navigate(1); QTest.qWait(250); self.w.search.setText('search text'); self.w.search.setFocus(); self.w.search.selectAll()
        APP.processEvents(); self.assertFalse(self.w.image_shortcuts[0].isEnabled())
        QTest.keyClick(self.w.search,Qt.Key.Key_C,Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(self.w.clipboard.text(),'search text')
        QTest.keyClick(self.w.search,Qt.Key.Key_4,Qt.KeyboardModifier.AltModifier); APP.processEvents()
        self.assertEqual(self.w.stack.currentIndex(),4)
    def test_small_window_large_text_no_overlap_or_horizontal_scroll(self):
        self.seed(); self.w.resize(820,620); self.w.preferences['text_scale']=130; self.w.apply_theme(); QTest.qWait(80)
        self.assertEqual(self.w.sidebar.width(),76)
        for index,page in enumerate(self.w.pages):
            self.w.navigate(index); QTest.qWait(260)
            self.assertEqual(page.horizontalScrollBar().maximum(),0,'horizontal overflow on page '+str(index))
        self.w.navigate(0); QTest.qWait(260)
        self.assertGreaterEqual(self.w.preview_card.height(),self.w.preview_card.minimumSizeHint().height())
        self.assertTrue(self.w.preview_card.rect().contains(self.w.image_preview.geometry()))
        self.assertGreaterEqual(self.w.image_name.y(),self.w.image_preview.geometry().bottom())
        self.assertGreaterEqual(self.w.page_title.height(),self.w.page_title.fontMetrics().height())
    def test_settings_sections_keep_drafts_and_all_controls_are_reachable(self):
        w=self.w; w.navigate(4); w.preferences['text_scale']=130; w.resize(820,620); w.apply_theme(); QTest.qWait(80)
        for index in range(len(w.settings_cards)):
            w.settings_selector.setCurrentIndex(index); APP.processEvents()
            self.assertEqual(w.settings_stack.currentIndex(),index)
            self.assertEqual(w.pages[4].horizontalScrollBar().maximum(),0)
            for control in w.preference_widgets.values():
                if w.settings_cards[index].isAncestorOf(control):
                    self.assertTrue(control.isVisible()); self.assertTrue(control.accessibleName())
                    w.pages[4].ensureWidgetVisible(control); APP.processEvents()
                    point=control.mapTo(w.pages[4].viewport(),QPoint(0,0))
                    self.assertTrue(w.pages[4].viewport().rect().contains(point), 'setting not reachable')
        w.select_settings(3); w.theme.setCurrentIndex(w.theme.findData('light'))
        w.select_settings(1); w.capacity.setCurrentIndex(w.capacity.findData(5))
        w.select_settings(4); w.close_choice.setCurrentIndex(w.close_choice.findData('minimize'))
        w.save_preferences(); self.assertEqual(w.preferences['theme'],'light'); self.assertEqual(w.preferences['capacity'],5)
        self.assertEqual(w.preferences['close_action'],'minimize'); self.assertEqual(w.theme.currentData(),'light')

    def test_local_device_alias_updates_all_pages_without_touching_pairing(self):
        self.live(); token=self.w.identity['token']; self.seed()
        self.w.device_alias.setText('My local iPhone'); self.w.save_device_name()
        self.w.navigate(2); self.assertEqual(self.w.device_management_name.text(),'My local iPhone')
        self.w.navigate(0); self.assertEqual(self.w.device_name.text(),'My local iPhone')
        self.assertIn('My local iPhone',self.w.image_target.text()); self.assertEqual(self.w.identity['token'],token)

    def test_wide_overview_order_and_recent_list_are_stable(self):
        self.seed(); self.w.resize(1440,1000); self.w.apply_theme(); QTest.qWait(80)
        self.assertGreaterEqual(self.w.recent_card.y(),self.w.preview_card.geometry().bottom())
        self.assertGreater(self.w.right_column.width(),350)
        self.assertGreaterEqual(self.w.image_name.y(),self.w.image_preview.geometry().bottom())
        self.assertEqual(self.w.history.flow(),self.w.history.Flow.TopToBottom)
        self.w.refresh(); self.assertEqual(self.w.history.count(),1)

    def test_high_contrast_and_platform_motion_override_app_settings(self):
        self.seed(); self.w.high_contrast=True; self.w.platform_reduce=True; self.w.apply_theme(); self.w.navigate(1)
        self.assertEqual(self.w.tokens['text'],self.w.system_palette.color(self.w.system_palette.ColorRole.WindowText).name())
        self.assertFalse(self.w.motion_allowed()); self.assertEqual(self.w.fade_effect.opacity(),1)
    def test_gallery_preview_selection_and_filter_are_isolated(self):
        self.live(); first,_=self.seed(); second,_=self.seed(); self.w.navigate(1); QTest.qWait(80)
        entry=next(self.w.history_list.item(n) for n in range(self.w.history_list.count()) if self.w.history_list.item(n).data(Qt.ItemDataRole.UserRole)==first)
        self.w.history_list.setCurrentItem(entry); APP.processEvents()
        self.assertEqual(self.w.selected,first); self.assertFalse(self.w.history_preview.pixmap.isNull())
        self.assertIn('960',self.w.history_metadata.text())
        rect=self.w.history_list.visualItemRect(entry)
        self.assertGreater(rect.height(),self.w.fontMetrics().height()*4+112)
        self.w.filter.setCurrentIndex(self.w.filter.findData('received')); APP.processEvents()
        self.assertTrue(self.w.history_preview.pixmap.isNull()); self.assertFalse(any(b.isEnabled() for b in self.w.history_image_buttons))
        self.assertIsNone(self.w.image_bytes())
        self.w.filter.setCurrentIndex(0); self.w.history_list.setCurrentRow(0)
        with patch.object(QMessageBox,"question",return_value=QMessageBox.StandardButton.Yes): self.w.delete_selected()
        self.w.refresh()
        self.assertEqual(len(self.w.records),1)

    def test_bundled_visual_assets_render_both_themes_with_transparency(self):
        from visual_assets import ASSETS,renderer,phone_pixmap,laptop_pixmap
        for theme in COLORS.values():
            for path in (ASSETS/'icons').glob('*.svg'):
                self.assertTrue(renderer(path.stem,theme['text']).isValid())
        self.assertEqual(len(list((ASSETS/'icons').glob('*.svg'))),34)
        for pix in (phone_pixmap(),laptop_pixmap()):
            self.assertFalse(pix.isNull()); self.assertTrue(pix.hasAlphaChannel())
            image=pix.toImage(); self.assertEqual(image.pixelColor(0,0).alpha(),0)
        self.w.high_contrast=True; self.w.apply_theme(); self.w.navigate(3); APP.processEvents()
        self.assertFalse(self.w.grab().isNull())

    def test_qr_reveal_uses_existing_pairing_payload_and_can_be_hidden(self):
        from types import SimpleNamespace
        import qrcode
        self.w.identity=create_identity()
        self.w.server=SimpleNamespace(listener=SimpleNamespace(getsockname=lambda:('192.168.1.24',45831)),status=lambda *args:{'connections':0},stop=lambda:None)
        self.w.display_qr(); self.assertIsNone(self.w.qr.pixmap()) if self.w.qr.pixmap() is None else self.assertTrue(self.w.qr.pixmap().isNull())
        with patch('app.qrcode.make',wraps=qrcode.make) as make:
            self.w.show_qr.setChecked(True)
            self.assertEqual(make.call_args.args[0],pairing_text(self.w.identity,'192.168.1.24'))
        self.assertFalse(self.w.qr.pixmap().isNull())
        self.w.show_qr.setChecked(False); self.assertTrue(self.w.qr.pixmap().isNull())

    def test_start_failure_and_stale_async_completion_do_not_block_or_attach(self):
        self.w.preview_mode=False; self.w.identity=create_identity(); self.w.host.setCurrentText('127.0.0.1')
        self.w.start(); self.assertFalse(self.w.start_pending); self.assertEqual(self.w.stack.currentIndex(),3)
        self.w.host.setCurrentText('192.168.1.20')
        with patch('app.ClipServer',side_effect=OSError('test bind failure')), patch('settings.save'):
            self.w.start(); wait_until(lambda:not self.w.start_pending)
        self.assertIsNone(self.w.server); self.assertIn('تعذّر',self.w.status.text())
        # A cancelled in-flight start must dispose its server before the queue
        # can create another one; no UI thread wait or stale capture is allowed.
        class Delayed:
            def __init__(self,*args): time.sleep(.1); self.stopped=False
            def stop(self): self.stopped=True
        made=[]
        def create(*args): server=Delayed(); made.append(server); return server
        with patch('app.ClipServer',side_effect=create):
            self.w.start(); self.w.stop(); wait_until(lambda:bool(made) and made[0].stopped)
        self.assertIsNone(self.w.server); self.assertFalse(self.w.allow_capture)
        # A created server waiting for GUI handoff is disposed exactly once.
        class Created:
            def __init__(self): self.stops=0
            def stop(self): self.stops+=1
        created=Created(); epoch=self.w.epoch; self.w.pending_server=created
        self.w.stop(); self.w.server_started((epoch,created,None,'192.168.1.20'))
        wait_until(lambda:created.stops==1); self.assertIsNone(self.w.server)


def contrast(a,b):
    def light(color):
        c=QColor(color); rgb=[c.redF(),c.greenF(),c.blueF()]
        rgb=[v/12.92 if v<=.04045 else ((v+.055)/1.055)**2.4 for v in rgb]
        return sum(v*k for v,k in zip(rgb,(.2126,.7152,.0722)))
    x,y=sorted((light(a),light(b))); return (y+.05)/(x+.05)


def previews(output):
    output.mkdir(parents=True,exist_ok=True)
    w=Window(preview=True,preferences={**settings.DEFAULTS,'auto_connect':False,'capacity':3,'reduce_motion':True,'device_name':'iPhone · MrALW'})
    w.timer.stop(); w.show(); QTest.qWait(60)
    for filename,title in (("forest-path.jpg","مسار الغابة"),("ocean-island.jpg","جزيرة المحيط"),("alpine-sunset.jpg","غروب الجبل")):
        image=QImage(str(Path(__file__).parent/"fixtures"/filename)); assert not image.isNull()
        png,width,height=encode_image(image); iid=w.store.put(png,width,height); w.register_image(iid,png); w.records[iid]["name"]=title; w.selected=iid; w.session_captures+=1
    w.identity=create_identity(); w.server=ClipServer(w.identity,w.store,'127.0.0.1',port=0,testing_loopback=True)
    ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT); ctx.check_hostname=False; ctx.verify_mode=ssl.CERT_NONE
    peer=ctx.wrap_socket(socket.create_connection(('127.0.0.1',w.server.port),timeout=3),server_hostname='MrALW Clip')
    send_frame(peer,{'type':'hello','v':1,'features':2,'token':w.identity['token']}); assert read_frame(peer)=={'type':'ready','features':2}
    for iid in list(w.records):
        send_frame(peer,{'type':'fetch','id':iid}); assert read_frame(peer,MAX_FRAME)['type']=='image'
        send_frame(peer,{'type':'ack','id':iid,'stage':'received'}); assert read_frame(peer)=={'type':'ok'}
    w.refresh(); w.status.setText('معاينة اختبار · صور تجريبية · اتصال TLS محلي للاختبار')
    captures=[]
    def capture(name,page=0,size=(1440,1000),scale=100,theme='dark'):
        w.preferences.update(theme=theme,text_scale=scale); w.resize(*size); w.apply_theme(); w.navigate(page); QTest.qWait(100)
        w.pages[page].verticalScrollBar().setValue(0); APP.processEvents()
        path=output/(name+'.png'); assert w.grab().save(str(path)); captures.append(path.name)
    capture('windows-dark'); capture('windows-light',theme='light')
    capture('windows-compact',size=(820,720)); capture('windows-large-text',size=(1024,768),scale=130)
    capture('windows-history',page=1); capture('windows-devices',page=2); capture('windows-pairing',page=3); capture('windows-settings',page=4)
    capture('windows-history-light',page=1,theme='light'); capture('windows-devices-light',page=2,theme='light'); capture('windows-pairing-light',page=3,theme='light')
    for page,name in ((1,'history'),(2,'devices'),(3,'pairing')): capture('windows-'+name+'-compact',page=page,size=(820,720),scale=130)
    w.view.setCurrentIndex(w.view.findData('list')); capture('windows-history-list',page=1); w.view.setCurrentIndex(w.view.findData('gallery'))
    # Only synthetic loopback identity is exposed in this labeled fixture.
    with patch('app.pairing_text',side_effect=lambda identity,host:pairing_text(identity,'192.168.1.24')):
        w.status.setText('معاينة QR اختبار · عنوان المثال 192.168.1.24 · ليس عنوان الاتصال الفعلي')
        w.show_qr.setChecked(True); capture('windows-pairing-qr',page=3); w.show_qr.setChecked(False)
    w.status.setText('معاينة اختبار · صور تجريبية · اتصال TLS محلي للاختبار')
    for index,name in enumerate(('general','transfers','notifications','appearance','background','privacy','about')):
        w.select_settings(index); QTest.qWait(30); capture('windows-settings-'+name,page=4)
    w.select_settings(3); capture('windows-settings-light',page=4,theme='light')
    for index,name in enumerate(('general','transfers','notifications','appearance','background','privacy','about')):
        w.select_settings(index); capture('windows-settings-'+name+'-light',page=4,theme='light')
    w.select_settings(0)
    w.preferences.update(theme='dark',text_scale=100,reduce_motion=False)
    w.platform_reduce=False; w.high_contrast=False  # Explicit motion fixture override, never production.
    w.resize(1440,1000); w.apply_theme(); w.navigate(0); QTest.qWait(300)
    w.status.setText('معاينة حركة إقرار الوصول · محاكاة مرئية للاختبار فقط')
    w.transfer_path.connected=True; w.transfer_path.receipt(w.records[w.selected]['thumb']); w.transfer_path.animation.pause()
    for n,ms in enumerate((0,105,210,315,420)):
        w.transfer_path.animation.setCurrentTime(ms); APP.processEvents(); w.grab().save(str(output/('motion-'+str(n)+'.png')))
    ratios={}
    for theme,t in COLORS.items():
        for fg,bg in [('text','surface'),('muted','surface'),('muted','elevated'),('on_accent','accent'),('control','surface'),('control','elevated'),('accent','bg'),('on_primary','primary'),('accent','tint'),('blue','surface')]:
            value=contrast(t[fg],t[bg]); ratios[theme+':'+fg+'/'+bg]=round(value,2)
            assert value>=(3 if fg=='control' else 4.5),(theme,fg,bg,value)
    report={'version':settings.VERSION,'qt_platform':APP.platformName(),'ui_font':w.page_title.font().family(),'screenshots':captures,'contrast':ratios,'fixture_note':'Generated photographic test fixtures, never production data; QR capture uses disposable test credentials and a labeled example private address, not a live pairing endpoint.'}
    (output/'visual-review.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    peer.close(); w.quit(); w.network_executor.shutdown(wait=True); w.hide(); return report


if __name__=='__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('--output',default='windows/build/previews'); args=parser.parse_args()
    APP=QApplication([]); APP.setQuitOnLastWindowClosed(False)
    from native import accessibility_preferences
    print('Observed Windows motion/high-contrast/solid preferences:',accessibility_preferences())
    result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(DesktopChecks))
    if not result.wasSuccessful(): raise SystemExit(1)
    print(json.dumps(previews(Path(args.output)),ensure_ascii=False,indent=2))
