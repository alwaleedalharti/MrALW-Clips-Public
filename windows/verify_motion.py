"""Native Qt input acceptance and a recording of the actual application UI.

Fixtures explicitly enable motion on hosted runners; production always obeys
Windows preferences. This module and its sample data are not bundled in the EXE.
"""
import argparse
import io
import json
import unittest
from pathlib import Path
from PIL import Image
from PySide6.QtCore import Qt, QPoint, QRectF, QAbstractAnimation, QVariantAnimation, QBuffer, QIODevice, qInstallMessageHandler
from PySide6.QtGui import QImage, QPainter, QPen, QColor, QPolygonF
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
from app import Window, encode_image
from design import MotionButton, COLORS
from motion import TIMING, contrast_ratio
import settings

APP = None
PAINT_ERRORS = []


def message_handler(kind, context, message):
    if message.startswith(('QPainter::', 'QBackingStore::', 'QWidget::paintEngine')):
        PAINT_ERRORS.append(message)


def enabled_window():
    w = Window(preview=True, preferences={**settings.DEFAULTS, 'auto_connect':False, 'capacity':3})
    w.timer.stop(); w.show(); w.activateWindow(); QTest.qWait(80)
    w.platform_reduce=False; w.high_contrast=False
    w.preferences['reduce_motion']=False; w.apply_theme(); QTest.qWait(40)
    return w


def dispose(w):
    w.quit(); w.network_executor.shutdown(wait=True); w.executor.shutdown(wait=True)
    w.hide(); w.deleteLater(); APP.processEvents()


def wait_finished(animation, timeout=1500):
    # Hosted Windows painting can coalesce frames; require completion, not a
    # fragile fixed sleep or near-equal floating point position mid-transition.
    from time import monotonic
    end=monotonic()+timeout/1000
    while animation.state()!=QAbstractAnimation.State.Stopped and monotonic()<end:
        QTest.qWait(10)
    assert animation.state()==QAbstractAnimation.State.Stopped, 'Motion did not finish within the bounded wait'


def seed(w, name='alpine-sunset.jpg'):
    image=QImage(str(Path(__file__).parent/'fixtures'/name))
    png,width,height=encode_image(image)
    iid=w.store.put(png,width,height); w.register_image(iid,png); w.selected=iid
    w.refresh(new_image=True)
    return iid


