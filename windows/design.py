"""Reusable desktop tokens and native Qt controls. No web rendering engine."""
from PySide6.QtCore import Qt, QSize, QRectF, QPointF, QVariantAnimation, QEasingCurve
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap, QIcon, QPainterPath, QPalette, QLinearGradient, QRadialGradient
from PySide6.QtWidgets import QPushButton, QCheckBox, QWidget, QFrame, QComboBox, QStyledItemDelegate, QStyle, QStyleOptionButton, QApplication
from visual_assets import paint_icon, paint_phone, paint_laptop
from motion import TIMING, MotionValue, Interaction, blend, contrast_ink

COLORS = {
    "dark": dict(bg="#0B1220", sidebar="#101B2D", surface="#111B2B", elevated="#172338",
                 text="#F1F5F9", muted="#A6B5CB", border="#2B3C54", control="#7086A4",
                 accent="#5EEAD4", on_accent="#0B1220", tint="#183B3C", danger="#FDA4AF",
                 warning="#FCD34D", canvas="#090F19", primary="#2563EB", primary_press="#1D4ED8", on_primary="#FFFFFF", blue="#93C5FD"),
    "light": dict(bg="#EDF2F7", sidebar="#F5F8FB", surface="#FFFFFF", elevated="#E4ECF5",
                  text="#15243A", muted="#475B75", border="#CED9E6", control="#667B96",
                  accent="#0F766E", on_accent="#FFFFFF", tint="#D9F3EE", danger="#B4233B",
                  warning="#865A00", canvas="#E3EAF2", primary="#2563EB", primary_press="#1D4ED8", on_primary="#FFFFFF", blue="#1D4ED8")}
MOTION = dict(micro=TIMING['hover'], page=TIMING['page'], capture=280, transfer=420, pulse=300)
SPACING = (4, 8, 12, 16, 24, 32)
RADIUS = dict(control=9, card=12, preview=12)


def palette_tokens(palette):
    def c(role): return palette.color(role).name()
    return dict(bg=c(QPalette.ColorRole.Window), sidebar=c(QPalette.ColorRole.Window),
                surface=c(QPalette.ColorRole.Base), elevated=c(QPalette.ColorRole.Button),
                text=c(QPalette.ColorRole.WindowText), muted=c(QPalette.ColorRole.WindowText),
                border=c(QPalette.ColorRole.WindowText), control=c(QPalette.ColorRole.WindowText),
                accent=c(QPalette.ColorRole.Highlight), on_accent=c(QPalette.ColorRole.HighlightedText),
                tint=c(QPalette.ColorRole.Button), danger=c(QPalette.ColorRole.WindowText),
                warning=c(QPalette.ColorRole.WindowText), canvas=c(QPalette.ColorRole.Base),
                primary=c(QPalette.ColorRole.Highlight), primary_press=c(QPalette.ColorRole.Highlight), on_primary=c(QPalette.ColorRole.HighlightedText), blue=c(QPalette.ColorRole.WindowText))


def draw_icon(p, name, rect, color, stroke=1.65):
    """Verified Microsoft Fluent System Icons, rendered as native scalable SVG."""
    paint_icon(p,name,rect,color)


def icon(name, color, size=24):
    pm=QPixmap(size*2,size*2); pm.fill(Qt.GlobalColor.transparent); pm.setDevicePixelRatio(2)
    p=QPainter(pm); draw_icon(p,name,QRectF(0,0,size,size),color); p.end(); return QIcon(pm)


