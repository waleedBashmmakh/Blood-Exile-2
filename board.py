"""What the windows with pictures share: the adviser's and the one for prices. Everything is painted by hand; what can
be clicked or explained is a zone. Words stand at the bottom, for what the mouse points at.

A click counts when the button is let go on the same thing, so a slip can be taken back. What the mouse is on is looked
up again after every change, and while something is on its way a light runs along the top.

Such a window leaves the keyboard to the game until the player clicks into its text field.
"""
import json
import re
import time
import zipfile
from ctypes import wintypes
from pathlib import Path

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QFontMetricsF, QGuiApplication, QKeySequence, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QTextCharFormat, QTextLayout, QTextOption
from PySide6.QtWidgets import QLineEdit

from look import BACK, BLOOD, BRIGHT, DIM, EDGE, FAINT, FLAGS, HOT, LIVE, PRESSED, SOFT, TEXT, TILE, TILE_EDGE, WARN, Glass, font

GOOD = QColor("#8fc98a")
CENTER, LEFT, RIGHT, MIDDLE = Qt.AlignmentFlag.AlignCenter, Qt.AlignmentFlag.AlignLeft, Qt.AlignmentFlag.AlignRight, Qt.AlignmentFlag.AlignVCenter


class Words:
    """A text that wraps, with parts in other colours."""

    def __init__(self, text, f, color, width, marks=(), right=False):
        self.lay = QTextLayout(text.replace("\n", "\u2028"), f)
        opt = QTextOption(Qt.AlignmentFlag.AlignRight if right else Qt.AlignmentFlag.AlignLeft)
        opt.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        self.lay.setTextOption(opt)
        formats = []
        for at, long, c in ((0, len(text), color), *marks):
            r = QTextLayout.FormatRange()
            r.start, r.length = at, long
            r.format = QTextCharFormat()
            r.format.setForeground(c)
            formats.append(r)
        self.lay.setFormats(formats)
        self.lay.beginLayout()
        self.height = 0.0
        while (line := self.lay.createLine()).isValid():
            line.setLineWidth(max(20, width))
            line.setPosition(QPointF(0, self.height))
            self.height += line.height()
        self.lay.endLayout()

    def draw(self, p, x, y):
        self.lay.draw(p, QPointF(x, y))


class Icons:
    """The pictures of crafting items, read when first needed."""

    def __init__(self):
        self.made, self.zip, self.names = {}, None, {}

    def get(self, name):
        if name not in self.made:
            if self.zip is None:
                self.zip = zipfile.ZipFile(Path(__file__).parent / "data" / "craft_icons.zip")
                self.names = json.loads(self.zip.read("names.json"))
            pm = QPixmap()
            if name in self.names:
                pm.loadFromData(self.zip.read(self.names[name]))
            self.made[name] = pm
        return self.made[name]


def amount(n):
    """How many, as a player would say it."""
    return f"{n:,.0f}" if n >= 9.5 else f"{n:.0f}" if n >= 1.95 or abs(n - 1) < .06 else f"{n:.1f}" if n >= .1 else "<0.1"


class Field(QLineEdit):
    """A line to write in that also takes a pasted picture."""
    pasted = Signal(object)

    def keyPressEvent(self, e):
        if not (e.matches(QKeySequence.StandardKey.Paste) and self.picture()):
            super().keyPressEvent(e)

    def picture(self):
        """Takes the picture in the clipboard, if there is one; a browser puts its address beside it as text."""
        board = QGuiApplication.clipboard()
        data = board.mimeData()
        if not data or not data.hasImage() or data.hasText() and not re.match(r"\s*(https?:|data:|file:|$)", data.text()):
            return False
        self.pasted.emit(board.image())
        return True


