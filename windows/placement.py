"""Initial placement only, in Qt logical coordinates (including non-primary screens)."""
from PySide6.QtCore import QSize
from PySide6.QtGui import QCursor, QGuiApplication


def initial_size(area, frame_extra):
    room = area.size() - frame_extra
    preferred = QSize(round(area.width() * .92), round(area.height() * .90))
    return (preferred.boundedTo(QSize(1280, 860))
            .expandedTo(QSize(820, 620)).boundedTo(room).expandedTo(QSize(1, 1)))


def position_window(window):
    screen = QGuiApplication.screenAt(QCursor.pos()) or window.screen()
    if screen is None:
        return
    window.setScreen(screen)
    window.winId()  # Obtain platform-specific frame margins before first show.
    area = screen.availableGeometry()
    extra = window.frameGeometry().size() - window.size()
    size = initial_size(area, extra)
    window.setMinimumSize(window.minimumSize().boundedTo(size))
    window.resize(size)
    frame = window.frameGeometry()
    frame.moveCenter(area.center())
    window.move(frame.topLeft())