class MotionButton(QPushButton):
    def __init__(self, text, owner, symbol=None, primary=False):
        super().__init__(text); self.owner=owner; self.symbol=symbol
        self.setMinimumHeight(42); self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(text); self.setToolTip(text); self.setIconSize(QSize(20,20))
        self.setProperty("primary", primary)
        self.interaction=Interaction(self,owner)
        self.selection=MotionValue(self,owner)
        self.toggled.connect(lambda checked:self.selection.to(float(checked),TIMING['selection']))
        self.animation=self.interaction.hover.animation  # Existing diagnostics compatibility.
    @property
    def hover(self): return self.interaction.hover.value
    def settle_motion(self):
        self.interaction.settle(clear=True); self.selection.snap(float(self.isChecked()))
    def mouseMoveEvent(self,e):
        super().mouseMoveEvent(e); self.interaction.sync_press()
    def mouseReleaseEvent(self,e):
        super().mouseReleaseEvent(e); self.interaction.sync_press()
    def hideEvent(self,e): self.settle_motion(); super().hideEvent(e)
    def paintEvent(self,e):
        t=self.owner.tokens; enabled=self.isEnabled()
        nav=bool(self.property('nav') or self.property('settingnav'))
        primary=bool(self.property('primary')); quiet=bool(self.property('quiet'))
        danger=bool(self.property('danger')); h=self.hover if enabled else 0.
        press=self.interaction.press.value if enabled else 0.
        selected=self.selection.value if enabled else 0.
        p=QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        # Compress only the painted face; native hit area and layout never move.
        r=QRectF(self.rect()).adjusted(1+press,1+press,-1-press,-1-press)
        if primary:
            background=blend(t['primary'],t['on_primary'],.045*h)
            background=blend(background,t['primary_press'],press)
            border=blend(t['primary'],t['on_primary'],.35*h)
            foreground=QColor(t['on_primary'])
        elif nav:
            background=blend(QColor(Qt.GlobalColor.transparent),t['elevated'],selected)
            background=blend(background,t['tint'],h*.65*(1-selected))
            background=blend(background,t['border'],.4*press)
            border=QColor(Qt.GlobalColor.transparent)
            foreground=blend(t['text'],t['accent'],selected)
        else:
            background=QColor(Qt.GlobalColor.transparent) if quiet else QColor(t['elevated'])
            background=blend(background,t['tint'],.85*h)
            background=blend(background,t['border'],.65*press)
            border=blend(t['border'] if quiet else t['control'],t['danger'] if danger else t['accent'],h*.55)
            foreground=QColor(t['danger'] if danger else t['text'])
        if not enabled:
            background=QColor(t['surface']); border=QColor(t['border']); foreground=QColor(t['muted'])
        gradient=QLinearGradient(r.topLeft(),r.bottomLeft())
        gradient.setColorAt(0,blend(background,foreground,.012*h if not self.owner.high_contrast else 0))
        gradient.setColorAt(1,background)
        p.setBrush(gradient); p.setPen(QPen(border,1)); p.drawRoundedRect(r,9,9)
        if self.hasFocus():
            p.setBrush(Qt.BrushStyle.NoBrush); p.setPen(QPen(QColor(t['accent']),2))
            p.drawRoundedRect(QRectF(self.rect()).adjusted(1,1,-1,-1),9,9)
        option=QStyleOptionButton(); self.initStyleOption(option)
        option.state &= ~(QStyle.StateFlag.State_Sunken | QStyle.StateFlag.State_MouseOver | QStyle.StateFlag.State_HasFocus)
        option.palette.setColor(QPalette.ColorRole.ButtonText,foreground)
        option.rect=option.rect.adjusted(10,0,-10,0); option.rect.translate(0,round(press))
        # Native label paint retains mnemonic handling, font and icon semantics.
        if not nav:
            QApplication.style().drawControl(QStyle.ControlElement.CE_PushButtonLabel,option,p,self)
        else:
            rtl=self.layoutDirection()==Qt.LayoutDirection.RightToLeft
            content=QRectF(option.rect); size=self.iconSize().width()
            ix=content.right()-size if rtl else content.left()
            if not self.text(): ix=content.center().x()-size/2
            if self.symbol:
                # Keep SVG recoloring out of animation frames; paint-only text/surface motion.
                draw_icon(p,self.symbol,QRectF(ix,content.center().y()-size/2,size,size),t['accent'] if self.isChecked() else t['muted'])
            if self.text():
                text_rect=content.adjusted(0 if rtl else size+12,0,-size-12 if rtl else 0,0)
                p.setFont(self.font()); p.setPen(foreground)
                p.drawText(text_rect,(Qt.AlignmentFlag.AlignRight if rtl else Qt.AlignmentFlag.AlignLeft)|Qt.AlignmentFlag.AlignVCenter,
                    self.fontMetrics().elidedText(self.text(),Qt.TextElideMode.ElideRight,int(text_rect.width())))
        p.end()
    def recolor(self):
        if self.symbol: self.setIcon(icon(self.symbol,self.owner.tokens["on_primary"] if self.property("primary") else self.owner.tokens["accent"] if self.isChecked() else self.owner.tokens["muted"]))