class Board(Glass):
    """The base of both windows. A window says what it shows in _draw, which returns the height it needs, and what a
    click does in _do(action, right button)."""
    WIDE, LOW, HINT = 620, 250, ""
    moved = Signal(object)
    closed = Signal()
    left = Signal()
    sized = Signal(float)           # how large the player drew it with the corner; 0: the usual size again

    def __init__(self, icons=None):
        super().__init__(True, FLAGS & ~Qt.WindowType.WindowDoesNotAcceptFocus)
        self.s, self.icons = .9, icons or Icons()
        self.say, self.say_bad, self.over, self.zones, self.drag = "", False, None, [], None
        self.down = self.grip = None                # what the button went down on; where, when that was nothing: the window can be dragged by it
        self.waits = QTimer(self, interval=33)      # moves the light while something is on its way
        self.waits.timeout.connect(self.update)
        self.area, self.shrunk, self.rows = None, 0, 3
        self.pull, self.want = None, 0.0            # the corner is being dragged: from where, and the size then; what it comes to
        self.pulls = QTimer(self, singleShot=True, interval=15)         # one drawing for several moves of the mouse
        self.pulls.timeout.connect(self._pulled)
        self.setMouseTracking(True)
        self.field = Field(self)
        self.hush = QTimer(self, singleShot=True, interval=6000)
        self.hush.timeout.connect(lambda: self.tell(""))

    def hint(self):
        """The words at the bottom while the mouse points at nothing."""
        return self.HINT

    def loading(self):
        """Whether something is on its way."""
        return False

    def _place_field(self):
        """Where the text field is, and what it says while it is empty."""
        self.field.hide()

    def _letters(self):
        s = self.s
        self.field.setFont(font(16 * s))
        self.field.setStyleSheet(f"QLineEdit {{ background: #18181c; color: {TEXT.name()}; border: 1px solid {TILE_EDGE.name()}; border-radius: {round(6 * s)}px;"
                                 f" padding: 0 {round(10 * s)}px; selection-background-color: {BLOOD.name()}; }} QLineEdit:focus {{ border-color: {LIVE.name()}; }}")

    def _text(self, p, box, text, px, color=TEXT, align=LEFT, bold=False):
        f = font(px * self.s, bold)
        p.setFont(f)
        p.setPen(color)
        p.drawText(box, align | MIDDLE if align in (LEFT, RIGHT) else align, QFontMetricsF(f).elidedText(text, Qt.TextElideMode.ElideRight, box.width()))

    def _long(self, text, px, bold=False):
        return QFontMetricsF(font(px * self.s, bold)).horizontalAdvance(text)

    def _zone(self, box, action="", tip=""):
        z = (QRectF(box), action, tip)
        if self.over and self.over[1] == action and self.over[0] == z[0]:
            self.over = z
        self.zones.append(z)
        return self.over is z

    def _chip(self, p, x, y, text, action, tip, color=TEXT, edge=None, wide=0, px=14):
        """A small sign that can be clicked. Returns its width."""
        s, edge = self.s, edge or (BLOOD if color == BRIGHT else TILE_EDGE)
        w = wide or self._long(text, px) + 20 * s
        box = QRectF(x, y, w, 27 * s)
        hot = self._zone(box, action, tip)
        p.setPen(QPen(LIVE if hot and action else edge, 1))
        p.setBrush(PRESSED if hot and self.down == action != "" else HOT if hot and action else TILE)
        p.drawRoundedRect(box, 6 * s, 6 * s)
        self._text(p, box.adjusted(8 * s, 0, -8 * s, 0), text, px, color, CENTER)
        return w

    def _tile(self, p, box, items, count="", glow=None):
        """An item's picture in a frame, the omens for it small in the corner."""
        s = self.s
        p.setPen(QPen(glow or TILE_EDGE, 1.6 if glow else 1))
        p.setBrush(TILE)
        p.drawRoundedRect(box, 7 * s, 7 * s)
        name = items[0] if items else ""
        self._picture(p, box.adjusted(5 * s, 5 * s, -5 * s, -5 * s), name)
        rank = self._rank(name)
        if rank:
            self._badge(p, box.left() + 3 * s, box.top() + 3 * s, rank, BRIGHT, box.height())
        side = box.height() * .48
        for k, omen in enumerate(items[1:3]):
            small = QRectF(box.right() - side + 5 * s, box.bottom() - side + 5 * s - k * side * .8, side, side)
            p.setPen(QPen(LIVE, 1.3))
            p.setBrush(QColor(16, 16, 19))
            p.drawEllipse(small)
            self._picture(p, small.adjusted(3 * s, 3 * s, -3 * s, -3 * s), omen)
        if count:
            self._badge(p, box.left() + 3 * s, box.bottom() - box.height() * .30, count, TEXT, box.height())

    @staticmethod
    def _rank(name):
        """Greater and Perfect orbs have the picture of the plain one."""
        return "II" if name.startswith("Greater ") and "Orb" in name else "III" if name.startswith("Perfect ") and "Orb" in name else ""

    def _badge(self, p, x, y, text, color, tall):
        s = self.s
        px = max(11, min(17, tall / s * .2))
        w = self._long(text, px, True) + 8 * s
        box = QRectF(x, y, w, px * 1.35 * s)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(6, 6, 8, 215))
        p.drawRoundedRect(box, 4 * s, 4 * s)
        self._text(p, box, text, px, color, CENTER, True)

    def _picture(self, p, box, name):
        pm = self.icons.get(name) if name else QPixmap()
        if not pm.isNull():
            p.drawPixmap(box, pm, QRectF(pm.rect()))
        elif name:
            self._text(p, box, "".join(w[0] for w in name.split()[:3]), box.height() / self.s * .34, SOFT, CENTER, True)

    def _sign(self, p, box, kind, color):
        """Pictures of our own: a new base, a bench, the end."""
        c, r = box.center(), box.height() * .3
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(color, max(1.6, r * .16), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        if kind == "done":
            path = QPainterPath(QPointF(c.x() - r * .8, c.y()))
            path.lineTo(c.x() - r * .2, c.y() + r * .6)
            path.lineTo(c.x() + r * .9, c.y() - r * .6)
            p.drawPath(path)
        elif kind in ("again", "base"):
            path = QPainterPath()
            ring = QRectF(c.x() - r * .8, c.y() - r * .8, r * 1.6, r * 1.6)
            path.arcMoveTo(ring, 60)
            path.arcTo(ring, 60, -290)
            p.drawPath(path)
            end = path.pointAtPercent(0)
            p.drawLine(end, end + QPointF(-r * .1, -r * .5))
            p.drawLine(end, end + QPointF(-r * .52, r * .06))
            if kind == "base":
                p.setBrush(color)
                p.drawEllipse(c, r * .16, r * .16)
        elif kind == "well":
            for k in range(3):
                p.drawArc(QRectF(c.x() - r * (1 - k * .3), c.y() - r * (1 - k * .3), 2 * r * (1 - k * .3), 2 * r * (1 - k * .3)), (40 + 120 * k) * 16, 230 * 16)
        else:                               # the anvil of the bench
            path = QPainterPath(QPointF(c.x() - r, c.y() - r * .5))
            for x, y in ((r, -.5), (r * .55, .05), (r * .25, .1), (r * .4, .7), (-r * .4, .7), (-r * .25, .1), (-r * .6, 0)):
                path.lineTo(c.x() + x, c.y() + y * r)
            path.closeSubpath()
            p.drawPath(path)

    def _chance(self, p, box, chance):
        """A bar, and the number on it."""
        s = self.s
        color = GOOD if chance > .5 else BRIGHT if chance > .12 else WARN
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 22))
        p.drawRoundedRect(box, box.height() / 2, box.height() / 2)
        p.setBrush(color)
        p.drawRoundedRect(QRectF(box.x(), box.y(), max(box.height(), box.width() * chance), box.height()), box.height() / 2, box.height() / 2)
        return color

    def _head(self, p, left, y, w, text, right=""):
        s = self.s
        self._rule(p, left, y, w - 2 * left)
        self._text(p, QRectF(left, y + 5 * s, w - 2 * left, 22 * s), text, 13, BRIGHT, bold=True)
        self._text(p, QRectF(left, y + 5 * s, w - 2 * left, 22 * s), right, 13, DIM, RIGHT)
        return y + 31 * s

    @staticmethod
    def _rule(p, x, y, wide, color=FAINT):
        """A line between two parts."""
        p.setPen(QPen(color, 1))
        p.drawLine(QPointF(x, round(y) + .5), QPointF(x + wide, round(y) + .5))

    def tell(self, text, bad=False):
        self.say, self.say_bad = text, bad
        if text:
            self.hush.start()
        self.update()

    def type(self):
        self.activateWindow()
        self.raise_()
        self.field.setFocus()
        self.field.selectAll()

    def _at(self, pos):
        hit = [z for z in self.zones if z[0].contains(pos)]
        return min(hit, key=lambda z: z[0].width() * z[0].height()) if hit else None

    # ---------- its size ----------
    def _corner(self):
        """Where the window is taken to make it larger or smaller."""
        c = max(20, 20 * self.s)
        return QRectF(self.width() - c, self.height() - c, c, c)

    def _draw_corner(self, p):
        c = self._corner()
        hot = self._zone(c, "", "Drag this corner to change the size. Double-click it for the usual size.") or self.pull
        p.setPen(QPen(LIVE if hot else SOFT, 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        for k in (6, 10.5, 15):
            p.drawLine(QPointF(c.right() - k, c.bottom() - 4), QPointF(c.right() - 4, c.bottom() - k))

    def _pulled(self):
        """Draws it as large as the corner says."""
        if abs(self.want - self.s) > .002:
            self.style(self.want, self.area)
            self.fit()

    def _pull_to(self, here):
        at, s, w, h = self.pull
        most = 9.0
        if self.area:                               # the upper left stays where it is, and the whole window on the screen
            x, y, wide, tall = self.area
            most = min((x + wide - self.x()) / w, (y + tall - 4 - self.y()) / h, tall / 900 / s)
        d = here - at
        self.want = max(.5, s * min(((w + d.x()) / w + (h + d.y()) / h) / 2, max(most, .1)))
        if not self.pulls.isActive():
            self.pulls.start()

    def _sized_by_wheel(self, e):
        """Ctrl and the wheel change the size as well."""
        if not (e.modifiers() | QGuiApplication.queryKeyboardModifiers()) & Qt.KeyboardModifier.ControlModifier:
            return False
        s = self.s * (1.07 if e.angleDelta().y() > 0 else 1 / 1.07)
        self.want = max(.5, min(s, self.area[3] / 900 if self.area else 9.0))
        self._pulled()
        self.sized.emit(self.want)
        return True

    def wheelEvent(self, e):
        self._sized_by_wheel(e)

    def mouseDoubleClickEvent(self, e):
        if self._corner().contains(e.position()):
            self.sized.emit(0.0)
        else:
            self.mousePressEvent(e)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self._corner().contains(e.position()):
            self.pull, self.want = (e.globalPosition().toPoint(), self.s, self.width(), self.height()), self.s
            return
        z = self._at(e.position())
        self.down = z[1] if z and z[1] else None
        self.grip = None if self.down else e.globalPosition().toPoint()
        self.update()

    def mouseMoveEvent(self, e):
        here = e.globalPosition().toPoint()
        if self.pull:
            self._pull_to(here)
            return
        if self.drag is None and self.grip is not None and (here - self.grip).manhattanLength() > 6:
            self.drag = self.grip - self.pos()
        if self.drag is not None:
            self.move(here - self.drag)
            return
        self._follow(e.position())

    def _follow(self, at=None):
        """What the mouse is on, also when the window changed under it."""
        if at is None:
            at = self.mapFromGlobal(QCursor.pos()).toPointF()
            if not self.isVisible() or not self.rect().contains(at.toPoint()):
                self.over = None
                return
        z = self._at(at)
        self.setCursor(Qt.CursorShape.SizeFDiagCursor if self._corner().contains(at) else Qt.CursorShape.PointingHandCursor if z and z[1] else Qt.CursorShape.ArrowCursor)
        if (z and (z[0], z[1])) != (self.over and (self.over[0], self.over[1])):
            self.over = z
            self.update()

    def leaveEvent(self, _):
        self.over = None
        self.update()

    def mouseReleaseEvent(self, e):
        if self.pull:
            moved, self.pull = self.want != self.pull[1], None
            self.pulls.stop()
            self._pulled()
            self.update()
            if moved:
                self.sized.emit(self.want)
            return
        down, self.down, self.grip = self.down, None, None
        if self.drag is not None:
            self.drag = None
            self.moved.emit(self.geometry())
            return
        z = self._at(e.position())
        self.update()
        if down and z and z[1] == down:
            self._do(down, e.button() == Qt.MouseButton.RightButton)

    def closeEvent(self, e):
        self.closed.emit()
        super().closeEvent(e)

    def changeEvent(self, e):
        if e.type() == QEvent.Type.ActivationChange and not self.isActiveWindow():
            self.left.emit()
        super().changeEvent(e)

    def nativeEvent(self, kind, message):
        # a click must not take the keyboard from the game, unless it goes into the text field
        if kind == b"windows_generic_MSG" and wintypes.MSG.from_address(int(message)).message == 0x0021:
            typing = self.field.isVisible() and self.field.geometry().contains(self.mapFromGlobal(QCursor.pos()))
            if not self.isActiveWindow() and not typing:
                return True, 3
        return False, 0

    def style(self, s, area=None):
        """area: the screen or the game, where the window has to stay."""
        self.s, self.area, self.shrunk = s, area, 0
        self._letters()
        self.fit()

    def fit(self, again=False):
        """As tall as what it has to say, but always whole on the screen."""
        if self.shrunk and not again:
            self.s, self.shrunk = self.shrunk, 0
            self._letters()
        s = self.s
        room = self.area[3] - 16 if self.area else 1e9
        for self.rows in (3, 2, 1):                     # fewer things to get while it is too tall for the screen
            pm = QPixmap(1, 1)
            p = QPainter(pm)
            tall = self._draw(p)
            p.end()
            if tall <= room:
                break
        if tall > room and s > .5 and not again:        # still too tall: smaller letters
            self.s, full = max(.5, s * room / tall * .98), self.s
            self._letters()
            self.fit(True)
            self.shrunk = full
            return
        self._place_field()
        self.resize(round(self.WIDE * s), round(max(tall, self.LOW * s)))
        if self.area:
            x, y, w, h = self.area
            self.move(round(min(max(self.x(), x), max(x, x + w - self.width()))), round(min(max(self.y(), y + 4), max(y + 4, y + h - self.height() - 4))))
        self._follow()
        self.update()

    def _light(self, p, w):
        """Something is on its way: a light that runs along the upper edge."""
        s, at = self.s, time.monotonic() * .9 % 1
        g = QLinearGradient((at * 1.5 - .5) * w, 0, at * 1.5 * w, 0)
        for where, strong in ((0, 0), (.5, 255), (1, 0)):
            c = QColor(LIVE)
            c.setAlpha(strong)
            g.setColorAt(where, c)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(g)
        p.drawRoundedRect(QRectF(8 * s, 1, w - 16 * s, 2.6 * s), 1.3 * s, 1.3 * s)

    def hideEvent(self, e):
        self.waits.stop()
        self.down = self.grip = self.drag = self.over = None
        super().hideEvent(e)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        s, w, h = self.s, self.width(), self.height()
        p.setPen(QPen(EDGE, 1))
        p.setBrush(BACK)
        p.drawRoundedRect(QRectF(.5, .5, w - 1, h - 1), 9 * s, 9 * s)
        self._draw(p)
        if self.loading():
            self._light(p, w)
            if not self.waits.isActive():
                self.waits.start()
        else:
            self.waits.stop()
        self._draw_corner(p)
        # the words, at the bottom
        p.setPen(QPen(FAINT, 1))
        p.drawLine(QPointF(10 * s, h - 62 * s), QPointF(w - 10 * s, h - 62 * s))
        tip = next((z[2] for z in self.zones if z is self.over), "") if self.over else ""
        color = SOFT if tip else WARN if self.say_bad else BRIGHT
        text = tip or self.say
        if text:
            box = Words(text, font(13 * s), color, w - 32 * s)
            if box.height > 52 * s:                     # more than there is room for: it covers what is above
                p.setPen(QPen(EDGE, 1))
                p.setBrush(QColor(18, 18, 21))
                p.drawRoundedRect(QRectF(6 * s, h - box.height - 16 * s, w - 12 * s, box.height + 10 * s), 7 * s, 7 * s)
            box.draw(p, 16 * s, h - 57 * s + (52 * s - box.height) / 2 if box.height <= 52 * s else h - box.height - 11 * s)
        else:
            self._text(p, QRectF(16 * s, h - 60 * s, w - 32 * s, 56 * s), self.hint(), 13, DIM, CENTER)
