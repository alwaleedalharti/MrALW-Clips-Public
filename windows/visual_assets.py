"""Local, bundled artwork and themeable Microsoft Fluent System Icons.

No network asset loading. Static SVG renderers and one phone pixmap are cached.
"""
from functools import lru_cache
from pathlib import Path
import sys
from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QPixmap
from PySide6.QtSvg import QSvgRenderer

ASSETS = (Path(sys._MEIPASS) / 'assets') if getattr(sys, 'frozen', False) else Path(__file__).parent / 'assets'

@lru_cache(maxsize=128)
def renderer(name, color):
    data=(ASSETS/'icons'/(name+'.svg')).read_text(encoding='utf-8')
    data=data.replace('#212121',color).replace('currentColor',color)
    svg=QSvgRenderer(QByteArray(data.encode('utf-8')))
    if not svg.isValid(): raise ValueError('Invalid bundled icon: '+name)
    return svg

def paint_icon(painter,name,rect,color):
    painter.save()
    renderer(name,color).render(painter,rect)
    painter.restore()

@lru_cache(maxsize=1)
def phone_pixmap():
    pix=QPixmap(str(ASSETS/'phone.webp'))
    if pix.isNull(): raise RuntimeError('Bundled phone artwork is unavailable')
    return pix

def paint_phone(painter,rect):
    pix=phone_pixmap()
    fit=pix.size().scaled(rect.size().toSize(),Qt.AspectRatioMode.KeepAspectRatio)
    target=QRectF(rect.center().x()-fit.width()/2,rect.center().y()-fit.height()/2,fit.width(),fit.height())
    painter.setRenderHint(painter.RenderHint.SmoothPixmapTransform)
    painter.drawPixmap(target,pix,QRectF(pix.rect()))

@lru_cache(maxsize=1)
def laptop_pixmap():
    pix=QPixmap(str(ASSETS/'laptop.webp'))
    if pix.isNull(): raise RuntimeError('Bundled laptop artwork is unavailable')
    return pix

def paint_laptop(painter,rect):
    pix=laptop_pixmap(); fit=pix.size().scaled(rect.size().toSize(),Qt.AspectRatioMode.KeepAspectRatio)
    target=QRectF(rect.center().x()-fit.width()/2,rect.center().y()-fit.height()/2,fit.width(),fit.height())
    painter.setRenderHint(painter.RenderHint.SmoothPixmapTransform); painter.drawPixmap(target,pix,QRectF(pix.rect()))