class MotionChecks(unittest.TestCase):
    def setUp(self):
        self.w=enabled_window()
        self.b=MotionButton('اختبار التفاعل',self.w,'copy')
        self.b.setParent(self.w); self.b.setGeometry(40,70,220,48); self.b.show()
        self.clicks=[]; self.b.clicked.connect(lambda:self.clicks.append(True))
        QTest.mouseMove(self.b,QPoint(-12,24)); QTest.qWait(180)
    def tearDown(self): dispose(self.w)

    def test_arabic_label_pixels_stay_fixed_through_hover_press_and_focus(self):
        # Widget geometry alone does not catch glyph movement inside a button.
        self.b.setProperty('primary', True)
        self.b.setText('إرسال صورة الحافظة')
        self.b.recolor()
        self.b.resize(300, 52)
        for direction in (Qt.LayoutDirection.RightToLeft, Qt.LayoutDirection.LeftToRight):
            self.b.setLayoutDirection(direction)
            reference = None
            for hover, press in ((0, 0), (.4, 0), (1, 0), (1, .4), (1, .8), (1, 1), (0, 0)):
                if press:
                    self.b.setFocus()
                else:
                    self.b.clearFocus()
                self.b.setDown(bool(press))
                self.b.interaction.hover.snap(hover)
                self.b.interaction.press.snap(press)
                img = self.b.grab().toImage()
                inset = round(7 * img.devicePixelRatio())
                # Recover coverage, not the thresholded colour: a stationary
                # antialiased edge blends with the animated background at 125% DPI.
                coverage = []
                for y in range(inset, img.height() - inset):
                    background = img.pixelColor(inset + 3, y).red()
                    for x in range(inset, img.width() - inset):
                        red = img.pixelColor(x, y).red()
                        coverage.append((red - background) / (255 - background))
                self.assertGreater(sum(coverage), 20)
                if reference is None:
                    reference = coverage
                else:
                    self.assertEqual(len(reference), len(coverage))
                    delta = sum(abs(a - b) for a, b in zip(reference, coverage))
                    self.assertLess(delta / sum(reference), .025)

    def test_rapid_actual_clicks_during_page_changes(self):
        self.assertIsNone(self.w.stack.graphicsEffect())
        for _ in range(5):
            for index, b, _ in self.w.nav:
                QTest.mouseMove(b, b.rect().center())
                QTest.mouseClick(b, Qt.MouseButton.LeftButton)
                QTest.qWait(12)
                self.assertEqual(self.w.stack.currentIndex(), index)
        wait_finished(self.w.page_animation)
        self.assertFalse(self.w.fade_effect.isVisible())

    def test_hover_reverses_from_current_rendered_state_without_layout_change(self):
        geometry=self.b.geometry()
        QTest.mouseMove(self.b,self.b.rect().center())
        self.assertEqual(self.b.animation.state(),QAbstractAnimation.State.Running)
        self.b.animation.setCurrentTime(50)
        value=self.b.hover; self.assertGreater(value,0); self.assertLess(value,1)
        QTest.mouseMove(self.b,QPoint(-12,24))
        self.assertAlmostEqual(self.b.hover,value,delta=.04)
        QTest.qWait(180); self.assertAlmostEqual(self.b.hover,0)
        self.assertEqual(self.b.geometry(),geometry); self.assertEqual(self.clicks,[])

    def test_press_release_keeps_native_action_immediate_and_geometry_stable(self):
        geometry=self.b.geometry()
        QTest.mouseMove(self.b,self.b.rect().center()); QTest.mousePress(self.b,Qt.MouseButton.LeftButton)
        QTest.qWait(40); self.assertGreater(self.b.interaction.press.value,0)
        self.assertEqual(self.clicks,[])
        QTest.mouseRelease(self.b,Qt.MouseButton.LeftButton)
        self.assertEqual(len(self.clicks),1)  # Action does not wait for motion completion.
        QTest.qWait(220); self.assertEqual(self.b.interaction.press.value,0)
        self.assertEqual(self.b.geometry(),geometry)

    def test_drag_outside_cancels_native_click_and_restores_press(self):
        QTest.mousePress(self.b,Qt.MouseButton.LeftButton,pos=self.b.rect().center())
        QTest.mouseMove(self.b,QPoint(-10,24)); QTest.mouseRelease(self.b,Qt.MouseButton.LeftButton,pos=QPoint(-10,24))
        QTest.qWait(220); self.assertEqual(self.clicks,[])
        self.assertFalse(self.b.isDown()); self.assertEqual(self.b.interaction.press.value,0)

    def test_keyboard_space_uses_same_press_motion_and_one_native_click(self):
        self.b.setFocus(); QTest.keyPress(self.b,Qt.Key.Key_Space); QTest.qWait(40)
        self.assertTrue(self.b.hasFocus()); self.assertGreater(self.b.interaction.press.value,0)
        QTest.keyRelease(self.b,Qt.Key.Key_Space)
        self.assertEqual(len(self.clicks),1); QTest.qWait(220)
        self.assertEqual(self.b.interaction.press.value,0)

    def test_disabled_control_does_not_animate_or_execute(self):
        QTest.mouseMove(self.b,self.b.rect().center()); QTest.qWait(40)
        self.b.setEnabled(False); QTest.mouseClick(self.b,Qt.MouseButton.LeftButton)
        self.assertEqual(self.clicks,[]); self.assertEqual(self.b.hover,0)
        self.assertEqual(self.b.animation.state(),QAbstractAnimation.State.Stopped)

    def test_reduced_motion_mid_transition_settles_all_application_tracks(self):
        self.w.navigate(4); self.w.select_settings(3); QTest.qWait(20)
        self.w.preferences['reduce_motion']=True; self.w.apply_theme()
        self.assertTrue(all(a.state()==QAbstractAnimation.State.Stopped for a in self.w.findChildren(QVariantAnimation)))
        self.assertEqual(self.w.fade_effect.opacity(),1)
        self.assertEqual(self.w.nav_marker.marker,self.w.nav_marker.target_rect())

    def test_hidden_window_stops_motion_and_can_restore_without_pressed_ghost(self):
        QTest.mousePress(self.w.pair_button,Qt.MouseButton.LeftButton)
        self.w.hide(); APP.processEvents()
        self.assertTrue(all(a.state()==QAbstractAnimation.State.Stopped for a in self.w.findChildren(QVariantAnimation)))
        self.w.restore_window(); APP.processEvents()
        self.assertEqual(self.w.pair_button.interaction.press.value,0)

    def test_toggle_reversal_keyboard_and_blocked_signal_sync(self):
        t=self.w.quick_auto; before=t.isChecked()
        QTest.mouseClick(t,Qt.MouseButton.LeftButton,pos=t.rect().center()); t.animation.setCurrentTime(50)
        mid=t.position; self.assertGreater(mid,0); self.assertLess(mid,1)
        t.setFocus(); QTest.keyClick(t,Qt.Key.Key_Space)
        self.assertEqual(t.isChecked(),before); self.assertAlmostEqual(t.position,mid,delta=.08)
        QTest.qWait(240); self.assertEqual(t.position,float(t.isChecked()))
        t.blockSignals(True); t.setChecked(not before); t.blockSignals(False); QTest.qWait(240)
        self.assertEqual(t.position,float(t.isChecked()))

    def test_navigation_marker_has_intermediate_position_and_rapid_final_target(self):
        marker=self.w.nav_marker; start=QRectF(marker.marker)
        self.w.navigate(1); marker.animation.setCurrentTime(45)
        self.assertNotEqual(marker.marker,start); self.assertNotEqual(marker.marker,marker.target_rect())
        self.w.navigate(4); self.w.navigate(2); QTest.qWait(320)
        wait_finished(marker.animation)
        self.assertEqual(self.w.stack.currentIndex(),2); self.assertEqual(marker.marker,marker.target_rect())
        self.assertEqual(sum(b.isChecked() for _,b,_ in self.w.nav),1)

    def test_settings_clicks_preserve_drafts_and_finish_without_nested_paint_effects(self):
        self.w.navigate(4); QTest.qWait(280)
        self.w.preference_widgets['auto_connect'].setChecked(True)
        for n in (1,5,3): QTest.mouseClick(self.w.settings_nav[n],Qt.MouseButton.LeftButton)
        self.assertEqual(self.w.settings_stack.currentIndex(),3)
        self.assertTrue(self.w.preference_widgets['auto_connect'].isChecked())
        QTest.qWait(320); self.w.grab()
        wait_finished(self.w.settings_marker.animation)
        self.assertEqual(self.w.settings_marker.marker,self.w.settings_marker.target_rect())
        self.assertEqual(self.w.fade_effect.opacity(),1)

    def test_compact_font_scale_rtl_and_ltr_markers_keep_correct_bounds(self):
        self.w.preferences['text_scale']=130; self.w.resize(820,620); self.w.apply_theme(); QTest.qWait(100)
        self.w.navigate(1); QTest.qWait(300)
        for direction in (Qt.LayoutDirection.LeftToRight,Qt.LayoutDirection.RightToLeft):
            self.w.setLayoutDirection(direction); APP.processEvents()
            marker=self.w.nav_marker
            self.assertEqual(marker.marker,marker.target_rect())
            self.assertTrue(QRectF(marker.rect()).contains(marker.marker))
        self.assertEqual(self.w.sidebar.width(),76)

    def test_history_hover_then_filter_clear_cancels_removed_item_motion(self):
        seed(self.w); self.w.navigate(1); QTest.qWait(280)
        view=self.w.history_list; item=view.item(0); center=view.visualItemRect(item).center()
        QTest.mouseMove(view.viewport(),center); view.hover_motion.animation.setCurrentTime(50)
        self.assertGreater(view.hover_motion.weights.get(item.data(Qt.ItemDataRole.UserRole),0),0)
        self.w.search.setText('no matching fixture'); APP.processEvents()
        self.assertEqual(view.count(),0); self.assertEqual(view.hover_motion.weights,{})
        self.assertEqual(view.hover_motion.animation.state(),QAbstractAnimation.State.Stopped)

    def test_both_themes_have_distinct_hover_press_and_focus_renders(self):
        for theme in COLORS:
            self.w.preferences['theme']=theme; self.w.apply_theme(); self.b.clearFocus()
            QTest.mouseMove(self.b,QPoint(-12,24)); QTest.qWait(220); base=self.b.grab().toImage()
            QTest.mouseMove(self.b,self.b.rect().center()); QTest.qWait(220); hover=self.b.grab().toImage()
            QTest.mousePress(self.b,Qt.MouseButton.LeftButton); QTest.qWait(100); pressed=self.b.grab().toImage()
            QTest.mouseRelease(self.b,Qt.MouseButton.LeftButton); QTest.qWait(240)
            self.assertNotEqual(base,hover); self.assertNotEqual(hover,pressed)
            QTest.mouseMove(self.b,QPoint(-12,24)); self.b.setFocus(); QTest.qWait(220)
            self.assertNotEqual(base,self.b.grab().toImage())

    def test_all_motion_finishes_with_no_idle_animation_loop(self):
        self.w.navigate(4); self.w.select_settings(3)
        QTest.mouseMove(self.w.settings_nav[2],self.w.settings_nav[2].rect().center())
        QTest.qWait(600)
        self.assertTrue(all(a.state()==QAbstractAnimation.State.Stopped for a in self.w.findChildren(QVariantAnimation)))

    def test_primary_label_contrast_on_actual_painted_hover_press_surfaces(self):
        self.b.setProperty('primary',True); self.b.clearFocus()
        for theme in COLORS:
            self.w.preferences['theme']=theme; self.w.apply_theme()
            for hover in (0,.5,1):
                for press in (0,.5,1):
                    self.b.interaction.hover.snap(hover); self.b.interaction.press.snap(press)
                    image=self.b.grab().toImage()
                    for y in (6,24,40):
                        self.assertGreaterEqual(contrast_ratio(COLORS[theme]['on_primary'],image.pixelColor(12,y)),4.5)

    def test_toggle_thumb_stays_visible_during_entire_painted_transition(self):
        toggle=self.w.quick_auto; toggle.clearFocus()
        for theme in COLORS:
            self.w.preferences['theme']=theme; self.w.apply_theme()
            for step in range(11):
                position=step/10; toggle.thumb.snap(position)
                image=toggle.grab().toImage()
                center=round(14+24*(1-position))  # Window's RTL track.
                self.assertGreaterEqual(contrast_ratio(image.pixelColor(center,17),image.pixelColor(5,17)),3)