class Symbol(QWidget):
    """Decorative vector beside a real text label; no duplicate spoken content."""
    def __init__(self,owner,name,size=24,color="blue"):
        super().__init__(); self.owner=owner; self.name=name; self.color=color; self.setFixedSize(size,size)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    def paintEvent(self,event):
        p=QPainter(self); draw_icon(p,self.name,QRectF(self.rect()).adjusted(1,1,-1,-1),self.owner.tokens[self.color]); p.end()


class PhoneArtwork(QWidget):
    """Premium generic handset cutout, not detected hardware metadata."""
    def __init__(self,owner,small=False):
        super().__init__(); self.owner=owner; self.small=small
        self.setFixedSize(36,64) if small else self.setFixedSize(112,214)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    def paintEvent(self,event):
        p=QPainter(self)
        if self.owner.high_contrast:
            draw_icon(p,"phone",QRectF(self.rect()).adjusted(4,4,-4,-4),self.owner.tokens["text"])
        else: paint_phone(p,QRectF(self.rect()))
        p.end()


class PairingArtwork(QWidget):
    """Static, responsive local-network illustration. No animation timers."""
    def __init__(self,owner):
        super().__init__(); self.owner=owner; self.setMinimumHeight(230); self.setMinimumWidth(0)
    def paintEvent(self,event):
        p=QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing); t=self.owner.tokens
        p.scale(self.width()/520,self.height()/260)
        if not self.owner.high_contrast:
            glow=QRadialGradient(QPointF(260,240),260)
            c=QColor(t["blue"]); c.setAlpha(28); glow.setColorAt(0,c); c.setAlpha(0); glow.setColorAt(1,c)
            p.fillRect(QRectF(0,0,520,260),glow)
            p.setPen(QPen(QColor(t["border"]),1)); p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QRectF(20,200,235,32)); p.drawEllipse(QRectF(357,203,130,23))
        if self.owner.high_contrast: draw_icon(p,"desktop",QRectF(40,95,200,120),t["text"])
        else: paint_laptop(p,QRectF(0,50,273,184))
        p.setPen(QPen(QColor(t["accent"]),2,Qt.PenStyle.DotLine)); p.drawLine(249,159,376,159)
        p.setBrush(QColor(t["surface"])); p.setPen(QPen(QColor(t["accent"]),1.5)); p.drawEllipse(QPointF(313,159),27,27)
        draw_icon(p,"wifi",QRectF(298,144,30,30),t["accent"])
        if self.owner.high_contrast: draw_icon(p,"phone",QRectF(387,56,67,152),t["text"])
        else: paint_phone(p,QRectF(372,40,104,183))
        p.end()


