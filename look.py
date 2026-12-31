"""What all windows of the overlay share: colours, letters, and the see-through window itself."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import QWidget

import screen

# White on black, and blood red for every line: what is framed or divided in red belongs together. No colour stands for
# itself; green is good, light red is a warning.
BRIGHT, TEXT, SOFT, DIM = QColor("#ffffff"), QColor("#f1f1f3"), QColor("#d0d0d5"), QColor("#9d9da6")
BLOOD, LIVE, FAINT = QColor("#a51320"), QColor("#e5283a"), QColor(178, 20, 34, 105)       # a frame; what is chosen or under the mouse; a dividing line
WARN, PANEL, EDGE = QColor("#ff858d"), QColor(11, 11, 13, 238), BLOOD
BACK, TILE, TILE_EDGE = QColor(12, 12, 14, 248), QColor(24, 24, 28), QColor(98, 22, 31)
HOT, PRESSED = QColor(60, 13, 20), QColor(108, 18, 29)
SHORT = {"divine": "div", "exalted": "ex", "chaos": "c"}
TAGS = {"deadly": QColor("#ff5a67"), "careful": QColor("#f0e2a0"), "fine": DIM, "good": QColor("#8fc98a"),
        "take it": BRIGHT, "have it": QColor("#8fc98a"), "amulet only": QColor("#7fc4ff")}
FLAGS = (Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool
         | Qt.WindowType.WindowDoesNotAcceptFocus | Qt.WindowType.NoDropShadowWindowHint)


large = False       # chosen by the player: larger letters, for those who watch a stream of it


def zoom():
    return 1.5 if large else 1.0


def font(px, bold=False):
    f = QFont("Segoe UI")
    f.setPixelSize(max(9, round(px)))
    f.setWeight(QFont.Weight.DemiBold if bold else QFont.Weight.Normal)
    return f


class Glass(QWidget):
    """A see-through window that never takes focus and stays out of our own pictures."""

    def __init__(self, clickable, flags=FLAGS):
        super().__init__(None, flags if clickable else flags | Qt.WindowType.WindowTransparentForInput)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)

    def showEvent(self, e):
        screen.hide_from_capture(self.winId())
        super().showEvent(e)

    def place(self, x, y, w, h):
        self.setGeometry(round(x), round(y), round(w), round(h))