def recording(output):
    output.mkdir(parents=True,exist_ok=True)
    w=enabled_window(); w.resize(1280,900); QTest.qWait(120); seed(w)
    w.status.setText(f'معاينة تفاعلات {settings.VERSION} • صور تجريبية • دون اتصال هاتف')
    frames=[]; pointer=QPoint(450,35); pressed=False
    def capture(count=8):
        for _ in range(count):
            QTest.qWait(40)
            pix=w.grab(); p=QPainter(pix); p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.translate(pointer); p.setBrush(QColor('#FFFFFF')); p.setPen(QPen(QColor('#0B1220'),1.3))
            p.drawPolygon(QPolygonF([QPoint(0,0),QPoint(0,18),QPoint(5,14),QPoint(9,22),QPoint(13,20),QPoint(9,12),QPoint(17,12)]))
            if pressed:
                p.setBrush(Qt.BrushStyle.NoBrush); p.setPen(QPen(QColor(w.tokens['accent']),2)); p.drawEllipse(QPoint(4,8),17,17)
            p.end(); buffer=QBuffer(); buffer.open(QIODevice.OpenModeFlag.WriteOnly); pix.save(buffer,'PNG')
            frames.append(Image.open(io.BytesIO(bytes(buffer.data()))).convert('RGB'))
    def move(widget):
        nonlocal pointer
        pointer=widget.mapTo(w,widget.rect().center()); QTest.mouseMove(widget,widget.rect().center())
    capture(10)
    for index in (1,2,0):
        button=next(b for i,b,_ in w.nav if i==index); move(button); capture()
    move(w.quick_notify); capture(); pressed=True
    QTest.mousePress(w.quick_notify,Qt.MouseButton.LeftButton); capture(3); pressed=False
    QTest.mouseRelease(w.quick_notify,Qt.MouseButton.LeftButton); capture(9)
    button=next(b for i,b,_ in w.nav if i==4); move(button); capture(6); pressed=True
    QTest.mousePress(button,Qt.MouseButton.LeftButton); capture(3); pressed=False
    QTest.mouseRelease(button,Qt.MouseButton.LeftButton); capture(10)
    for index in (1,3):
        button=w.settings_nav[index]; move(button); capture(6); QTest.mouseClick(button,Qt.MouseButton.LeftButton); capture(10)
    button=next(b for i,b,_ in w.nav if i==0); move(button); QTest.mouseClick(button,Qt.MouseButton.LeftButton); capture(10)
    move(w.pair_button); capture(6); pressed=True; QTest.mousePress(w.pair_button,Qt.MouseButton.LeftButton); capture(3)
    # Show cancellation without activating the pairing page.
    pointer=QPoint(430,35); QTest.mouseMove(w.pair_button,QPoint(-12,20)); capture(4); pressed=False
    QTest.mouseRelease(w.pair_button,Qt.MouseButton.LeftButton,pos=QPoint(-12,20)); capture(10)
    path=output/f'MrALWClip-{settings.VERSION}-motion.gif'
    frames[0].save(path,save_all=True,append_images=frames[1:],duration=40,loop=0,optimize=True)
    for theme in COLORS:
        w.preferences['theme']=theme; w.theme.setCurrentIndex(w.theme.findData(theme))
        w.apply_theme(); w.navigate(4); w.select_settings(3); QTest.qWait(320)
        buffer=QBuffer(); buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        assert w.grab().save(buffer,'PNG')
        data=bytes(buffer.data())
        with Image.open(io.BytesIO(data)) as im: im.verify()
        (output/('motion-settings-'+theme+'.png')).write_bytes(data)
    with Image.open(path) as im:
        for frame in range(im.n_frames): im.seek(frame); im.load()
    report={'version':settings.VERSION,'qt_platform':APP.platformName(),'frames':len(frames),
            'frame_duration_ms':40,'gif':path.name,'motion_tokens_ms':TIMING,
            'fixture_note':'Actual Qt widgets and input; generated test image; hosted-session motion enabled explicitly. Production honors Windows settings.'}
    (output/'motion-review.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    dispose(w)
    return report


if __name__=='__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('--output',default='windows/build/previews/micro-interactions'); args=parser.parse_args()
    APP=QApplication([]); APP.setQuitOnLastWindowClosed(False); qInstallMessageHandler(message_handler)
    result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(MotionChecks))
    if not result.wasSuccessful(): raise SystemExit(1)
    print(json.dumps(recording(Path(args.output)),ensure_ascii=False,indent=2))
    if PAINT_ERRORS: raise RuntimeError('\n'.join(PAINT_ERRORS))