class TransferDelegate(QStyledItemDelegate):
    """Rich gallery/list paint on native QListWidget selection and accessibility."""
    def __init__(self,owner,recent=False,view=None):
        super().__init__(owner); self.owner=owner; self.recent=recent; self.view=view
    def paint(self,p,opt,index):
        w=self.owner; t=w.tokens; iid=index.data(Qt.ItemDataRole.UserRole); record=w.records.get(iid)
        if record is None: return
        p.save(); p.setClipRect(opt.rect); p.setRenderHint(QPainter.RenderHint.Antialiasing); p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        factor=w.preferences["text_scale"]/100; r=QRectF(opt.rect).adjusted(4,4,-4,-4)
        selected=bool(opt.state & QStyle.StateFlag.State_Selected)
        focused=bool(opt.state & QStyle.StateFlag.State_HasFocus)
        hover=self.view.hover_motion.weights.get(iid,0.) if self.view else float(bool(opt.state & QStyle.StateFlag.State_MouseOver))
        selection=self.view.selection_motion.weights.get(iid,float(selected)) if self.view else float(selected)
        p.setBrush(blend(blend(t['surface'],t['elevated'],hover),t['tint'],selection))
        p.setPen(QPen(QColor(t["accent"] if selected or focused else t["border"]),2 if selected or focused else 1)); p.drawRoundedRect(r,10,10)
        gallery=not self.recent and w.view.currentData()=="gallery"
        pad=(10 if self.recent else 12)*factor; font=w.font(); p.setFont(font); fm=p.fontMetrics(); line=fm.height()+4
        rtl=w.layoutDirection()==Qt.LayoutDirection.RightToLeft
        align=Qt.AlignmentFlag.AlignRight if rtl else Qt.AlignmentFlag.AlignLeft
        stage=record.get("stage","pending"); status="نُسخت على الهاتف" if stage=="copied" else "وصلت للهاتف" if stage=="received" else "بانتظار الوصول"
        size=f"{record['bytes']/1024:.0f} KiB"
        if gallery:
            image=QRectF(r.left()+pad,r.top()+pad,r.width()-pad*2,112*factor)
            text=QRectF(r.left()+pad,image.bottom()+10*factor,r.width()-pad*2,line)
        else:
            iw=82*factor if self.recent else 104*factor
            image=QRectF(r.right()-pad-iw if rtl else r.left()+pad,r.top()+pad,iw,r.height()-2*pad)
            text=QRectF(r.left()+pad if rtl else image.right()+pad,r.top()+pad,r.width()-iw-pad*3,line)
        clip=QPainterPath(); clip.addRoundedRect(image,7,7); p.setClipPath(clip)
        p.fillRect(image,QColor(t["canvas"]))
        thumb=record["thumb"]; fit=thumb.size().scaled(image.size().toSize(),Qt.AspectRatioMode.KeepAspectRatio)
        dest=QRectF(image.center().x()-fit.width()/2,image.center().y()-fit.height()/2,fit.width(),fit.height()); p.drawPixmap(dest,thumb,QRectF(thumb.rect())); p.setClipRect(opt.rect)
        def draw(text_value,rect,color,bold=False):
            f=w.font(); f.setBold(bold); p.setFont(f); p.setPen(QColor(color))
            p.drawText(rect,align|Qt.AlignmentFlag.AlignVCenter,p.fontMetrics().elidedText(text_value,Qt.TextElideMode.ElideRight,int(rect.width())))
        draw(record["name"],text,t["text"],True)
        if gallery:
            text.translate(0,line); draw(size+"  ·  "+record["time"],text,t["muted"])
            text.translate(0,line); draw(w.preferences["device_name"],text,t["muted"])
            text.translate(0,line); draw(status,text,t["accent"] if stage!="pending" else t["muted"])
        else:
            text.translate(0,line); draw(record["time"]+"  ·  "+size+"  ·  "+status,text,t["accent"] if stage!="pending" else t["muted"])
        p.restore()


