from io import BytesIO
from pathlib import Path
from PIL import Image
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QBuffer,QIODevice
from app import brand_icon
app=QApplication([])
icon=brand_icon(256).pixmap(256,256)
buf=QBuffer();buf.open(QIODevice.OpenModeFlag.WriteOnly);icon.save(buf,'PNG')
Image.open(BytesIO(bytes(buf.data()))).save(Path(__file__).with_name('app.ico'),format='ICO',sizes=[(16,16),(32,32),(48,48),(64,64),(128,128),(256,256)])
