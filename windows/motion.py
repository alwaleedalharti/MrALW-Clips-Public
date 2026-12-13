"""Finite, interruptible Qt interaction motion. Never owns application actions.

Only paint values and a non-interactive navigation marker move. Native controls
keep their geometry, input, checked state, focus and accessibility semantics.
"""
from PySide6.QtCore import QObject, QEvent, Qt, QRectF, QVariantAnimation, QEasingCurve
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QWidget, QListWidget

TIMING = dict(hover=167, leave=120, press=83, release=167, selection=250,
              toggle=167, page=220, settings=180)


def blend(a, b, amount):
    a, b = QColor(a), QColor(b)
    amount = max(0., min(1., amount))
    return QColor.fromRgbF(*(x+(y-x)*amount for x, y in zip(
        (a.redF(), a.greenF(), a.blueF(), a.alphaF()),
        (b.redF(), b.greenF(), b.blueF(), b.alphaF()))))


def contrast_ratio(a, b):
    def luminance(color):
        c=QColor(color)
        channels=[c.redF(),c.greenF(),c.blueF()]
        linear=[v/12.92 if v<=.04045 else ((v+.055)/1.055)**2.4 for v in channels]
        return sum(v*k for v,k in zip(linear,(.2126,.7152,.0722)))
    low,high=sorted((luminance(a),luminance(b)))
    return (high+.05)/(low+.05)


def contrast_ink(background, *candidates):
    return QColor(max(candidates,key=lambda c:contrast_ratio(background,c)))


class PageShade(QWidget):
    """Fade a flat overlay, never resample text or render a full Qt subtree."""
    def __init__(self, stack, owner):
        super().__init__(stack)
        self.owner = owner
        self._opacity = 1.
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.hide()

    def opacity(self):
        return self._opacity

    def setOpacity(self, opacity):
        self._opacity = float(opacity)
        if self._opacity >= 1.:
            self.hide()
            return
        self.setGeometry(self.parentWidget().rect())
        self.raise_()
        self.show()
        self.update()

    def paintEvent(self, event):
        color = QColor(self.owner.tokens['bg'])
        color.setAlphaF(1. - self._opacity)
        with QPainter(self) as painter:
            painter.fillRect(self.rect(), color)


class MotionValue(QObject):
    """Replacing motion starts at its rendered value, including rapid reversal."""
    def __init__(self, widget, owner, initial=0.):
        super().__init__(widget)
        self.widget, self.owner = widget, owner
        self.value = self.target = float(initial)
        self.animation = QVariantAnimation(self)
        self.animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.animation.valueChanged.connect(self._value)

    def _value(self, value):
        self.value = float(value)
        self.widget.update()

    def to(self, value, duration):
        value = float(value)
        if value == self.target and (self.animation.state() == QVariantAnimation.State.Running or self.value == value):
            return
        start = self.value  # Qt setters may emit valueChanged at the old time.
        self.animation.stop()
        self.target = value
        if not self.owner.motion_allowed() or not self.widget.isVisible() or duration == 0:
            self.snap(value)
            return
        self.animation.setDuration(duration)
        self.animation.setStartValue(start)
        self.animation.setEndValue(value)
        self.animation.start()

    def snap(self, value=None):
        self.animation.stop()
        if value is not None:
            self.target = float(value)
        self._value(self.target)


class Interaction(QObject):
    """Observe native state without consuming input or synthesizing clicks."""
    def __init__(self, widget, owner):
        super().__init__(widget)
        self.widget = widget
        self.hover = MotionValue(widget, owner)
        self.press = MotionValue(widget, owner)
        widget.installEventFilter(self)
        widget.setMouseTracking(True)
        if hasattr(widget, 'pressed'):
            widget.pressed.connect(self.sync_press)
            widget.released.connect(self.sync_press)

    def sync_press(self):
        down = self.widget.isEnabled() and self.widget.isDown()
        self.press.to(float(down), TIMING['press' if down else 'release'])

    def settle(self, clear=False):
        if clear:
            self.hover.snap(0.)
            self.press.snap(0.)
        else:
            self.hover.snap()
            self.press.snap(float(self.widget.isEnabled() and getattr(self.widget, 'isDown', lambda:False)()))

    def eventFilter(self, obj, event):
        kind = event.type()
        if kind == QEvent.Type.Enter and obj.isEnabled():
            self.hover.to(1., TIMING['hover'])
        elif kind == QEvent.Type.Leave:
            self.hover.to(0., TIMING['leave'])
        elif kind == QEvent.Type.MouseMove and obj.isEnabled():
            # Mouse grab keeps delivering moves outside a pressed control.
            inside=obj.rect().contains(event.position().toPoint())
            self.hover.to(float(inside),TIMING['hover' if inside else 'leave'])
        elif kind in (QEvent.Type.Hide, QEvent.Type.WindowDeactivate):
            self.settle(clear=True)
        elif kind == QEvent.Type.EnabledChange and not obj.isEnabled():
            self.settle(clear=True)
        elif kind == QEvent.Type.FocusOut:
            self.press.to(0., TIMING['release'])
        return False