class Toggle(QCheckBox):
    def hitButton(self, pos): return self.rect().contains(pos)
    def __init__(self, name, owner, checked=False):
        super().__init__(); self.owner=owner
        self.setAccessibleName(name); self.setToolTip(name); self.setChecked(checked)
        self.setFixedSize(52,32); self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.thumb=MotionValue(self,owner,float(checked)); self.animation=self.thumb.animation
        self.interaction=Interaction(self,owner); self.toggled.connect(self._changed)
    @property
    def position(self): return self.thumb.value
    def setChecked(self,on):
        super().setChecked(on)
        # Draft/quick controls also sync when native signals are blocked.
        if hasattr(self,'thumb'): self._changed(self.isChecked())
    def _changed(self,on):
        self.thumb.to(float(on),TIMING['toggle'])
    def settle_motion(self): self.thumb.snap(float(self.isChecked())); self.interaction.settle(clear=True)
    def mouseMoveEvent(self,e): super().mouseMoveEvent(e); self.interaction.sync_press()
    def mouseReleaseEvent(self,e): super().mouseReleaseEvent(e); self.interaction.sync_press()
    def hideEvent(self,e): self.settle_motion(); super().hideEvent(e)
    def paintEvent(self,e):
        p=QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing); t=self.owner.tokens
        h=self.interaction.hover.value; press=self.interaction.press.value
        track=blend(t['elevated'],t['accent'],self.position)
        outline=blend(t['control'],t['accent'],self.position)
        if self.isEnabled(): outline=blend(outline,t['text'],h*.15)
        else: track=QColor(t['surface']); outline=QColor(t['border']); h=press=0
        r=QRectF(3,6,46,22); p.setPen(QPen(outline,1.4)); p.setBrush(track); p.drawRoundedRect(r,11,11)
        p.setPen(Qt.PenStyle.NoPen); p.setBrush(contrast_ink(track,t['text'],t['on_accent']) if self.isEnabled() else QColor(t['muted']))
        width=14+3*press+h
        rtl=self.layoutDirection()==Qt.LayoutDirection.RightToLeft
        position=1-self.position if rtl else self.position
        p.drawRoundedRect(QRectF(7+24*position-(width-14)/2,10,width,14),7,7)
        if self.hasFocus(): p.setPen(QPen(QColor(t["accent"]),2)); p.setBrush(Qt.BrushStyle.NoBrush); p.drawRoundedRect(QRectF(1,2,50,28),13,13)
        p.end()


class ComboBox(QComboBox):
    """Native combo semantics with a theme-safe, visible dropdown affordance."""
    def __init__(self, owner):
        super().__init__(); self.owner=owner; self.interaction=Interaction(self,owner)
    def settle_motion(self): self.interaction.settle(clear=True)
    def paintEvent(self, event):
        super().paintEvent(event)
        p=QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        h=self.interaction.hover.value if self.isEnabled() else 0
        if h:
            c=QColor(self.owner.tokens['accent']); c.setAlphaF(.65*h)
            p.setPen(QPen(c,1.3)); p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(QRectF(self.rect()).adjusted(1,1,-1,-1),8,8)
        p.setPen(QPen(QColor(self.owner.tokens["text"] if self.isEnabled() else self.owner.tokens["muted"]),1.7,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap,Qt.PenJoinStyle.RoundJoin))
        x=14 if self.layoutDirection()==Qt.LayoutDirection.RightToLeft else self.width()-14
        y=self.height()/2
        path=QPainterPath(QPointF(x-4,y-2)); path.lineTo(x,y+2); path.lineTo(x+4,y-2)
        p.drawPath(path); p.end()


class Surface(QFrame):
    def __init__(self, layout=None, elevated=False):
        super().__init__(); self.setObjectName("surface"); self.setProperty("elevated",elevated)
        if layout: self.setLayout(layout)