class NavigationMarker(QWidget):
    """One sliding marker per rail, mirrored for RTL and never a hit target."""
    def __init__(self, owner, parent, buttons):
        super().__init__(parent)
        self.owner, self.buttons = owner, buttons
        self.selected = buttons[0]
        self.marker = QRectF()
        self.animation = QVariantAnimation(self)
        self.animation.setDuration(TIMING['selection'])
        self.animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.animation.valueChanged.connect(self._value)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        parent.installEventFilter(self)
        for button in buttons:
            button.installEventFilter(self)
        self.setGeometry(parent.rect())
        self.raise_()

    def _value(self, value):
        self.marker = QRectF(value)
        self.update()

    def target_rect(self):
        if not self.selected.isVisible():
            return QRectF()
        top = self.selected.mapTo(self.parentWidget(), self.selected.rect().topLeft())
        x = top.x()+self.selected.width()-4 if self.layoutDirection() == Qt.LayoutDirection.RightToLeft else top.x()+1
        return QRectF(x, top.y()+10, 3, max(12, self.selected.height()-20))

    def select(self, button, animate=True):
        self.animation.stop()
        self.selected = button
        target = self.target_rect()
        if not animate or self.marker.isEmpty() or target.isEmpty() or not self.owner.motion_allowed() or not self.isVisible():
            self._value(target)
        else:
            self.animation.setStartValue(self.marker)
            self.animation.setEndValue(target)
            self.animation.start()

    def settle(self):
        self.select(self.selected, animate=False)

    def eventFilter(self, obj, event):
        if event.type() in (QEvent.Type.Resize, QEvent.Type.Move, QEvent.Type.Show,
                            QEvent.Type.Hide, QEvent.Type.LayoutDirectionChange):
            self.setGeometry(self.parentWidget().rect())
            self.settle()
            self.raise_()
        return False

    def paintEvent(self, event):
        if self.marker.isEmpty():
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(self.owner.tokens['accent']))
        p.drawRoundedRect(self.marker, 1.5, 1.5)
        p.end()


class ItemHighlight(QObject):
    """One finite animation for a bounded list, with no per-item widgets."""
    def __init__(self, view, owner):
        super().__init__(view)
        self.view, self.owner = view, owner
        self.weights = {}
        self.origin = {}
        self.target = None
        self.animation = QVariantAnimation(self)
        self.animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.animation.valueChanged.connect(self._value)

    def _value(self, amount):
        keys = set(self.origin)
        if self.target is not None:
            keys.add(self.target)
        self.weights = {key: start+(float(key == self.target)-start)*float(amount)
                        for key in keys if (start := self.origin.get(key, 0.)) or key == self.target}
        if amount == 1.:
            self.weights = {self.target: 1.} if self.target is not None else {}
        self.view.viewport().update()

    def select(self, key, duration):
        if key == self.target:
            return
        self.animation.stop()
        self.target = key
        self.origin = self.weights.copy()
        if not self.owner.motion_allowed() or not self.view.isVisible():
            self.settle()
        else:
            self.animation.setDuration(duration)
            self.animation.setStartValue(0.)
            self.animation.setEndValue(1.)
            self.animation.start()

    def settle(self, clear=False):
        self.animation.stop()
        if clear:
            self.target = None
        self.origin = {}
        self.weights = {self.target: 1.} if self.target is not None else {}
        self.view.viewport().update()


class MotionList(QListWidget):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        self.hover_motion = ItemHighlight(self, owner)
        self.selection_motion = ItemHighlight(self, owner)
        self.viewport().installEventFilter(self)
        self.currentItemChanged.connect(lambda item, _: self.selection_motion.select(
            item.data(Qt.ItemDataRole.UserRole) if item else None, TIMING['selection']))

    def eventFilter(self, obj, event):
        if obj is self.viewport():
            if event.type() == QEvent.Type.MouseMove:
                item = self.itemAt(event.position().toPoint())
                self.hover_motion.select(item.data(Qt.ItemDataRole.UserRole) if item else None, TIMING['hover'])
            elif event.type() == QEvent.Type.Leave:
                self.hover_motion.select(None, TIMING['leave'])
        return super().eventFilter(obj, event)

    def settle_motion(self):
        self.hover_motion.settle(clear=True)
        self.selection_motion.settle()

    def hideEvent(self, event):
        self.settle_motion()
        super().hideEvent(event)

    def clear(self):
        self.hover_motion.settle(clear=True)
        self.selection_motion.settle(clear=True)
        super().clear()