class ImageCanvas(QWidget):
    def __init__(self, owner):
        super().__init__(); self.owner=owner; self.pixmap=QPixmap(); self.message="صورتك القادمة تبدأ هنا"
        self.progress=1.0; self.setMinimumHeight(240); self.setMinimumWidth(0)
        self.setAccessibleName("معاينة الصورة المحددة")
        self.animation=QVariantAnimation(self); self.animation.setDuration(MOTION["capture"])
        self.animation.setEasingCurve(QEasingCurve.Type.OutCubic); self.animation.valueChanged.connect(self._value)
    def _value(self,v): self.progress=float(v); self.update()
    def setPixmap(self,pix,animate=False):
        self.pixmap=pix; self.animation.stop(); self.progress=1
        if animate and self.owner.motion_allowed() and self.isVisible():
            self.animation.setStartValue(0.0); self.animation.setEndValue(1.0); self.animation.start()
        self.update()
    def clear(self): self.animation.stop(); self.pixmap=QPixmap(); self.progress=1; self.update()
    def setText(self,t): self.message=t; self.update()
    def hideEvent(self,e): self.animation.stop(); self.progress=1; super().hideEvent(e)
    def paintEvent(self,e):
        p=QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing); t=self.owner.tokens
        r=QRectF(self.rect()).adjusted(1,1,-1,-1); p.setPen(QPen(QColor(t["border"]),1)); p.setBrush(QColor(t["canvas"])); p.drawRoundedRect(r,12,12)
        if self.pixmap.isNull():
            draw_icon(p,"image",QRectF(r.center().x()-22,r.center().y()-64,44,44),t["muted"])
            p.setPen(QColor(t["text"])); p.drawText(r.adjusted(20,10,-20,15),Qt.AlignmentFlag.AlignCenter,self.message)
            p.setPen(QColor(t["muted"])); p.drawText(r.adjusted(20,85,-20,0),Qt.AlignmentFlag.AlignCenter,"Win + Shift + S")
        else:
            bounds=r.adjusted(5,5,-5,-5); fit=self.pixmap.size().scaled(bounds.size().toSize(),Qt.AspectRatioMode.KeepAspectRatio)
            scale=.97+.03*self.progress; width,height=fit.width()*scale,fit.height()*scale
            dest=QRectF(bounds.center().x()-width/2,bounds.center().y()-height/2,width,height)
            p.setOpacity(.35+.65*self.progress); p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            clip=QPainterPath(); clip.addRoundedRect(bounds,9,9); p.setClipPath(clip)
            p.drawPixmap(dest,self.pixmap,QRectF(self.pixmap.rect())); p.setClipping(False); p.setOpacity(1)
            if self.progress<1:
                c=QColor(t["accent"]); c.setAlphaF((1-self.progress)*.5); p.setPen(QPen(c,2)); p.setBrush(Qt.BrushStyle.NoBrush); p.drawRoundedRect(r,12,12)
        p.end()


class TransferPath(QWidget):
    """A receipt-driven signature animation, never simulated network progress."""
    def __init__(self,owner):
        super().__init__(); self.owner=owner; self.setFixedHeight(116)
        self.progress=1.0; self.connected=False; self.success=False; self.thumb=QPixmap()
        self.receipt_id = ""
        self.pulse=0.0; self.pulse_animation=QVariantAnimation(self); self.pulse_animation.setDuration(MOTION["pulse"])
        self.pulse_animation.valueChanged.connect(self._pulse)
        self.animation=QVariantAnimation(self); self.animation.setDuration(MOTION["transfer"])
        self.animation.finished.connect(self.finish_receipt)
        self.animation.setEasingCurve(QEasingCurve.Type.InOutCubic); self.animation.valueChanged.connect(self._value)
    def _value(self,v): self.progress=float(v); self.update()
    def _pulse(self,v): self.pulse=float(v); self.update()
    def connection(self,on):
        if on==self.connected: return
        self.connected=on; self.pulse_animation.stop(); self.pulse=0
        if on and self.owner.motion_allowed() and self.isVisible():
            self.pulse_animation.setStartValue(1.0); self.pulse_animation.setEndValue(0.0); self.pulse_animation.start()
        self.update()
    def finish_receipt(self):
        self.animation.stop()
        self.progress = 1
        self.thumb = QPixmap()
        self.update()

    def reset_receipt(self):
        self.finish_receipt()
        self.receipt_id = ""
        self.success = False

    def receipt(self, thumb, iid=""):
        self.finish_receipt()
        self.receipt_id = iid
        self.success = True
        if self.owner.motion_allowed() and self.isVisible():
            self.thumb = thumb
            self.animation.setStartValue(0.0)
            self.animation.setEndValue(1.0)
            self.animation.start()

    def hideEvent(self,e):
        self.finish_receipt()
        self.pulse_animation.stop()
        self.pulse = 0
        super().hideEvent(e)

    def paintEvent(self,e):
        p=QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing); t=self.owner.tokens
        left,right=QPointF(37,self.height()/2),QPointF(self.width()-37,self.height()/2)
        if self.pulse:
            c=QColor(t["accent"]); c.setAlphaF(.5*self.pulse); p.setPen(QPen(c,1.5)); p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(right,29+6*(1-self.pulse),29+6*(1-self.pulse))
        path=QPainterPath(left+QPointF(22,0)); path.cubicTo(self.width()*.38,left.y()-9,self.width()*.62,left.y()+9,right.x()-20,right.y())
        p.setPen(QPen(QColor(t["control"]),1.2,Qt.PenStyle.DashLine)); p.drawPath(path)
        for pos,name in ((left,"desktop"),(right,"phone")):
            if name=="phone" and not self.owner.high_contrast:
                paint_phone(p,QRectF(pos.x()-18,pos.y()-30,36,60))
            else:
                p.setPen(QPen(QColor(t["border"]),1)); p.setBrush(QColor(t["elevated"])); p.drawRoundedRect(QRectF(pos.x()-26,pos.y()-26,52,52),10,10)
                draw_icon(p,name,QRectF(pos.x()-15,pos.y()-15,30,30),t["accent"] if self.connected else t["muted"])
        center=QPointF(self.width()/2,left.y())
        p.setPen(QPen(QColor(t["border"]),1)); p.setBrush(QColor(t["surface"])); p.drawEllipse(center,23,23)
        draw_icon(p,"wifi",QRectF(center.x()-13,center.y()-13,26,26),t["accent"] if self.connected else t["muted"])
        if self.progress<1 and not self.thumb.isNull():
            pos=path.pointAtPercent(self.progress); p.setBrush(QColor(t["surface"])); p.setPen(QPen(QColor(t["accent"]),1.5))
            p.drawRoundedRect(QRectF(pos.x()-21,pos.y()-15,42,30),5,5); p.drawPixmap(QRectF(pos.x()-18,pos.y()-12,36,24),self.thumb,QRectF(self.thumb.rect()))
        elif self.success and self.connected: draw_icon(p,"check",QRectF(right.x()+9,right.y()+13,18,18),t["accent"],2.4)
        p.end()


def stylesheet(t, pt):
    return f'''
    QWidget {{ color:{t['text']}; font-family:"Segoe UI", "Noto Sans Arabic", sans-serif; font-size:{pt}pt; }}
    QMainWindow {{ background:{t['bg']}; }}
    QWidget#shell {{ background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 {t['sidebar']},stop:0.35 {t['bg']},stop:1 {t['bg']}); }}
    QWidget#sidebar {{ background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 {t['elevated']},stop:0.45 {t['sidebar']},stop:1 {t['bg']}); border-left:1px solid {t['border']}; }}
    QWidget#page, QWidget#transparent, QScrollArea, QScrollArea>QWidget>QWidget {{ background:transparent; }}
    QLabel {{ background:transparent; }}
    QWidget#pair_state {{ background:{t['tint']}; border:1px solid {t['border']}; border-radius:10px; }}
    QLabel#qr_panel {{ background:{t['canvas']}; border:1px solid {t['border']}; border-radius:12px; padding:12px; }}
    QWidget#setting_row {{ background:transparent; border-bottom:1px solid {t['border']}; }}
    QLabel[role="muted"] {{ color:{t['muted']}; }}
    QLabel[role="eyebrow"] {{ color:{t['accent']}; font-size:{pt-1}pt; font-weight:600; }}
    QLabel[role="title"] {{ font-size:{pt*2.05}pt; font-weight:700; }}
    QLabel[role="section"] {{ font-size:{pt*1.28}pt; font-weight:600; }}
    QLabel[role="rowtitle"] {{ font-weight:600; }}
    QLabel[role="caption"] {{ color:{t['muted']}; font-size:{pt-0.5}pt; }}
    QLabel[role="metric"] {{ font-size:{pt*1.65}pt; font-weight:600; }}
    QLabel#status {{ background:{t['tint']}; color:{t['accent']}; border:1px solid {t['border']}; border-radius:8px; padding:5px 9px; font-size:{pt-0.5}pt; }}
    QLabel#feedback {{ background:transparent; color:{t['muted']}; border-bottom:1px solid {t['border']}; padding:4px 2px 9px; }}
    QFrame#surface {{ background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 {t['surface']},stop:1 {t['bg']}); border:1px solid {t['border']}; border-radius:12px; }}
    QFrame#surface[elevated="true"] {{ background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 {t['elevated']},stop:1 {t['surface']}); }}
    QPushButton {{ background:{t['elevated']}; border:1px solid {t['control']}; border-radius:9px; padding:8px 12px; }}
    QPushButton:hover {{ background:{t['tint']}; }}
    QPushButton:pressed {{ background:{t['border']}; }}
    QPushButton:focus {{ border:2px solid {t['accent']}; padding:7px 11px; }}
    QPushButton[primary="true"] {{ background:{t['primary']}; color:{t['on_primary']}; border-color:{t['primary']}; font-weight:600; }}
    QPushButton[primary="true"]:pressed {{ border-color:{t['text']}; }}
    QPushButton[nav="true"] {{ background:transparent; border:1px solid transparent; text-align:right; padding:12px; font-weight:500; }}
    QPushButton[nav="true"]:checked {{ background:{t['elevated']}; color:{t['accent']}; border-right:3px solid {t['accent']}; }}
    QPushButton[nav="true"]:focus {{ border:2px solid {t['accent']}; }}
    QPushButton[danger="true"] {{ color:{t['danger']}; }}
    QPushButton[quiet="true"] {{ background:transparent; border:1px solid {t['border']}; }}
    QPushButton[settingnav="true"] {{ background:transparent; text-align:right; border:1px solid transparent; padding:12px; }}
    QPushButton[settingnav="true"]:checked {{ background:{t['elevated']}; color:{t['accent']}; border-right:3px solid {t['accent']}; }}
    QPushButton[settingnav="true"]:focus {{ border:2px solid {t['accent']}; }}
    QPushButton:disabled {{ color:{t['muted']}; background:{t['surface']}; border-color:{t['border']}; }}
    QComboBox, QLineEdit {{ background:{t['surface']}; border:1px solid {t['control']}; border-radius:8px; padding:8px 10px; min-height:22px; selection-background-color:{t['accent']}; selection-color:{t['on_accent']}; }}
    QComboBox:focus, QLineEdit:focus {{ border:2px solid {t['accent']}; padding:7px 9px; }}
    QComboBox::drop-down {{ border:0; width:24px; }}
    QComboBox::down-arrow {{ image:none; width:0; height:0; }}
    QComboBox QAbstractItemView {{ background:{t['surface']}; color:{t['text']}; selection-background-color:{t['tint']}; selection-color:{t['text']}; }}
    QScrollArea {{ border:0; }}
    QListWidget {{ background:transparent; border:0; outline:0; }}
    QListWidget::item {{ background:{t['surface']}; border:1px solid {t['border']}; border-radius:10px; padding:8px; margin:4px; }}
    QListWidget::item:selected {{ background:{t['tint']}; border:2px solid {t['accent']}; color:{t['text']}; padding:7px; }}
    QListWidget::item:focus {{ border:2px solid {t['accent']}; }}
    QListWidget#recent_history::item {{ padding:6px; margin:3px; }}
    QListWidget#recent_history::item:selected {{ padding:5px; }}
    QMenu {{ background:{t['surface']}; color:{t['text']}; border:1px solid {t['control']}; padding:6px; }}
    QMenu::item {{ padding:9px 20px; border-radius:6px; }}
    QMenu::item:selected {{ background:{t['tint']}; }}
    QMenu::item:disabled {{ color:{t['muted']}; }}
    QToolTip {{ background:{t['elevated']}; color:{t['text']}; border:1px solid {t['control']}; padding:8px; }}
    QScrollBar:vertical {{ background:transparent; width:10px; margin:4px; }}
    QScrollBar::handle:vertical {{ background:{t['control']}; min-height:30px; border-radius:3px; }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height:0; }}
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background:transparent; }}
    QScrollBar:horizontal {{ height:10px; background:transparent; }}
    QScrollBar::handle:horizontal {{ background:{t['control']}; min-width:30px; border-radius:3px; }}
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width:0; }}
    QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{ background:transparent; }}
    '''
