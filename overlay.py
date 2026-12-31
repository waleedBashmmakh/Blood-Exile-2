"""Blood Exile 2: live currency values on the stash, and temple proposals on the console.

Start it with Start.cmd (or: pythonw overlay.py). It sits in the tray and shows itself only
while Path of Exile 2 is the active window.
"""
import gc
import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "0")     # work in real screen pixels
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")          # numpy sets some 30 MB aside for each; nothing here needs more than one

import numpy as np
from PySide6.QtCore import (QAbstractNativeEventFilter, QBuffer, QIODevice, QLockFile, QObject, QPointF,
                            QRectF, Qt, QTimer, QUrl, Signal)
from PySide6.QtGui import (QAction, QActionGroup, QColor, QCursor, QDesktopServices, QFont, QFontMetricsF, QIcon, QImage,
                           QKeySequence, QPainter, QPainterPath, QPen, QPixmap, QShortcut)
from PySide6.QtWidgets import QApplication, QMainWindow, QMenu, QSystemTrayIcon

import board
import craft_view
import craft_worker
import crafting
import crystals
import hello
import history
import itemtext
import look
import mapreader
import market
import price_view
import prices
import reader
import screen
import sheet
import sheet_view
import spot
import tracker
import uniques
import update
from look import BLOOD, BRIGHT, DIM, EDGE, FAINT, HOT, LIVE, PANEL, PRESSED, SHORT, SOFT, TEXT, TILE, TILE_EDGE, WARN, Glass, font
from watcher import Watcher

HERE = Path(__file__).parent
STORE = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "poe2-stash-overlay"
UNIT_COLOR = {"divine": BRIGHT, "exalted": TEXT, "chaos": SOFT}


def valued(state, book, unit):
    """Turns what was read into numbers: per slot (name, count, each, stack), total, problems."""
    rows, total, unknown = {}, 0.0, 0
    for i, (name, count) in state["items"].items():
        each = book.price(name, unit) if book and name else None
        stack = each * count if each is not None and count is not None else None
        rows[i] = (name, count, each, stack)
        if stack is None:
            unknown += 1
        else:
            total += stack
    return rows, total, unknown


def not_owned(state, book, unit):
    """The empty slots in view that belong to one item: {slot: what one costs, as text}."""
    found = {}
    for i, sl in enumerate(state["slots"]):
        if sl["name"] and not sl.get("opt") and sl["w"] == sl["h"] and i not in state["items"] and state["clear"][i]:
            worth = book.divine.get(sl["name"]) if book else None
            price, short = (None, unit) if worth is None else prices.readable(worth, unit, book.rates)
            found[i] = "" if price is None else prices.show(price) + (f" {SHORT[short]}" if short != unit else "")
    return found


class Tip:
    """Which slots the game's item box covers. Where it will open is known before it can be seen:
    above the item, or below when there is no room. What the picture shows then settles it."""
    WIDE, TALL = 620, 340       # half as wide, and as high as such a box gets, in the units of reader.py
    HOLD = 0.3                  # seconds a box still counts after the mouse has left the item

    def __init__(self):
        self.slot = self.tab = self.state = None
        self.looks, self.when = 0, 0.0

    def look(self, st, x, y, now):
        """x, y: the mouse in the game window. Returns the slots to leave empty."""
        rects = [reader.slot_rect(sl, st["origin"], st["scale"]) for sl in st["slots"]]
        at = next((i for i, (a, b, w, h) in enumerate(rects) if a <= x < a + w and b <= y < b + h), None)
        if st["tab"] != self.tab:
            self.tab, self.slot, self.looks = st["tab"], None, 0
        if at is not None:
            if at != self.slot:
                self.slot, self.looks = at, 0
            self.when = now
        elif now - self.when > self.HOLD:
            self.slot = None
        if st is not self.state:
            self.state = st
            self.looks += self.slot is not None and st["hover"] == self.slot
        if self.slot is None:
            return frozenset()
        s, (a, b, w, h) = st["scale"], rects[self.slot]
        left, right = a + w / 2 - self.WIDE * s, a + w / 2 + self.WIDE * s
        top, bottom = b - self.TALL * s, b if b >= self.TALL * s else b + h + self.TALL * s

        def inside():
            return [i for i, (a, b, w, h) in enumerate(rects) if i != self.slot
                    and a + w > left and a < right and b + h > top and b < bottom]
        may = inside()
        if self.slot not in st["items"]:           # an empty slot opens no box: only what the picture shows to be covered
            return frozenset(i for i in may if self.looks >= 2 and not st["clear"][i] and not st["slots"][i].get("opt"))
        if self.looks >= 2:         # seen twice with the box open: only what it really covers
            covered = [rects[i] for i in may if not st["clear"][i] and not st["slots"][i].get("opt")]
            if not covered:
                return frozenset()
            left, top = min(r[0] for r in covered), min(r[1] for r in covered)
            right, bottom = max(r[0] + r[2] for r in covered), max(r[1] + r[3] for r in covered)
            return frozenset(may) & frozenset(inside())
        return frozenset(may)


class Labels(Glass):
    """The value of the stack on every slot, and in blue what one costs of the items not owned."""
    MISSING = QColor("#7fc4ff")

    def __init__(self):
        super().__init__(False)
        self.state, self.rows, self.missing, self.drawn = None, {}, {}, None
        self.under = frozenset()

    def set(self, state, rows, missing):
        new = (state["slots"], state["origin"], state["clear"], rows, missing)
        if new != self.drawn:       # repaint for a change, not for every look
            self.drawn, self.state, self.rows, self.missing = new, state, rows, missing
            self.update()

    def hide_under(self, slots):
        if slots != self.under:
            self.under = slots
            self.update()

    def paintEvent(self, _):
        if self.state:
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            self.draw(p)

    def draw(self, p):
        st, s = self.state, self.state["scale"]
        z = min(look.zoom(), 1.25)                      # more has no room in a slot
        big = font(19 * z * s, True)
        for i, price in self.missing.items():
            if i in self.under:
                continue
            p.setPen(QPen(QColor(127, 196, 255, 80), 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            x, y, w, h = reader.slot_rect(st["slots"][i], st["origin"], s)
            p.drawRoundedRect(QRectF(x + 2 * s, y + 2 * s, w - 4 * s, h - 4 * s), 4 * s, 4 * s)
            self._fit(p, QRectF(x + 5 * s, y + h - (4 + 21 * z) * s, w - 10 * s, 21 * z * s), price, big, self.MISSING)
        for i, (name, count, each, stack) in self.rows.items():
            if each is None or stack is None or not st["clear"][i] or i in self.under:
                continue
            x, y, w, h = reader.slot_rect(st["slots"][i], st["origin"], s)
            m, tall = 3 * s, 21 * z * s
            box = QRectF(x + m, y + h - tall - m, w - 2 * m, tall)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(8, 7, 9, 205))
            p.drawRoundedRect(box, 3 * s, 3 * s)
            self._fit(p, box, prices.show(stack), big, BRIGHT)

    @staticmethod
    def _fit(p, box, text, f, color):
        f = QFont(f)
        while QFontMetricsF(f).horizontalAdvance(text) > box.width() - 2 and f.pixelSize() > 8:
            f.setPixelSize(f.pixelSize() - 1)
        p.setFont(f)
        p.setPen(color)
        p.drawText(box, Qt.AlignmentFlag.AlignCenter, text)


class Bar(Glass):
    """The line under the stash: total, the item under the mouse, and the unit switch."""
    unit_picked = Signal(str)
    menu_wanted = Signal()

    def __init__(self):
        super().__init__(True)
        self.s, self.unit, self.total, self.note, self.item, self.stale = 0.9, "divine", 0.0, "", None, False
        self.partial, self.overall, self.drawn = False, None, None
        self.zones = []
        self.setCursor(Qt.CursorShape.ArrowCursor)

    def set(self, s, unit, total, note, item, stale, partial=False, overall=None):
        new = (s, unit, total, note, item, stale, partial, overall)
        if new != self.drawn:
            self.drawn = new
            self.s, self.unit, self.total, self.note, self.item, self.stale, self.partial, self.overall = new
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.draw(p)

    def draw(self, p):
        s, w, h = self.s, self.width(), self.height()
        p.setBrush(PANEL)
        p.setPen(QPen(EDGE, 1))
        p.drawRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), 5 * s, 5 * s)
        self.zones = []
        # right side: menu, then the three units
        x = w - 34 * s
        self._button(p, QRectF(x, 0, 34 * s, h), "⋯", "menu", False)
        for unit in reversed(prices.UNITS):
            x -= 92 * s
            self._button(p, QRectF(x, 4 * s, 88 * s, h - 8 * s), unit.capitalize(), unit, unit == self.unit)
        right = x - 10 * s
        # left side: the total
        x = 14 * s
        x = self._text(p, x, h, "This tab" if self.overall is not None else "Total", font(18 * s), DIM) + 8 * s
        amount = ("≥ " if self.partial else "") + prices.show(self.total)
        x = self._text(p, x, h, amount, font(26 * s, True), WARN if self.partial or self.stale else BRIGHT) + 5 * s
        x = self._text(p, x, h, SHORT[self.unit], font(18 * s), UNIT_COLOR[self.unit]) + 18 * s
        if self.overall is not None:
            x = self._text(p, x, h, "All tabs", font(18 * s), DIM) + 8 * s
            x = self._text(p, x, h, prices.show(self.overall), font(26 * s, True), BRIGHT) + 5 * s
            x = self._text(p, x, h, SHORT[self.unit], font(18 * s), UNIT_COLOR[self.unit]) + 18 * s
        if self.item:
            name, count, each, stack = self.item
            if each is None:
                line, color = f"{name or 'Unknown item'} · no price", WARN
            else:
                line = f"{name} · {prices.show(each)} each"
                if count is not None and count > 1:
                    line += f" · {count} for {prices.show(stack)}"
                color = TEXT
        else:
            line, color = self.note, WARN if self.stale else DIM
        f = font(17 * s)
        p.setFont(f)
        p.setPen(color)
        box = QRectF(x, 0, max(0, right - x), h)
        p.drawText(box, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                   QFontMetricsF(f).elidedText(line, Qt.TextElideMode.ElideRight, box.width()))

    def _text(self, p, x, h, text, f, color):
        p.setFont(f)
        p.setPen(color)
        wide = QFontMetricsF(f).horizontalAdvance(text)
        p.drawText(QRectF(x, 0, wide + 2, h), Qt.AlignmentFlag.AlignVCenter, text)
        return x + wide

    def _button(self, p, box, text, key, on):
        self.zones.append((box, key))
        if key != "menu":
            p.setPen(QPen(LIVE if on else TILE_EDGE, 1))
            p.setBrush(PRESSED if on else TILE)
            p.drawRoundedRect(box, 4 * self.s, 4 * self.s)
        p.setFont(font(17 * self.s, on))
        p.setPen(BRIGHT if on else TEXT)
        p.drawText(box, Qt.AlignmentFlag.AlignCenter, text)

    def mousePressEvent(self, e):
        for box, key in self.zones:
            if box.contains(e.position()):
                self.menu_wanted.emit() if key == "menu" else self.unit_picked.emit(key)
                return


# what the game prints on the cards, by the solver's name for the room
CARD = {"Garrison": "Guardhouse", "Commander": "Commander's Chamber", "Armoury": "Depot", "Smithy": "Bronzeworks",
        "Generator": "Dynamo", "Spymaster": "Spymaster's Study", "Synthflesh Lab": "Prosthetic Research",
        "Flesh Surgeon": "Surgeon's Ward", "Alchemy Lab": "Chamber of Souls", "Thaumaturge": "Thaumaturge's Laboratory",
        "Golem Works": "Workshop", "Corruption Chamber": "Crimson Hall", "Treasure Vault": "Sealed Vault",
        "Currency Vault": "Kishara's Vault", "Lineage Gems Vault": "Vault of Reverence", "Augments Vault": "Jiquani's Vault",
        "Tablets Vault": "Tablet Research Vault", "Path": "Halls"}


class TempleView(Glass):
    """The whole proposed path on the console's own tiles, and a short list beside the board."""
    TEAL, BLUE = QColor("#86e6ce"), QColor("#7fc4ff")
    ARMS = {"ne": (1, -1), "se": (1, 1), "sw": (-1, 1), "nw": (-1, -1)}

    def __init__(self):
        super().__init__(False)
        self.msg, self.plan, self.s = None, None, 0.9
        self.art = {}

    def set(self, msg, s):
        if (msg, s) == (self.msg, self.s):
            return
        self.msg, self.s = msg, s
        self.plan = msg if msg and msg["state"] == "plan" else None
        self.update()

    def paintEvent(self, _):
        if self.msg:
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            self.draw(p)

    def lines(self):
        m = self.msg
        kind = m["state"]
        if kind == "looking":
            return [("Reading the temple…", DIM)]
        if kind == "unclear":
            tiles = ", ".join(t.split(" ")[0] for t in m["unclear"][:5])
            return [("Can't read every tile", WARN), (f"Check: {tiles}", TEXT), ("Move the mouse off the board, or fix it in the planner.", DIM)]
        if kind == "cards":
            return [("No proposal yet", WARN), ("Open the Room Cards list with ordinary cards in view.", DIM)]
        if kind == "busy":
            return [("The planner is waiting for you", WARN), (m.get("note", ""), TEXT)]
        if kind != "plan":
            return [("Can't read the temple here", WARN), ("Keep the whole board in view.", DIM)]
        out = [("Place now", LIVE)] if m["steps"] else []
        for st in m["steps"]:
            done = st["i"] in m["placed"]
            out.append((f"{'✓' if done else st['n']}  {CARD.get(st['name'], st['name'])}  →  {st['at']}", DIM if done else TEXT))
        if not out and not m["notes"]:
            out = [("Nothing worth placing this turn", TEXT)]
        out += [(n, DIM) for n in m["notes"]]
        if m["later"]:
            need = {}
            for st in m["later"]:
                name = CARD.get(st["name"], st["name"])
                need[name] = need.get(name, 0) + 1
            out.append((f"Then {len(m['later'])} more, the small circles on the board", BRIGHT))
            out.append((", ".join(f"{n} {name}" for name, n in sorted(need.items(), key=lambda x: -x[1])), TEXT))
            out.append(("Later steps depend on the cards you draw and the rooms you keep.", DIM))
        elif m.get("more"):
            out.append(("Working out the rest of the path…", DIM))
        elif m["route"]:
            out.append(("Teal is the way to the boss.", self.TEAL))
        return out

    def _icon(self, p, st, c, size):
        """The room's own picture; a path is drawn with the exits it needs."""
        if not st["icon"]:
            for width, color in ((size * .34, BRIGHT), (size * .18, BLOOD)):
                p.setPen(QPen(color, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                for arm in st["arms"]:
                    x, y = self.ARMS[arm]
                    p.drawLine(c, QPointF(c.x() + x * size * .38, c.y() + y * size * .32))
            return
        if st["icon"] not in self.art:
            self.art[st["icon"]] = QPixmap(str(HERE / "temple" / "assets" / st["icon"]))
        pm = self.art[st["icon"]]
        p.drawPixmap(QRectF(c.x() - size / 2, c.y() - size / 2, size, size), pm, QRectF(pm.rect()))

    def _circle(self, p, at, r, ring, width):
        p.setPen(QPen(ring, width))
        p.setBrush(QColor(11, 11, 13, 230))
        p.drawEllipse(at, r, r)

    def _mark(self, p, st, c, r, ring, width):
        """A small circle low in the tile with the room in it and its number beside it."""
        at = QPointF(c.x() - r * .45, c.y())
        self._circle(p, at, r, ring, width)
        self._icon(p, st, at, r * 1.65)
        f = font(r * .95, True)
        text = QPainterPath()
        text.addText(QPointF(at.x() + r * 1.2, at.y() + r * .36), f, str(st["n"]))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(6, 6, 8), 3 * self.s))
        p.drawPath(text)
        p.fillPath(text, ring)

    def draw_board(self, p):
        s, m, g = self.s, self.plan, self.plan["geometry"]
        k = self.width() / g["width"]
        dx, dy = g["dx"] * k, g["dy"] * k

        def spot(i):    # the lower half of the tile, so what is in the slot stays visible
            return QPointF(g["x"] * k + (i % 9 - i // 9) * dx, g["y"] * k + (i % 9 + i // 9 + .36) * dy)

        now = {st["i"] for st in m["steps"]} - set(m["placed"])
        for i in m["route"]:
            if i not in now:
                self._circle(p, spot(i), 6 * s, self.TEAL, 2.5 * s)
        for st in m["later"]:
            self._mark(p, st, spot(st["i"]), 15.5 * s, SOFT, 1.3 * s)
        for st in m["steps"]:
            if st["i"] in now:
                self._mark(p, st, spot(st["i"]), 18 * s, LIVE, 2.6 * s)
        for i in m["upgrades"]:
            c = spot(i)
            at = QPointF(c.x(), c.y() - dy * .82)       # upper corner: a number may be below
            self._circle(p, at, 12 * s, self.BLUE, 2 * s)
            p.setPen(self.BLUE)
            p.setFont(font(16 * s, True))
            p.drawText(QRectF(at.x() - 12 * s, at.y() - 12 * s, 24 * s, 24 * s), Qt.AlignmentFlag.AlignCenter, "↑")

    def draw(self, p):
        s, lines = self.s, self.lines()
        if self.plan:
            self.draw_board(p)
        # the list, on the empty right side of the console
        wide, f, head = 470 * s, font(20 * s), font(19 * s, True)
        flow = Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignLeft
        fm, inner = QFontMetricsF(f), wide - 36 * s
        tall = [fm.boundingRect(QRectF(0, 0, inner, 9999), flow, t).height() + 9 * s for t, _ in lines]
        x, y = self.width() - wide - 24 * s, 350 * s
        p.setPen(QPen(EDGE, 1))
        p.setBrush(PANEL)
        p.drawRoundedRect(QRectF(x, y, wide, sum(tall) + 62 * s), 7 * s, 7 * s)
        p.setFont(head)
        p.setPen(BRIGHT)
        title = "Temple proposal" + (f" · {self.plan['strategy']}" if self.plan and self.plan.get("strategy") else "")
        p.drawText(QRectF(x + 18 * s, y + 10 * s, inner, 30 * s), Qt.AlignmentFlag.AlignVCenter, title)
        p.setFont(f)
        y += 48 * s
        for (t, color), h in zip(lines, tall):
            p.setPen(color)
            p.drawText(QRectF(x + 18 * s, y, inner, h), flow, t)
            y += h


class TempleBar(Glass):
    """Three small buttons above the proposal list."""
    BUTTONS = ("refresh", "planner", "toggle")
    pressed = Signal(str)

    def __init__(self):
        super().__init__(True)
        self.s, self.shown = 0.9, True

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        third = self.width() / 3
        for n, text in enumerate(("Refresh", "Open planner", "Hide" if self.shown else "Show")):
            p.setPen(QPen(EDGE, 1))
            p.setBrush(PANEL)
            box = QRectF(n * third + 2, 1, third - 4, self.height() - 2)
            p.drawRoundedRect(box, 5 * self.s, 5 * self.s)
            p.setPen(TEXT)
            p.setFont(font(18 * self.s))
            p.drawText(box, Qt.AlignmentFlag.AlignCenter, text)

    def mousePressEvent(self, e):
        self.pressed.emit(self.BUTTONS[min(2, max(0, int(e.position().x() * 3 / self.width())))])


class MapView(Glass):
    """On the campaign map: a ring around every bonus still to take, and the list of the act."""
    LOOK = {"open": ("○", LIVE), "one": ("?", LIVE), "away": ("–", WARN), "ask": ("·", TEXT), "done": ("✓", DIM)}

    def __init__(self):
        super().__init__(False)
        self.got, self.s, self.text = None, 0.9, ("", [], [])

    def set(self, got, s, text):
        """text: title, rows and notes of the list."""
        if (got, s, text) != (self.got, self.s, self.text):
            self.got, self.s, self.text = got, s, text
            self.update()

    def paintEvent(self, _):
        if self.got:
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            self.draw(p)

    def draw(self, p):
        s = self.s
        p.setBrush(Qt.BrushStyle.NoBrush)
        for m in self.got["marks"]:
            if m["open"]:
                at, r = QPointF(m["x"], m["y"]), m["r"] * 1.45
                for color, wide in ((QColor(0, 0, 0, 190), 6), (LIVE, 3)):
                    p.setPen(QPen(color, wide * s))
                    p.drawEllipse(at, r, r)
        title, rows, notes = self.text
        big, small = font(20 * s, True), font(16 * s)
        fm = QFontMetricsF(small)
        lines = [(*self.LOOK[state], name, f"{reward} · {area}") for state, name, area, reward in rows]
        left = max((fm.horizontalAdvance(x[2]) for x in lines), default=0) + 16 * s
        wide = max([left + 24 * s + fm.horizontalAdvance(x[3]) for x in lines] + [fm.horizontalAdvance(n) for n in notes]
                   + [QFontMetricsF(big).horizontalAdvance(title)]) + 32 * s
        row = 25 * s
        box = QRectF(self.width() - wide - 24 * s, 150 * s, wide, 46 * s + row * (len(lines) + len(notes)) + 8 * s)
        p.setPen(QPen(EDGE, 1))
        p.setBrush(PANEL)
        p.drawRoundedRect(box, 6 * s, 6 * s)
        x, y = box.x() + 16 * s, box.y() + 10 * s

        def write(at, text, f, color):
            p.setFont(f)
            p.setPen(color)
            p.drawText(QRectF(at, y, box.right() - at, row), Qt.AlignmentFlag.AlignVCenter, text)
        write(x, title, big, BRIGHT)
        y += 34 * s
        for sign, color, name, rest in lines:
            write(x, sign, small, color)
            write(x + 24 * s, name, small, color if color is DIM else TEXT)
            write(x + 24 * s + left, rest, small, DIM)
            y += row
        for n in notes:
            write(x, n, small, DIM)
            y += row


class VaultView(Glass):
    """The uniques of the Reliquary Vaults you pointed at: picture, name and price, newest first."""
    ROW, WIDE = 62, 470

    def __init__(self):
        super().__init__(False)
        self.rows, self.s, self.art = [], 0.9, {}

    def set(self, rows, s):
        """rows: [(name, price, note)]"""
        if (rows, s) != (self.rows, self.s):
            self.rows, self.s = rows, s
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        self.draw(p)

    def draw(self, p):
        s = self.s
        for i, (name, price, note) in enumerate(self.rows):
            box = QRectF(1, i * self.ROW * s + 1, self.WIDE * s - 2, (self.ROW - 4) * s)
            p.setPen(QPen(EDGE, 1))
            p.setBrush(PANEL)
            p.drawRoundedRect(box, 6 * s, 6 * s)
            if name not in self.art:
                pm = QPixmap()
                pm.loadFromData(uniques.picture(name) or b"")
                self.art[name] = pm
            pm, side = self.art[name], 50 * s
            if not pm.isNull():
                k = side / max(pm.width(), pm.height())
                w, h = pm.width() * k, pm.height() * k
                p.drawPixmap(QRectF(box.x() + 8 * s + (side - w) / 2, box.center().y() - h / 2, w, h), pm, QRectF(pm.rect()))
            left = box.x() + 68 * s
            f = font(20 * s, True)
            wide = QFontMetricsF(f).horizontalAdvance(price)
            p.setFont(f)
            p.setPen(BRIGHT)
            p.drawText(QRectF(box.right() - wide - 14 * s, box.y(), wide + 2, box.height()), Qt.AlignmentFlag.AlignVCenter, price)
            room = box.right() - wide - 26 * s - left
            for y, text, f, color in ((6, name or "Reliquary Vault", font(18 * s, True), TEXT), (30, note, font(14 * s), DIM)):
                p.setFont(f)
                p.setPen(color)
                p.drawText(QRectF(left, box.y() + y * s, room, 24 * s), Qt.AlignmentFlag.AlignVCenter,
                           QFontMetricsF(f).elidedText(text, Qt.TextElideMode.ElideRight, room))


class CrystalView(Glass):
    """The temple runs that are left: Atziri's Soul Core with their number, beside the minimap. The ring around it fills
    with every crystal for the next one. Without a run the core is dark. A question mark: another character may be played
    since the console told the number, and each has crystals of its own."""
    SIZE, LEAST = 66, 44            # across, in the units of reader.py; and in pixels, so that it can always be read. It stays small with larger letters too

    def __init__(self):
        super().__init__(False)
        self.tries = self.filled = 0
        self.full, self.sure, self.known = False, True, None
        self.core = QPixmap(str(HERE / "data" / "core.png"))

    def set(self, count, limit, paid=False, sure=True):
        """count: the crystals in stock. paid: a run is paid for already and waits at the console."""
        if (count, limit, paid, sure) != self.known:
            self.known = count, limit, paid, sure
            self.sure = sure
            self.tries, self.filled = divmod(count, crystals.PER_RUN)
            self.tries += paid
            self.full = count >= limit      # no room for more: the ring is closed
            if self.full:
                self.filled = crystals.PER_RUN
            self.update()

    def across(self, s):
        return max(self.SIZE * s, self.LEAST)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.draw(p)

    def draw(self, p):
        d = self.width()
        color = QColor("#8fc98a") if self.full else LIVE
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(11, 11, 13, 230))
        p.drawEllipse(QRectF(0, 0, d, d))
        thick, gap = d * .072, 12                                       # one piece for each crystal, with a gap between them
        ring, step = QRectF(0, 0, d, d).adjusted(thick * .9, thick * .9, -thick * .9, -thick * .9), 360 / crystals.PER_RUN
        for k in range(crystals.PER_RUN):
            pen = QPen(color if k < self.filled else QColor(255, 255, 255, 38), thick)
            pen.setCapStyle(Qt.PenCapStyle.FlatCap)
            p.setPen(pen)
            start = 90 - k * step - gap / 2                             # from the top, clockwise
            p.drawArc(ring, round(start * 16), round(-(step - gap) * 16))
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.setOpacity(1 if self.tries else .38)
        p.drawPixmap(QRectF(d * .13, d * .11, d * .74, d * .74), self.core, QRectF(self.core.rect()))
        p.setOpacity(1)
        letters = QPainterPath()                                        # the number, with a dark edge so that it can be read on the core
        f = font(d * .46, True)
        f.setWeight(QFont.Weight.Bold)
        text = str(self.tries)
        wide = QFontMetricsF(f).horizontalAdvance(text)
        small = font(d * .3, True)
        doubt = 0 if self.sure else QFontMetricsF(small).horizontalAdvance("?")
        letters.addText(QPointF((d - wide - doubt) / 2, d * .83), f, text)
        if doubt:
            letters.addText(QPointF((d + wide - doubt) / 2, d * .83), small, "?")
        p.setPen(QPen(QColor(6, 6, 8, 235), d * .085, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.drawPath(letters)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color if self.full else BRIGHT if self.tries else SOFT)
        p.drawPath(letters)


class ItemView(Glass):
    """The item under the mouse: the price of one, and what it does in the game's own words."""
    WIDE = 400

    def __init__(self):
        super().__init__(False)
        self.parts, self.s = [], 0.9
        try:
            self.about = json.loads((HERE / "data" / "about.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.about = {}

    def set(self, name, count, each, stack, unit, owned, s):
        """each: (price of one, its unit) or None. Returns how high the box has to be."""
        short = SHORT[unit]
        parts = [(name, font(20 * s, True), BRIGHT),
                 (f"1 = {prices.show(each[0])} {SHORT[each[1]]}" if each else "No price on poe.ninja", font(24 * s, True), TEXT if each else DIM)]
        if not owned:
            parts.append(("You don't own this", font(16 * s), Labels.MISSING))
        elif count is None:
            parts.append(("The amount can't be read", font(16 * s), WARN))
        else:
            parts.append((f"You have {count}" + (f" = {prices.show(stack)} {short}" if stack is not None else ""), font(16 * s), DIM))
        if name in self.about:
            parts.append((self.about[name], font(16 * s), TEXT))
        if (parts, s) != (self.parts, self.s):
            self.parts, self.s = parts, s
            self.update()
        return self.lay(None)

    def lay(self, p):
        """Draws the parts under each other, or with p None only measures them."""
        s, y = self.s, 12 * self.s
        wrap = int(Qt.TextFlag.TextWordWrap) | int(Qt.AlignmentFlag.AlignLeft.value)
        for text, f, color in self.parts:
            room = QRectF(16 * s, y, (self.WIDE - 32) * s, 4000)
            tall = QFontMetricsF(f).boundingRect(room, wrap, text).height()
            if p:
                p.setFont(f)
                p.setPen(color)
                p.drawText(QRectF(room.x(), y, room.width(), tall + 2), wrap, text)
            y += tall + 5 * s
        return y + 8 * s

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(EDGE, 1))
        p.setBrush(PANEL)
        p.drawRoundedRect(QRectF(.5, .5, self.width() - 1, self.height() - 1), 6 * self.s, 6 * self.s)
        self.lay(p)


class StashesButton(Glass):
    """A round button beside the X of the stash: opens and closes the list of all tabs."""
    AT, SIZE = (882, 101), 40       # its middle, in the units of reader.py; the X is at 930

    pressed = Signal()

    def __init__(self):
        super().__init__(True)
        self.on = self.over = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set(self, on):
        if on != self.on:
            self.on = on
            self.update()

    def enterEvent(self, _):
        self.over = True
        self.update()

    def leaveEvent(self, _):
        self.over = False
        self.update()

    def mousePressEvent(self, _):
        self.pressed.emit()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        d = min(self.width(), self.height())
        lit = self.on or self.over
        p.setPen(QPen(LIVE if lit else EDGE, d * .07))
        p.setBrush(PRESSED if self.on else QColor(16, 16, 19))
        p.drawEllipse(QRectF(d * .06, d * .06, d * .88, d * .88))
        p.setFont(font(d * .58, True))
        p.setPen(BRIGHT if lit else BRIGHT)
        p.drawText(QRectF(0, 0, d, d * .97), Qt.AlignmentFlag.AlignCenter, "$")


class StashesView(Glass):
    """What every stash tab is worth, in a list beside the open stash."""
    WIDE, ROW, HEAD = 330, 29, 46

    def __init__(self):
        super().__init__(False)
        self.rows, self.total, self.open, self.unit, self.s = [], 0.0, None, "divine", 0.9

    def set(self, rows, total, open_tab, unit, s):
        """rows: [(tab, worth)], and a last one without a worth for the tabs never opened"""
        new = (rows, total, open_tab, unit, s)
        if new != (self.rows, self.total, self.open, self.unit, self.s):
            self.rows, self.total, self.open, self.unit, self.s = new
            self.update()

    def height_for(self, count, s):
        return (self.HEAD + count * self.ROW + 52) * s

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.draw(p)

    def draw(self, p):
        s, w, h = self.s, self.WIDE * self.s, self.height_for(len(self.rows), self.s)
        p.setPen(QPen(EDGE, 1))
        p.setBrush(PANEL)
        p.drawRoundedRect(QRectF(.5, .5, w - 1, h - 1), 6 * s, 6 * s)

        def line(y, tall, left, right, f, color, worth):
            for text, side, c in ((left, Qt.AlignmentFlag.AlignLeft, color), (right, Qt.AlignmentFlag.AlignRight, worth)):
                p.setFont(f)
                p.setPen(c)
                p.drawText(QRectF(16 * s, y, w - 32 * s, tall), side | Qt.AlignmentFlag.AlignVCenter, text)

        line(4 * s, 38 * s, "All stash tabs", SHORT[self.unit], font(18 * s, True), BRIGHT, DIM)
        y = self.HEAD * s
        for tab, worth in self.rows:
            if tab == self.open:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(108, 18, 29, 175))
                p.drawRoundedRect(QRectF(7 * s, y, w - 14 * s, self.ROW * s), 4 * s, 4 * s)
            seen = worth is not None
            line(y, self.ROW * s, tab, prices.show(worth) if seen else "not opened yet",
                 font((17 if seen else 15) * s, seen and tab == self.open), TEXT if seen else DIM, BRIGHT if seen else DIM)
            y += self.ROW * s
        p.setPen(QPen(TILE_EDGE, 1))
        p.drawLine(QPointF(16 * s, y + 5 * s), QPointF(w - 16 * s, y + 5 * s))
        line(y + 6 * s, 42 * s, "Total", f"{prices.show(self.total)} {SHORT[self.unit]}", font(22 * s, True), TEXT, BRIGHT)


class Planner(QMainWindow):
    """Lies over the game, and like the overlay it stays out of our own pictures."""
    closed = Signal()

    def __init__(self):
        super().__init__(None, Qt.WindowType.Window | Qt.WindowType.WindowStaysOnTopHint)

    def showEvent(self, e):
        screen.hide_from_capture(self.winId())
        super().showEvent(e)

    def closeEvent(self, e):
        self.closed.emit()
        super().closeEvent(e)


class HotKeys(QObject, QAbstractNativeEventFilter):
    """Ctrl+Alt shortcuts, claimed only while the game is in front."""
    hit = Signal(str)
    SHEET = (7, 8)  # these two open the cheat sheet
    PRICES = 11     # this one the prices of single items
    KEYS = {1: ("U", "unit"), 2: ("H", "labels"), 3: ("T", "planner"), 4: ("S", "tracker"), 5: ("M", "missing"), 6: ("R", "refresh"),
            7: ("G", "sheet"), 8: ("F", "find"), 10: ("A", "adviser"), 11: ("P", "prices")}
    ASK = 12        # the number of Alt+E, which asks what the item under the mouse costs
    CRAFT = 13      # the number of Alt+C, which opens the crafting adviser for it
    ONE = 9         # the number of the single key for the sheet, if the player picked one

    def __init__(self):
        QObject.__init__(self)
        QAbstractNativeEventFilter.__init__(self)
        self.on, self.single, self.asking, self.crafting, self.sheet, self.prices = False, None, False, False, False, True     # sheet, prices: whether there are any

    def with_sheet(self, on):
        """Without the cheat sheet its shortcuts are left to others."""
        was = self.on
        self.claim(False)
        self.sheet = on
        self.claim(was)

    def with_prices(self, on):
        """Without the prices of items their shortcuts are left to others."""
        was = self.on
        self.claim(False)
        self.prices = on
        self.claim(was)

    def pick(self, key):
        """One key, F1 to F11, that opens the sheet as well (Windows keeps F12). None: only Ctrl+Alt+G."""
        was, self.single = self.on, key
        self.claim(False)
        self.claim(was)

    def ask(self, on):
        """Alt+E is taken from the game only while it can mean an item: E is a skill as well."""
        on = on and self.on and self.prices
        if on != self.asking:
            self.asking = on
            if on:
                screen.user.RegisterHotKey(None, self.ASK, 0x4001, ord("E"))
            else:
                screen.user.UnregisterHotKey(None, self.ASK)

    def craft(self, on):
        """Alt+C: only where the adviser works, in friendly places."""
        on = on and self.on
        if on != self.crafting:
            self.crafting = on
            if on:
                screen.user.RegisterHotKey(None, self.CRAFT, 0x4001, ord("C"))
            else:
                screen.user.UnregisterHotKey(None, self.CRAFT)

    def claim(self, on):
        if on == self.on:
            return
        self.on = on
        if not on:
            self.ask(False)
            self.craft(False)
        if not on:
            screen.user.UnregisterHotKey(None, self.ONE)
        elif self.single and self.sheet:
            screen.user.RegisterHotKey(None, self.ONE, 0x4000, 0x6F + int(self.single[1:]))
        for n, (key, _) in self.KEYS.items():
            if n in self.SHEET and not self.sheet or n == self.PRICES and not self.prices:
                continue
            if on:
                screen.user.RegisterHotKey(None, n, 0x0001 | 0x0002 | 0x4000, ord(key))
            else:
                screen.user.UnregisterHotKey(None, n)

    def nativeEventFilter(self, kind, message):
        if kind == b"windows_generic_MSG":
            msg = screen.W.MSG.from_address(int(message))
            if msg.message == 0x0312 and not msg.hWnd and (msg.wParam in self.KEYS or msg.wParam in (self.ONE, self.ASK, self.CRAFT)):
                self.hit.emit({self.ONE: "sheet", self.ASK: "ask", self.CRAFT: "craft"}.get(msg.wParam) or self.KEYS[msg.wParam][1])
                return True, 0
        return False, 0


class App(QObject):
    book_ready = Signal(object)
    leagues_ready = Signal(object)
    uniques_ready = Signal(object)
    plan_ready = Signal(int, object, bool)  # which question, the way to the wished item, and whether that is all
    price_ready = Signal(object, str)       # a price check that has an answer, or what went wrong
    drawings_ready = Signal(object)         # {item: its picture}
    picture_ready = Signal(object)          # the lines read from a picture, None: could not be read
    log_ready = Signal(object)              # the game's log, read once in the background
    update_seen = Signal(object, str)       # the newer version or None, what went wrong
    update_loaded = Signal(object, str)     # True: ready, False: needs the full package

    def __init__(self, qt):
        super().__init__()
        self.qt = qt
        STORE.mkdir(parents=True, exist_ok=True)
        self.cfg = {"unit": "divine", "labels": True, "league": None, "temple": True, "map": True, "crystals": None, "crystals_at": 0, "crystals_won": 0, "run_paid": False, "temple_seed": 0, "show_crystals": True, "share": False, "large": False, "sizes": {}, "updates": True, "track": True, "overall": False, "missing": True,
                    "sheet": True, "sheet_key": None, "sheet_at": None, "marks": {},
                    "craft_at": None, "wishes": {}, "base_ex": crafting.BASE, "craft_frame": True, "craft_follow": True, "budget": 0.0, "craft_several": False, "craft_more": False, "greeted": False, "prices": True, "ask_prices": True, "alt_e": True, "price_at": None}
        try:
            self.cfg.update(json.loads((STORE / "settings.json").read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass
        if self.cfg["unit"] not in prices.UNITS:
            self.cfg["unit"] = "divine"
        self.book = None
        self.failed = False
        self.fetching = False
        self.leagues = []
        self.newer, self.updating, self.asked, self.restart = None, False, 0.0, False
        self.rect = self.state = None
        self.tracker, self.tracker_window = tracker.Tracker(STORE / "tracker.json"), None
        self.track_open = self.track_new = None     # the tab being looked at; its contents not yet stored
        self.track_wait = QTimer(self, singleShot=True)
        self.track_wait.timeout.connect(self.track_store)
        self.labels, self.bar = Labels(), Bar()
        self.view, self.view_bar = TempleView(), TempleBar()
        self.temple = self.planner = None
        screen.shared, look.large = self.cfg["share"], self.cfg["large"]
        self.map_view = MapView()
        self.vault_view, self.vaults, self.unique_prices = VaultView(), [], None
        self.asking = False
        self.crystal_view, self.stash_open, self.bag, self.covered = CrystalView(), False, False, False
        self.crystal_look = QTimer(self, interval=90)
        self.crystal_look.timeout.connect(self.make_way)
        self.stashes_view, self.stashes_button = StashesView(), StashesButton()
        self.item_view = ItemView()
        self.tip = Tip()
        self.pointer = QTimer(self, interval=30)
        self.pointer.timeout.connect(self.follow_mouse)
        self.stashes_button.pressed.connect(self.toggle_stashes)
        self.history, self.listed = history.History(), False
        self.sheet = sheet.Sheet(self.cfg["marks"])
        gc.freeze()                         # its facts never change: looking through them again and again would make everything stutter
        self.sheet_window, self.sheet_back, self.sheet_panel = None, False, None        # the stash tab or console its first page is about
        self.adviser, self.craft_window, self.craft_back = None, None, False
        self.price_asked = self.e_down = 0.0        # when Alt+E was pressed here; when it was seen held, perhaps for another program
        self.last_copy = (0.0, "")
        self.ask_look = QTimer(self, interval=500)
        self.ask_look.timeout.connect(self.mind_alt_e)
        self.craft_book = 0                 # the age of the prices the adviser works with
        self.keys_down = 0.0                # when Ctrl and Alt were last held together: a quick tap is over before the copy arrives
        self.craft_asked = 0.0              # until when a copied item is the answer to Alt+C
        self.clicked = self.changed = None  # the item on the bench that the mouse went down on; the one something was used on
        self.looks, self.look_from, self.follow_until = 0, 0.0, 0.0       # how often it is looked at still, from when on, and until when a copy is the answer
        self.keys_look = QTimer(self, interval=40)
        self.keys_look.timeout.connect(self.look_at_keys)
        self.craft_over, self.craft_kept = False, None      # the item, while the adviser is switched off
        self.price_back = False
        self.asked = None                                   # the item the newest question is about
        self.frame_look = QTimer(self, interval=300)
        self.frame_look.timeout.connect(self.watch_frames)
        self.craft_turn, self.want_picture, self.helper = 0, 0.0, craft_worker.Helper(self.plan_ready.emit)
        self.apart = QTimer(self, interval=400)     # while something else has the keyboard: whether the game can still be seen
        self.apart.timeout.connect(self.leave_sheet)
        self.strange = 0.0                          # when something was copied that has no price
        self.plan_ready.connect(self.got_plan)
        self.price_window, self.asker, self.site, self.shelf = None, None, market.Site(), market.Shelf(STORE / "items.json")
        self.icons, self.drawn = board.Icons(), set()
        self.price_ready.connect(self.got_offers)
        self.drawings_ready.connect(self.got_drawings)

        self.picture_ready.connect(self.got_picture)
        qt.clipboard().dataChanged.connect(self.on_clipboard)
        self.unique_facts = {}
        self.place = history.Place()        # the area the player is in, from the game's log
        self.unique_rows, self.over_game = [], False
        self.log_ready.connect(self.got_log)
        threading.Thread(target=self._read_log, daemon=True).start()
        self.steps = QTimer(self, interval=1500)
        self.steps.timeout.connect(self.follow_player)
        self.slow = QTimer(self, singleShot=True, interval=900)
        self.slow.timeout.connect(self.on_slow)
        self.console_open = False
        self.shown = True

        self.bar.unit_picked.connect(self.set_unit)
        self.bar.menu_wanted.connect(lambda: self.menu.popup(QCursor.pos()))
        self.view_bar.pressed.connect(self.temple_button)
        self.book_ready.connect(self.got_book)
        self.leagues_ready.connect(self.got_leagues)

        self.update_seen.connect(self.on_update_seen)
        self.update_loaded.connect(self.on_update_loaded)

        self.keys = HotKeys()
        self.keys.single, self.keys.sheet, self.keys.prices = self.cfg["sheet_key"], self.cfg["sheet"], self.cfg["prices"]
        qt.installNativeEventFilter(self.keys)
        self.keys.hit.connect(self.hotkey)

        self.tray = QSystemTrayIcon(self.icon(), self)
        self.menu = QMenu()
        self.build_menu()
        self.tray.setContextMenu(self.menu)
        self.tray.setToolTip("Blood Exile 2")
        self.tray.activated.connect(lambda why: self.greet() if why == QSystemTrayIcon.ActivationReason.Trigger else None)
        self.tray.show()
        self.hello = None

        self.clock = QTimer(self)
        self.clock.timeout.connect(self.refresh_prices)
        self.clock.timeout.connect(self.look_for_update)
        self.clock.timeout.connect(self.draw_tracker)
        self.clock.start(60_000)
        self.idle = QTimer(self, singleShot=True, interval=180_000)
        self.idle.timeout.connect(self.drop_temple)
        self.refresh_prices()
        self.look_for_update()

        self.watch = Watcher()
        self.watch.want_console = self.cfg["temple"]
        self.watch.game.connect(self.on_game)
        self.watch.stash.connect(self.on_stash)
        self.watch.console_open.connect(self.on_console_open)
        self.watch.console.connect(self.on_console)
        self.watch.vault.connect(self.on_vault)
        self.watch.crystals.connect(self.on_crystals)
        self.watch.crystal_won.connect(self.on_crystal_won)
        self.watch.panel.connect(self.on_panel)
        self.watch.stash_open.connect(self.on_stash_open)
        self.uniques_ready.connect(self.got_uniques)
        self.watch.want_map = self.cfg["map"]
        self.watch.campaign.connect(self.on_map)
        self.mind_beacons()
        self.watch.start(Watcher.Priority.LowPriority)

    # ---------- settings and menu ----------
    def save(self):
        (STORE / "settings.json").write_text(json.dumps(self.cfg), encoding="utf-8")

    @staticmethod
    def icon():
        pm = QPixmap(64, 64)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setBrush(QColor("#0c0c0e"))
        p.setPen(QPen(LIVE, 5))
        p.drawEllipse(5, 5, 54, 54)
        p.setFont(font(34, True))
        p.setPen(BRIGHT)
        p.drawText(QRectF(0, 0, 64, 62), Qt.AlignmentFlag.AlignCenter, "D")
        p.end()
        return QIcon(pm)

    def build_menu(self):
        m = self.menu
        m.clear()

        def add(text, fn, on=None, group=None, to=m):
            a = QAction(text, to)
            if on is not None:
                a.setCheckable(True)
                a.setChecked(on)
            if group:
                group.addAction(a)
            a.triggered.connect(fn)
            to.addAction(a)

        units = QActionGroup(m)
        for u in prices.UNITS:
            add(f"Show in {u.capitalize()} Orbs", lambda _=0, u=u: self.set_unit(u), u == self.cfg["unit"], units)
        m.addSeparator()
        add("Crafting adviser\tCtrl+Alt+A", self.toggle_adviser)
        add("Frame on the item I craft", self.toggle_frame, self.cfg["craft_frame"])
        add("Look at it again by itself after I click on it", lambda: self.flip("craft_follow"), self.cfg["craft_follow"])
        cost = m.addMenu("Item prices")
        add("Show item prices (turn it off if you use another price app)", self.use_prices, self.cfg["prices"], None, cost)
        if self.cfg["prices"]:
            add("Prices and my items\tCtrl+Alt+P", self.toggle_prices, None, None, cost)
            add("Price of the item under the mouse\tAlt+E", self.toggle_alt_e, self.cfg["alt_e"], None, cost)
            add("Prices of what I copy with Ctrl+C", self.toggle_ask_prices, self.cfg["ask_prices"], None, cost)
        book = m.addMenu("Cheat sheet")
        add("Use the cheat sheet", self.use_sheet, self.cfg["sheet"], None, book)
        if self.cfg["sheet"]:
            add("Open it\tCtrl+Alt+G", self.toggle_sheet, None, None, book)
            add("Search it\tCtrl+Alt+F", self.find_in_sheet, None, None, book)
            one = book.addMenu("One key for it")
            keys = QActionGroup(one)
            for k in (None, *(f"F{n}" for n in range(1, 12))):
                add(k or "None", lambda _=0, k=k: self.set_sheet_key(k), k == self.cfg["sheet_key"], keys, one)
        m.addSeparator()
        add("Worth on the slots\tCtrl+Alt+H", lambda: self.hotkey("labels"), self.cfg["labels"])
        add("Mark items I don't own", self.toggle_missing, self.cfg["missing"])
        add("Temple proposals", self.toggle_temple, self.cfg["temple"])
        size = m.addMenu("Size of the windows")
        each, now = QActionGroup(size), {self.cfg["sizes"].get(n, look.zoom()) for n in self.SIZED}
        for name, v in (("Small", .8), ("As usual", 1.0), ("Large", 1.25), ("Very large", 1.5)):
            add(name, lambda _=0, v=v: self.set_sizes(v), now == {v}, each, size)
        shown = m.addMenu("Streaming")
        add("Show the overlay to my viewers", self.toggle_share, self.cfg["share"], None, shown)
        add("Larger letters", self.toggle_large, self.cfg["large"], None, shown)
        add("Temple tries in the ring by the minimap", self.toggle_crystals, self.cfg["show_crystals"])
        add("Missing bonuses on the campaign map", self.toggle_map, self.cfg["map"])
        add("What am I missing\tCtrl+Alt+M", self.show_missing)
        add("Read the temple again\tCtrl+Alt+R", self.refresh_temple)
        add("Temple planner\tCtrl+Alt+T", self.open_planner)
        add("Stash tracker\tCtrl+Alt+S", self.open_tracker)
        add("Worth of all tabs beside the stash", self.toggle_stashes, self.cfg["overall"])
        add("Keep stash history", self.toggle_track, self.cfg["track"])
        m.addSeparator()
        sub = m.addMenu("League")
        group = QActionGroup(sub)
        for name in self.leagues or [self.cfg["league"] or "Loading…"]:
            add(name, lambda _=0, n=name: self.set_league(n), name == self.cfg["league"], group, sub)
        add("Refresh prices", lambda: self.refresh_prices(True))
        m.addSeparator()
        if update.repository():
            if self.newer:
                add("Updating…" if self.updating else f"Update to {self.newer['version']} and restart", self.get_update)
            else:
                add(f"Look for updates now (this is {update.version()})", lambda: self.look_for_update(True))
            add("Look for updates once a day", self.toggle_updates, self.cfg["updates"])
            m.addSeparator()
        add("How to use it", self.greet)
        add("Quit", self.quit)

    def toggle_share(self):
        self.cfg["share"] = screen.shared = not self.cfg["share"]
        self.save()
        self.build_menu()
        for w in self.qt.topLevelWidgets():
            if isinstance(w, (Glass, Planner)) and w.isVisible():
                screen.hide_from_capture(w.winId())

    def toggle_large(self):
        """Larger letters at once, also in what is open. What the player made of the windows with the corner is forgotten."""
        self.cfg["sizes"] = {}
        self.flip("large")
        look.large = self.cfg["large"]
        self.draw_sizes()
        self.labels.update()

    # ---------- how large the windows are ----------
    SIZED = ("sheet", "price", "craft")

    def scale(self, name):
        area = self.rect or self.qt.primaryScreen().availableGeometry().getRect()
        return sheet_view.scale(area[3], self.cfg["sizes"].get(name))

    def draw_sizes(self):
        """In what is open, or stepped aside for a moment."""
        area = self.rect or self.qt.primaryScreen().availableGeometry().getRect()
        for name in self.SIZED:
            w = getattr(self, f"{name}_window")
            if w and (w.isVisible() or getattr(self, f"{name}_back")):
                w.style(self.scale(name), area)
                w.fit()

    def set_sizes(self, size):
        self.cfg["sizes"] = dict.fromkeys(self.SIZED, size)
        self.save()
        self.build_menu()
        self.draw_sizes()

    def window_sized(self, name, s):
        """The player dragged the corner of a window. Each remembers its own size. 0: as usual again."""
        area = self.rect or self.qt.primaryScreen().availableGeometry().getRect()
        self.cfg["sizes"].pop(name, None)
        if s:
            self.cfg["sizes"][name] = round(s / sheet_view.scale(area[3], 1.0), 3)
        elif look.large:
            self.cfg["sizes"][name] = 1.0
        self.save()
        self.build_menu()
        if not s:
            self.draw_sizes()

    def stream(self, on):
        """The one tick in the start window: both at once."""
        if self.cfg["share"] != on:
            self.toggle_share()
        if self.cfg["large"] != on:
            self.toggle_large()

    def hotkey(self, what):
        if what == "unit":
            self.set_unit(prices.UNITS[(prices.UNITS.index(self.cfg["unit"]) + 1) % 3])
        elif what == "labels":
            self.cfg["labels"] = not self.cfg["labels"]
            self.save()
            self.build_menu()
            self.draw_stash()
        elif what == "tracker":
            self.open_tracker()
        elif what == "refresh":
            self.refresh_temple()
        elif what == "missing":
            self.show_missing()
        elif what in ("sheet", "find") and not self.cfg["sheet"] or what in ("prices", "ask") and not self.cfg["prices"]:
            pass
        elif what == "sheet":
            self.toggle_sheet()
        elif what == "find":
            self.find_in_sheet()
        elif what == "adviser":
            self.toggle_adviser()
        elif what == "prices":
            self.toggle_prices()
        elif what == "ask":
            self.price_asked = asked = time.monotonic()
            wait = self.copy_item()     # the game copies the item, and on_clipboard asks for its price
            QTimer.singleShot(600 + wait, lambda: self.nothing_there(asked))
        elif what == "craft":
            self.price_asked, self.keys_down, self.craft_asked = 0.0, time.monotonic() + .7, time.monotonic() + 1.4
            self.keys_down += self.copy_item() / 1000       # with Alt held the game names every modifier, and on_clipboard opens the adviser
        else:
            self.open_planner()

    def copy_item(self):
        """Has the game copy the item under the mouse, also when the player typed in one of our windows just before.
        Returns how long that waits, in milliseconds."""
        if not screen.to_game():
            screen.copy_item()
            return 0
        QTimer.singleShot(120, self.copy_now)
        return 120

    def copy_now(self):
        rect = screen.game_rect()
        if rect:                        # else the game did not come to the front, and the keys would go elsewhere
            if not self.rect:
                self.on_game(rect)      # the watcher finds it only half a second later
            screen.copy_item()

    def set_unit(self, unit):
        self.cfg["unit"] = unit
        self.save()
        self.build_menu()
        self.draw_stash()
        self.draw_tracker()
        self.draw_vaults()
        self.draw_sheet()
        for w in (self.craft_window, self.price_window):
            if w and w.isVisible():
                w.fit()

    def set_league(self, name):
        if name not in self.leagues or name == self.cfg["league"]:
            return
        self.track_flush()          # what is on screen belongs to the league it was read in
        self.track_open = None
        self.cfg["league"] = name
        self.book = None
        self.save()
        self.build_menu()
        self.draw_stash()
        self.refresh_prices(True)

    def toggle_temple(self):
        self.cfg["temple"] = self.watch.want_console = not self.cfg["temple"]
        self.save()
        self.build_menu()
        self.draw_temple()

    # ---------- that it runs ----------
    def greet(self, note=""):
        """The window with the keys, and whether the game was found."""
        if not self.hello:
            self.hello = hello.Hello(update.version(), self.icon(), self.game_state, self.main_keys, lambda: self.cfg["share"] and self.cfg["large"], self.runs_known)
            self.hello.streamed.connect(self.stream)
            self.hello.counted.connect(lambda on: on != self.cfg["show_crystals"] and self.toggle_crystals())
        self.hello.open(note if isinstance(note, str) else "")
        if not self.cfg["greeted"]:
            self.cfg["greeted"] = True
            self.save()

    def started(self):
        """The player started the package: it opens no window of its own, so it says that it runs."""
        if self.cfg["greeted"]:
            self.tray.showMessage("Blood Exile 2", "It is running. Click its icon by the clock to see the keys.", self.icon())
        else:
            self.greet()

    def knocked(self, version):
        """It was started once more."""
        ours = update.version()
        self.greet("" if version == ours else f"You started version {version}, but version {ours} was running already. To use the other one, right-click the icon by the clock, choose Quit and start it again.")

    def game_state(self):
        if self.rect or screen.game_open():
            return True, "Path of Exile 2 is open. Click into the game, then use these keys:"
        return False, "Path of Exile 2 is not open yet. Start it, then use these keys in the game:"

    def main_keys(self):
        return [k for k, on in ((("Ctrl+Alt+G", "Cheat sheet: what helps where you are"), self.cfg["sheet"]),
                                (("Alt+E", "On an item: what it costs"), self.cfg["prices"] and self.cfg["alt_e"]),
                                (("Alt+C", "On an item: how to craft it, in your hideout and in towns"), True),
                                (("Ctrl+Alt+S", "What your stash is worth. Open a currency tab first"), True)) if on]

    def runs_known(self):
        """(whether the blood core is shown, what the app knows for it)."""
        got = self.cfg["crystals"]
        off = " The small map is switched off in the game's options (Show Corner Map). Switch it on: the app counts the beacons there." if history.small_map() is False else ""
        if not got:
            return self.cfg["show_crystals"], "Open the Temple Console in the game once, for a few seconds: there the app reads how many crystals you have. Then the core appears." + off
        runs, at, won = got[0] // crystals.PER_RUN + self.cfg["run_paid"], self.cfg["crystals_at"], self.cfg["crystals_won"]
        words = f"{runs} run{'' if runs == 1 else 's'}, {got[0]} of {got[1]} crystals."
        if at:
            words += f" Read at the Temple Console on {time.strftime('%d %B, %H:%M', time.localtime(at))}, {won or 'none'} counted in maps since."
        if not self.runs_sure():
            words += " Each character has crystals of its own, and you picked one since: open the console once."
        if not history.log_file():
            words += " The game's log was not found."
        return self.cfg["show_crystals"], words + off + " The core hides while the stash, the bag or the world map is open."

    def runs_sure(self):
        """Whether the number is that of the character that is played: none was picked since the console told it."""
        return not 0 < self.cfg["crystals_at"] < self.place.login

    # ---------- updates: found by itself, installed only when asked ----------
    def toggle_updates(self):
        self.cfg["updates"] = not self.cfg["updates"]
        self.save()
        self.build_menu()

    def look_for_update(self, now=False):
        if not update.repository() or self.newer:
            return
        if not now and (not self.cfg["updates"] or self.asked and time.monotonic() - self.asked < update.EVERY):
            return
        self.asked = time.monotonic()

        def work():
            try:
                found, wrong = update.check(), ""
            except Exception as e:
                print("update:", e, file=sys.stderr)
                found, wrong = None, "GitHub can't be reached"
            self.update_seen.emit(found, (wrong or "This is the newest version") if now else "")
        threading.Thread(target=work, daemon=True).start()

    def on_update_seen(self, found, say):
        if found:
            self.newer = found
            self.tray.setToolTip(f"Version {found['version']} is available: right-click to update")
            self.build_menu()
            say = say and f"Version {found['version']} is available: right-click the icon to update"
        if say:
            self.tray.showMessage("Blood Exile 2", say, self.icon())

    def get_update(self):
        if self.updating:
            return
        self.updating = True
        self.build_menu()

        def work():
            try:
                self.update_loaded.emit(update.download(self.newer), "")
            except Exception as e:
                print("update:", e, file=sys.stderr)
                self.update_loaded.emit(None, str(e))
        threading.Thread(target=work, daemon=True).start()

    def on_update_loaded(self, ready, wrong):
        self.updating = False
        if ready:
            self.restart = True
            self.quit()
            return
        self.build_menu()
        if ready is False:
            QDesktopServices.openUrl(QUrl(f"https://github.com/{update.repository()}/releases/latest"))
            wrong = "This update needs the full download. Its page is open in your browser."
        self.tray.showMessage("Blood Exile 2", wrong, self.icon())

    # ---------- prices ----------
    def refresh_prices(self, now=False):
        if self.fetching or (not now and self.book and time.time() - self.book.when < prices.REFRESH):
            return
        # nobody is looking: leave the price site alone
        if not now and self.book and self.rect is None:
            return
        self.fetching = True
        threading.Thread(target=self._fetch, args=(self.cfg["league"],), daemon=True).start()

    def _fetch(self, league):
        try:
            names = prices.leagues()
            self.leagues_ready.emit(names)
            league = league if league in names else names[0]
            book = prices.fetch(league)
            prices.save(book, STORE / "prices.json")
            self.book_ready.emit(book)
        except Exception as e:      # offline, site down, format changed: say so and keep the last prices
            print("prices:", e, file=sys.stderr)
            self.book_ready.emit(prices.load(STORE / "prices.json", league))

    def got_leagues(self, names):
        self.leagues = names
        if self.cfg["league"] not in names:
            self.track_flush()
            self.track_open = None
            self.cfg["league"] = names[0]
            self.save()
        self.build_menu()

    def got_book(self, book):
        self.fetching = False
        self.failed = book is None or time.time() - book.when > 120
        if book and book.league == self.cfg["league"] and (not self.book or book.when >= self.book.when):
            self.book = book
            self.tracker.set_book(book)
            self.draw_tracker()
        self.draw_stash()
        self.draw_sheet()
        if self.price_window and self.price_window.isVisible():
            self.price_window.fit()
        w = self.craft_window
        if w and w.isVisible() and self.book and self.book.when != self.craft_book:
            for job in w.jobs:
                job.whole = False
            self.advise()
        if self.sheet_window and self.sheet_window.isVisible():
            self.refresh_uniques()
        if book and book.league != self.cfg["league"]:
            self.refresh_prices(True)   # the league was changed while this was loading

    def price_note(self, unknown):
        if not self.book:
            return ("No prices: poe.ninja can't be reached", True) if self.failed else ("Loading prices…", False)
        age = int((time.time() - self.book.when) / 60)
        note = f"{unknown} not priced · " if unknown else ""
        note += "prices from " + time.strftime("%H:%M" if age < 720 else "%d %b %H:%M", time.localtime(self.book.when))
        note += " · " + self.book.league
        return note, age > 45

    # ---------- the stash ----------
    def on_game(self, rect):
        self.rect = rect
        self.keys.claim(rect is not None or self.keys.on and screen.ours_in_front())       # after typing a wish Alt+C goes on
        if rect is None:
            self.ask_look.stop()
            self.steps.stop()
            self.crystal_look.stop()
            for w in (self.labels, self.bar, self.view, self.view_bar, self.map_view, self.vault_view, self.crystal_view, self.stashes_view, self.stashes_button, self.item_view):
                w.hide()
            for job in self.craft_window.jobs if self.craft_window else ():
                if job.frame:
                    job.frame.hide()
            self.keys_look.stop()
            QTimer.singleShot(300, self.leave_sheet)
        else:
            self.steps.start()
            self.follow_player()
            self.mind_alt_e()
            self.ask_look.start()
            if self.may_craft():
                self.keys_look.start()
            self.want_picture = min(self.want_picture, time.monotonic() + 3)        # back from the cutting tool
            if self.sheet_back and self.sheet_window:
                self.sheet_window.show()
            if self.craft_back and self.craft_window:
                self.craft_window.show()
            if self.price_back and self.price_window:
                self.price_window.show()
            self.sheet_back = self.craft_back = self.price_back = False
            self.draw_crystals()
            self.refresh_prices()

    def on_stash(self, state):
        self.state = state
        self.draw_stash()
        self.track(state)
        self.sheet_here()

    # ---------- the tracker ----------
    def track(self, state):
        """Stores a tab once it has been read in full and stands still."""
        league = self.cfg["league"]
        if not state or state["guild"] or not self.cfg["track"] or not league:
            self.track_flush()
            self.track_open = None
            return
        if self.track_open is None or self.track_open[0] != state["tab"]:
            self.track_flush()
            self.track_open = [state["tab"], None]      # the tab, and what was stored of it
        tab, stored = self.track_open
        held = tracker.contents(state, self.tracker.league(league)["tabs"].get(tab, {}).get("items"))
        if held is None or held == (self.track_new[2] if self.track_new else stored):
            return
        self.track_new = (league, tab, held)
        # the first look at a tab has to last; later changes were already seen twice
        self.track_wait.start(1500 if stored is None else 500)

    def track_flush(self):
        """The stash was closed: keep a change that was already certain."""
        if self.track_new and self.track_open and self.track_open[1] is not None:
            self.track_store()
        self.track_wait.stop()
        self.track_new = None

    def track_store(self):
        if not self.track_new:
            return
        (league, tab, held), self.track_new = self.track_new, None
        self.track_open = [tab, held]
        try:
            self.tracker.record(league, tab, held)
        except OSError as e:
            print("tracker:", e, file=sys.stderr)
        self.draw_tracker()
        self.draw_stash()       # the overall total

    def toggle_missing(self):
        self.cfg["missing"] = not self.cfg["missing"]
        self.save()
        self.build_menu()
        self.draw_stash()

    def toggle_stashes(self):
        self.cfg["overall"] = not self.cfg["overall"]
        self.save()
        self.build_menu()
        self.draw_stash()

    def toggle_track(self):
        self.cfg["track"] = not self.cfg["track"]
        self.save()
        self.build_menu()
        self.track(self.state)

    def draw_tracker(self):
        if self.tracker_window:
            self.tracker_window.show_now(self.cfg["league"] or "", self.cfg["unit"])

    def open_tracker(self):
        if self.tracker_window:
            self.tracker_window.raise_()
            return
        from tracker_view import TrackerWindow
        self.tracker_window = w = TrackerWindow(self.tracker)
        w.setWindowIcon(self.icon())
        w.unit_picked.connect(self.set_unit)
        w.closed.connect(self.tracker_closed)
        self.beside_game(w, 980, 760)
        self.draw_tracker()
        w.show()
        w.raise_()

    def tracker_closed(self):
        self.tracker_window.deleteLater()
        self.tracker_window = None

    def draw_stash(self):
        st = self.state
        if not st or not self.rect:
            self.pointer.stop()
            self.labels.hide()
            self.bar.hide()
            self.stashes_view.hide()
            self.stashes_button.hide()
            self.item_view.hide()
            return
        gx, gy, gw, gh = self.rect
        s, unit = st["scale"], self.cfg["unit"]
        rows, total, unknown = valued(st, self.book, unit)
        pw, ph = reader.panel_size(gh)
        if self.cfg["labels"]:
            self.labels.place(gx, gy, pw, ph)
            self.labels.set(st, rows, not_owned(st, self.book, unit) if self.cfg["missing"] else {})
            self.follow_mouse()
            if not self.labels.isVisible():
                self.labels.show()
            if not self.pointer.isActive():
                self.pointer.start()
        else:
            self.pointer.stop()
            self.labels.hide()
        bottom = st["origin"][1] - reader.ORIGIN[1] * s + 1130 * s
        lowest = max(st["origin"][1] + (sl["y"] + sl["h"]) * s for sl in st["slots"] if not sl.get("opt"))
        self.bar.place(gx + 40 * s, gy + max(bottom, lowest + 6 * s), 916 * s, 38 * s)
        note, stale = self.price_note(unknown)
        if st["unseen"] and self.book:
            note, stale = f"{st['unseen']} slots still covered · " + note, True
        # the slots already say it all; the item under the mouse is only named when they are off
        item = None if self.cfg["labels"] else rows.get(st["hover"])
        league, overall = self.cfg["league"], None
        if self.cfg["track"] and not st["guild"] and self.tracker.rates and self.tracker.price_league == league \
                and self.tracker.league(league)["tabs"]:
            overall = self.tracker.total(league) * self.tracker.rates[unit]
        self.bar.set(s, unit, total, note, item, stale, bool(st["unseen"] or unknown), overall)
        if not self.bar.isVisible():
            self.bar.show()
        self.draw_item(st, rows, gx + pw + 14 * s, gy + ph - 20 * s, s)
        v, b = self.stashes_view, self.stashes_button
        if overall is None:
            b.hide()
            v.hide()
            return
        b.set(self.cfg["overall"])
        b.place(gx + (b.AT[0] - b.SIZE / 2) * s, gy + (b.AT[1] - b.SIZE / 2) * s, b.SIZE * s, b.SIZE * s)
        if not b.isVisible():
            b.show()
        if not self.cfg["overall"]:
            v.hide()
            return
        rate = self.tracker.rates[unit]
        rows = [(tab, worth * rate) for tab, worth, _ in self.tracker.tabs(league)]
        left = sum(lay["tab"] not in dict(rows) for lay in reader.LAYOUTS)
        if left:
            rows.append((f"{left} more tab{'s' if left > 1 else ''}", None))
        v.set(rows, overall, st["tab"], unit, s)
        v.place(gx + pw + 14 * s, gy + 150 * s, v.WIDE * s, v.height_for(len(rows), s))
        if not v.isVisible():
            v.show()

    def follow_mouse(self):
        """Hides the numbers under the game's own item box, at once when the mouse gets to an item."""
        st = self.state
        if not st or not self.rect:
            return
        x, y = screen.cursor()
        self.labels.hide_under(self.tip.look(st, x - self.rect[0], y - self.rect[1], time.monotonic()))

    def draw_item(self, st, rows, x, bottom, s):
        """The box about the item under the mouse, beside the stash."""
        v, i, unit = self.item_view, st["hover"], self.cfg["unit"]
        slot = st["slots"][i] if i is not None else None
        name, count, _, stack = rows.get(i, (slot and not slot.get("opt") and slot["name"], 0, None, None))
        if not name:
            v.hide()
            return
        worth = self.book.divine.get(name) if self.book else None
        each = None if worth is None else prices.readable(worth, unit, self.book.rates)
        tall = v.set(name, count, each, stack, unit, i in rows, s)
        v.place(x, bottom - tall, v.WIDE * s, tall)
        if not v.isVisible():
            v.show()

    # ---------- the campaign map ----------
    def on_map(self, got):
        if not got or not self.rect or not self.cfg["map"]:
            self.map_view.hide()
            return
        self.listed = False
        me = self.character()
        title, rows, note = mapreader.summary(got, history.known(me) if me else {})
        if me and got["act"]:       # the buffs are not in the log, so remember what the map showed
            seen = self.cfg.setdefault("seen", {}).setdefault(me.name, {})
            new = {name: state for state, name, *_ in rows if state in ("open", "done")}
            if new.items() - seen.items():
                seen.update(new)
                self.save()
        states = {r[0] for r in rows}
        self.show_list(got, title, rows, [n for n in (
            note, "– you have not been in that area yet" if "away" in states else "",
            "· the map does not show these, check them yourself" if "ask" in states else "") if n])

    def show_list(self, got, title, rows, notes):
        self.map_view.place(*self.rect)
        self.map_view.set(got, reader.scale_for(self.rect[3]), (title, rows, notes))
        self.map_view.show()

    def _read_log(self):
        h = history.History()
        try:
            h.read()
        except OSError as e:
            print("log:", e, file=sys.stderr)
        self.log_ready.emit(h)

    def got_log(self, h):
        if h.at > self.history.at:
            self.history = h

    def character(self):
        """The character played last, from the game's log file, or None."""
        try:
            self.history.read()
        except OSError:
            print("the game's log file could not be read")
        me = self.history.now
        return me if me and me.name else None

    def show_missing(self):
        """The list for all acts at once; the same key closes it."""
        if not self.rect or (self.listed and self.map_view.isVisible()):
            self.map_view.hide()
            self.listed = False
            return
        me = self.character()
        if not me:
            self.show_list({"act": None, "marks": []}, "The game's log file was not found", [], [])
        else:
            sure, unsure, done = history.missing(me, self.cfg.get("seen", {}).get(me.name, {}))
            row = lambda state, r: (state, r[1], f"Act {r[0]}, {r[2]}" if r[0] < 7 else r[2], r[3])
            self.show_list({"act": None, "marks": []}, f"Level {me.level} character: {len(sure)} missing",
                           [row("open", r) for r in sure] + [row("ask", r) for r in unsure],
                           [f"{len(done)} more you already have"]
                           + ["· open that act's map (U) once and I will know"] * bool(unsure))
        self.listed = True

    def toggle_map(self):
        self.cfg["map"] = self.watch.want_map = not self.cfg["map"]
        self.save()
        self.build_menu()

    # ---------- the temple ----------
    def on_console_open(self, is_open):
        self.console_open = is_open
        self.vaults = []
        self.draw_vaults()
        self.draw_crystals()
        if is_open:
            self.refresh_uniques()
            self.idle.stop()
            self.view.set({"state": "looking"}, reader.scale_for(self.rect[3]) if self.rect else 0.9)
            self.sheet_here()
        else:
            self.idle.start()
            self.slow.stop()
            if self.temple:
                self.temple.forget()
        self.draw_temple()

    def on_console(self, got):
        rgb, rect = got
        if not self.console_open or not self.cfg["temple"]:
            return
        self.start_temple()
        h, w, _ = rgb.shape
        img = QImage(rgb.tobytes(), w, h, w * 3, QImage.Format.Format_RGB888)
        buf = QBuffer()
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        img.save(buf, "BMP")
        self.temple.look(bytes(buf.data()))
        self.slow.start()

    # the crystals that power the temple
    def on_crystals(self, count, limit, paid=None):
        """Read at the console."""
        had = self.cfg["crystals"]
        if had and had[0] != count:             # to see afterwards how good the counting in the maps was
            print(time.strftime("%Y-%m-%d %H:%M:%S"), f"crystals: {had[0]} counted, {count} at the console", file=sys.stderr, flush=True)
        self.cfg.update(crystals=[count, limit], crystals_at=round(time.time()), crystals_won=0)
        if paid is not None:
            self.cfg["run_paid"] = paid
        self.save()
        if not had:
            self.mind_beacons()
        self.draw_crystals()

    def on_crystal_won(self):
        got = self.cfg["crystals"]
        if got and got[0] < got[1]:
            self.cfg.update(crystals=[got[0] + 1, got[1]], crystals_won=self.cfg["crystals_won"] + 1)
            print(time.strftime("%Y-%m-%d %H:%M:%S"), f"crystals: {got[0] + 1}, one from a beacon", file=sys.stderr, flush=True)
            self.save()
            self.draw_crystals()

    def on_panel(self, covered):
        self.covered = covered
        self.draw_crystals()

    def crystals_by_log(self):
        """The player went somewhere: a new temple uses up the run that was paid for, and in a map there may be beacons."""
        code = self.place.code or ""
        if code.startswith("IncursionTemple") and self.place.seed != self.cfg["temple_seed"]:
            self.cfg.update(temple_seed=self.place.seed, run_paid=False)        # coming back through a portal is no new run
            self.save()
        self.mind_beacons()
        self.draw_crystals()

    def mind_beacons(self):
        """Beacons are looked for where they can be. Without the game's log that is everywhere: then nothing tells the area."""
        code = self.place.code
        here = bool(self.cfg["crystals"]) and self.cfg["show_crystals"] and (code is None or not self.may_craft() and not code.startswith("Incursion"))
        self.watch.beacons = crystals.Beacons() if here else None

    def toggle_crystals(self):
        self.cfg["show_crystals"] = not self.cfg["show_crystals"]
        self.save()
        self.build_menu()
        self.mind_beacons()
        self.draw_crystals()

    def draw_crystals(self):
        got, v = self.cfg["crystals"], self.crystal_view
        # the console has a counter of its own; the world map, the stash and the bag cover the place
        if not (got and self.rect and self.cfg["show_crystals"]) or self.covered or self.stash_open or self.bag or self.console_open:
            self.crystal_look.stop()
            v.hide()
            return
        gx, gy, gw, gh = self.rect
        s = reader.scale_for(gh)
        v.set(*got, self.cfg["run_paid"], self.runs_sure())
        d = v.across(s)
        # beside the minimap, which is some 402 units wide; below 310 begin the quests and the bonuses of the area, which are wider
        v.place(gx + gw - 414 * s - d, gy + 304 * s - d, d, d)
        self.crystal_look.start()
        self.make_way()

    def make_way(self):
        """The ring steps aside while the mouse is near, so that nothing of the game is ever hidden behind it."""
        v = self.crystal_view
        x, y = screen.cursor()
        g = v.geometry()
        near = g.width() * .6
        v.setVisible(not g.adjusted(round(-near), round(-near), round(near), round(near)).contains(x, y))

    def on_stash_open(self, is_open):
        self.stash_open = is_open
        self.draw_crystals()
        if is_open:
            self.sheet_aside()

    # the unique in a Reliquary Vault
    def on_vault(self, name):
        if not self.console_open or not self.cfg["temple"]:
            return
        self.refresh_uniques()
        if name or not self.vaults:
            self.vaults = [name] + [v for v in self.vaults if v and v != name][:2]
        self.draw_vaults()

    def refresh_uniques(self):
        got = self.unique_prices
        if self.asking or not self.book or got and got["league"] == self.cfg["league"] and time.time() - got["when"] < 1800:
            return
        self.asking, league = True, self.cfg["league"]

        def load():
            try:
                pages = prices.unique_pages(league)
                found, what = prices.parse_uniques(pages), prices.unique_facts(pages)
            except Exception as e:
                print("unique prices:", e, file=sys.stderr)
                found = what = None
            self.uniques_ready.emit({"league": league, "when": time.time(), "prices": found, "facts": what})
        threading.Thread(target=load, daemon=True).start()

    def got_uniques(self, got):
        self.asking, old = False, self.unique_prices
        if got["prices"] or not old or old["league"] != got["league"]:
            self.unique_prices = got if got["prices"] else {**got, "when": 0}
            self.unique_facts = got.get("facts") or {}
            self.unique_rows = [sheet.Row(n, f"{base}. " + ". ".join(sheet.plain(t) for t in mods), item=n, kind="Items") for n, (base, mods, _) in self.unique_facts.items()]
        self.draw_vaults()
        self.draw_sheet()

    def vault_row(self, name):
        if not name:
            return "", "", "The item's name could not be read"
        got = self.unique_prices
        if not got or got["league"] != self.cfg["league"] or not self.book:
            return name, "…", "loading the price"
        if not got["prices"]:
            return name, "?", "poe.ninja can't be reached"
        if name not in got["prices"]:
            return name, "?", "no uncorrupted copy for sale"
        low, high, copies = got["prices"][name]
        unit, rate = self.cfg["unit"], self.book.rates[self.cfg["unit"]]
        price = prices.show(low * rate)
        if prices.show(high * rate) != price:
            price += " – " + prices.show(high * rate)
        return name, f"{price} {({'divine': 'div', 'exalted': 'ex', 'chaos': 'chaos'})[unit]}", f"not corrupted · {copies:,} for sale"

    def draw_vaults(self):
        if not (self.vaults and self.console_open and self.rect):
            self.vault_view.hide()
            return
        gx, gy, _, gh = self.rect
        s = reader.scale_for(gh)
        v = self.vault_view
        v.place(gx + 14 * s, gy + 14 * s, v.WIDE * s, v.ROW * s * len(self.vaults))
        v.set([self.vault_row(n) for n in self.vaults], s)
        v.show()

    def start_temple(self):
        if not self.temple:
            import temple
            self.temple = temple.Temple(STORE, self)
            self.temple.answer.connect(self.on_answer)

    def on_slow(self):
        if self.console_open and self.rect and not self.view.plan:
            self.view.set({"state": "looking"}, reader.scale_for(self.rect[3]))
            self.draw_temple()

    def on_answer(self, msg):
        self.slow.stop()
        if self.console_open and self.rect:
            if msg["state"] == "changed":
                self.watch.again = True     # seen once; it counts when a second look agrees
                return
            if msg["state"] != "plan" and self.view.plan and not msg.get("old"):
                return                      # a tooltip or a moving card: the plan still holds
            self.view.set(msg, reader.scale_for(self.rect[3]))
            self.draw_temple()

    def draw_temple(self):
        if not (self.console_open and self.rect and self.cfg["temple"]):
            self.view.hide()
            self.view_bar.hide()
            return
        gx, gy, gw, gh = self.rect
        s = reader.scale_for(gh)
        self.view.place(gx, gy, gw, gh)
        self.view.setVisible(self.shown)
        if (self.view_bar.s, self.view_bar.shown) != (s, self.shown):
            self.view_bar.s, self.view_bar.shown = s, self.shown
            self.view_bar.update()
        self.view_bar.place(gx + gw - 494 * s, gy + 300 * s, 470 * s, 42 * s)
        self.view_bar.show()

    def temple_button(self, what):
        if what == "refresh":
            self.refresh_temple()
        elif what == "planner":
            self.open_planner()
        else:
            self.shown = not self.shown
            self.draw_temple()

    def refresh_temple(self):
        """Forget the proposal and read the console again from nothing."""
        if not (self.console_open and self.rect and self.cfg["temple"]):
            return
        self.shown = True
        self.vaults = []
        self.view.set({"state": "looking"}, reader.scale_for(self.rect[3]))
        if self.temple:
            self.temple.fresh()
        self.watch.fresh = True
        self.draw_temple()
        self.draw_vaults()

    def open_planner(self):
        from PySide6.QtWebEngineWidgets import QWebEngineView
        if self.planner:
            self.planner.raise_()
            self.planner.activateWindow()
            return
        self.start_temple()
        self.idle.stop()
        self.planner = Planner()
        self.planner.setWindowTitle("Temple planner")
        self.planner.setWindowIcon(self.icon())
        web = QWebEngineView(self.planner)
        web.setPage(self.temple.page)
        self.planner.setCentralWidget(web)
        if self.rect:
            x, y, w, h = self.rect
        else:
            x, y, w, h = self.qt.primaryScreen().availableGeometry().getRect()
        pw, ph = min(1400, w - 60), min(1050, h - 100)
        self.planner.setGeometry(x + (w - pw) // 2, y + (h - ph) // 2 + 15, pw, ph)     # 15: its title bar
        self.planner.closed.connect(self.planner_closed)
        self.planner.show()
        self.planner.raise_()
        self.planner.activateWindow()

    # ---------- the cheat sheet ----------
    def cost(self, name, raw=False, times=1):
        """The price of an item as text in the chosen currency (raw: in divines), or None."""
        worth = self.book.divine.get(name) if self.book else None
        if worth is None and self.unique_prices and self.unique_prices["league"] == self.cfg["league"]:
            worth = ((self.unique_prices["prices"] or {}).get(name) or [None])[0]
        if worth is None or not self.book:
            return None
        if raw:
            return worth * times
        value, unit = prices.readable(worth * times, self.cfg["unit"], self.book.rates)
        return f"{prices.show(value)} {SHORT[unit]}"

    def flip(self, what):
        self.cfg[what] = not self.cfg[what]
        self.save()
        self.build_menu()

    def use_sheet(self):
        """Switched off there is no window and there are no shortcuts."""
        self.keys.with_sheet(not self.cfg["sheet"])
        self.flip("sheet")
        if not self.cfg["sheet"] and self.sheet_window:
            self.sheet_window.close()

    def use_prices(self):
        """Switched off there is no window, no shortcut and no question to the trade site: another app can do it."""
        self.keys.with_prices(not self.cfg["prices"])
        self.flip("prices")
        self.price_back = False
        if not self.cfg["prices"] and self.price_window:
            self.price_window.close()
        self.mind_alt_e()

    def set_sheet_key(self, key):
        self.cfg["sheet_key"] = key
        self.save()
        self.build_menu()
        self.keys.pick(key)

    def open_sheet(self, find=False):
        """Makes the window the first time; later it only comes back. It opens on what helps right here; find: with
        what was searched the last time."""
        w = self.sheet_window
        if not w:
            self.sheet_window = w = sheet_view.SheetWindow(self.sheet, self.icons)
            w.setWindowTitle("Cheat sheet")
            w.price, w.quote, w.stock, w.here, w.live, w.extra = self.cost, self.quote, self.in_stash, self.sheet_now, self.live_rows, lambda: self.unique_rows
            w.copied.connect(self.copy)
            w.marked.connect(self.change_mark)
            w.moved.connect(self.sheet_moved)
            w.sized.connect(lambda s: self.window_sized("sheet", s))
            w.wanted.connect(self.sheet_drawings)
            w.left.connect(lambda: QTimer.singleShot(300, self.leave_sheet))
            QShortcut(QKeySequence("Ctrl+Alt+G"), w, w.close)
            QShortcut(QKeySequence("Ctrl+Alt+F"), w, w.type)
        self.refresh_uniques()
        if w.isVisible():
            return w
        self.over_game, self.sheet_panel = self.rect is not None, self.panel()
        area = self.rect or self.qt.primaryScreen().availableGeometry().getRect()
        w.style(self.scale("sheet"), area)
        w.move(*self.sheet_place())
        self.sheet_foot()
        w.open_now(find)
        w.show()
        w.raise_()
        return w

    def sheet_place(self):
        """Where the sheet stands: where the player put it, else at the left edge, beside the stash if that is open."""
        x, y, gw, gh = self.rect or self.qt.primaryScreen().availableGeometry().getRect()
        s, at = self.scale("sheet"), self.cfg["sheet_at"]
        if at and len(at) == 2:                                     # four numbers are from the sheet before
            return round(x + at[0] * gw), round(y + at[1] * gh)
        left, panel = 24 * s, reader.panel_size(gh)[0]
        if self.stash_open or self.state:                           # the bag has the right side then
            left = max(24 * s, min(panel + 8 * s, gw - panel - sheet_view.SheetWindow.WIDE * s))
        return round(x + left), round(y + 140 * s)

    def sheet_aside(self):
        """The stash was opened under the sheet: it moves beside, unless the player chose its place."""
        w = self.sheet_window
        if w and w.isVisible() and self.rect and not (self.cfg["sheet_at"] and len(self.cfg["sheet_at"]) == 2):
            w.move(*self.sheet_place())
            w.fit()

    def panel(self):
        """What is open in the game right now, for picking the page."""
        return "temple" if self.console_open else self.state["tab"] if self.state else None

    def toggle_sheet(self):
        if self.sheet_window and self.sheet_window.isVisible():
            self.sheet_window.close()
        else:
            self.open_sheet()

    def find_in_sheet(self):
        self.open_sheet(True).type()

    def leave_sheet(self):
        """Something else has the keyboard. Our windows stay as long as the game can be seen: another overlay or a program
        on the other screen is no reason to go. They step aside only for a program that covers the game, and come back."""
        if self.rect is not None:
            self.apart.stop()
            return
        self.keys.claim(self.keys.on and screen.ours_in_front())
        self.apart.start()                  # what lies over the game can change without a word to us
        if screen.game_seen():
            for back, w in (("sheet_back", self.sheet_window), ("price_back", self.price_window), ("craft_back", self.craft_window)):
                if getattr(self, back) and w:
                    setattr(self, back, False)
                    w.show()
            return
        w = self.sheet_window
        if self.rect is None and self.over_game and w and w.isVisible() and not w.isActiveWindow():
            self.sheet_back = True
            w.hide()
        v = self.price_window
        if self.rect is None and v and v.isVisible() and not v.isActiveWindow():
            self.price_back = True
            v.hide()
        c = self.craft_window
        if self.rect is None and self.craft_over and c and c.isVisible() and not c.isActiveWindow() and time.monotonic() > self.want_picture:
            self.craft_back = True
            c.hide()

    def sheet_moved(self, g):
        if self.rect:
            x, y, w, h = self.rect
        else:
            x, y, w, h = self.qt.primaryScreen().availableGeometry().getRect()
        self.cfg["sheet_at"] = [(g.x() - x) / w, (g.y() - y) / h]
        self.save()

    def draw_sheet(self):
        if self.sheet_window and self.sheet_window.isVisible():
            self.sheet_foot()
            self.sheet_window.fill(True)

    def sheet_foot(self):
        w, facts = self.sheet_window, self.sheet.facts
        game = self.place.version
        old = bool(game) and game != facts["patch"]
        note, stale = self.price_note(0)
        w.foot_warn = old or stale
        w.foot = (f"The game is now {game}; these facts are from {facts['patch']}.\nLook for an update in the tray menu." if old
                  else f"Facts from {facts['patch']} · {note}")

    def live_rows(self, page):
        """The rows of a page that depends on the prices, or None for the others."""
        if page.id == "worth":
            return sheet.worth_rows(self.sheet, self.book) if self.book else []

    def sheet_now(self, fresh=False):
        """What helps where the player is: the first page of the sheet. fresh: the player asked for it, so a closed stash is closed."""
        if fresh:
            self.sheet_panel = self.panel()
        code, me = self.place.code, self.character() if self.place.code else None
        items = next(([s["name"] for s in lay["slots"] if s.get("name")] for lay in reader.LAYOUTS if lay["tab"] == self.sheet_panel), ())
        home, missing = sheet.safe(code), []
        if me and home and not self.sheet_panel:
            act = int(re.match(r"G(\d)_", code)[1]) if re.match(r"G\d_", code) else 9        # in a town of the campaign only what is behind the player
            missing = [sheet.Row(name, f"Act {a}, {area}" if a < 7 else area, value=reward, sign="plus")
                       for a, name, area, reward in history.missing(me, self.cfg.get("seen", {}).get(me.name, {}))[0] if a <= act]
        dear = []
        for name, _ in sorted(self.book.divine.items(), key=lambda x: -x[1]) if self.book else ():
            if len(dear) < 4 and not self.icons.get(name).isNull():
                dear.append(name)
        return self.sheet.now(code, self.place.level, self.sheet_panel, items, me, self.bonuses_here(me), missing, self.in_stash(), dear)

    def in_stash(self):
        """{item: how many} over all stash tabs that were opened."""
        return {n: many for n, many, *_ in self.tracker.everything(self.cfg["league"] or "")}

    def sheet_here(self, walked=False):
        """Something changed in the game: the sheet's first page follows, any other page stays."""
        w, panel = self.sheet_window, self.panel()
        if walked:
            self.sheet_panel = panel
        elif not panel or panel == self.sheet_panel:                # closing the stash takes nothing away
            return
        else:
            self.sheet_panel = panel
        if w and w.isVisible():
            area = self.sheet.area(self.place.code)
            w.went(area[0] if area else "a new area", not walked)

    def sheet_drawings(self, names):
        """Sharp pictures for what the sheet shows, from where the prices come, a few at a time; they are kept."""
        names = [n for n in names if self.book and self.book.images.get(n) and n not in self.drawn][:12]
        if not names:
            return
        self.drawn.update(names)
        images = {n: self.book.images[n] for n in names}
        threading.Thread(target=lambda: self.drawings_ready.emit(prices.drawings(images, STORE / "pictures")), daemon=True).start()

    def bonuses_here(self, me):
        """[(state, name, reward)] of the permanent bonuses in this area."""
        have = history.points(me) if me else {}
        seen = self.cfg.get("seen", {}).get(me.name, {}) if me else {}
        return [({"done": "done", "open": "open"}.get(have.get(b["name"]) or seen.get(b["name"])) or "", b["name"], b["reward"])
                for rows in mapreader.table()["acts"].values() for b in rows if b["zone"] == self.place.code]

    def change_mark(self, mod):
        self.sheet.next_mark(mod)
        self.cfg["marks"] = self.sheet.marks
        self.save()
        self.sheet_window.fill(True)

    def copy(self, text):
        self.qt.clipboard().setText(text)

    # ---------- the crafting adviser ----------
    def may_craft(self):
        """Only where nothing attacks: hideouts, towns, the Well of Souls and the like."""
        code, facts = self.place.code, self.sheet.facts
        return code is None or code in facts["friendly"] or code not in facts["areas"] and bool(re.search("hideout|town", code, re.I))

    def rest_adviser(self):
        """Switches the adviser off and gives its memory back. The items and the wishes are remembered."""
        w = self.craft_window
        self.craft_back = False
        if not w:
            return
        self.craft_kept = [(j.item, j.goals, j.spare, j.work) for j in w.jobs if j.item]
        w.close()
        for j in w.jobs:
            if j.frame:
                j.frame.deleteLater()
        w.deleteLater()
        self.craft_window = self.adviser = self.asked = None
        gc.collect()

    def close_adviser(self):
        """The window was closed: nothing goes on behind it."""
        self.craft_turn += 1
        self.want_picture = 0.0
        self.helper.stop()              # and with it goes all the memory it took
        self.drop_frames()

    def open_adviser(self):
        """Makes the window the first time; later it only comes back."""
        w = self.craft_window
        if not w:
            self.adviser = crafting.Adviser(self.sheet.facts)
            self.craft_window = w = craft_view.CraftWindow(self.sheet.facts, self.adviser)
            w.icons = self.icons
            w.setWindowTitle("Crafting adviser")
            w.price, w.total, w.worth = self.cost_of, self.in_unit, lambda name: self.book.divine.get(name, 0) if self.book else crafting.USUAL.get(name, 0)
            w.several, w.more = self.cfg["craft_several"], self.cfg["craft_more"]
            w.divine = lambda: self.book.rates["exalted"] if self.book else crafting.USUAL["Divine Orb"]
            w.budget, w.follows = self.cfg["budget"], lambda: self.cfg["craft_follow"]
            w.spend.connect(self.set_budget)
            w.more_changed.connect(self.set_more)
            w.asked.connect(self.advise)
            w.chosen.connect(self.job_chosen)
            w.several_changed.connect(self.set_several)
            w.named.connect(self.craft_base)
            w.picture.connect(self.take_picture)
            w.dropped.connect(self.read_picture)
            w.copied.connect(self.copy)
            w.moved.connect(self.craft_moved)
            w.sized.connect(lambda s: self.window_sized("craft", s))
            w.base_price.connect(self.next_base_price)
            w.left.connect(lambda: QTimer.singleShot(300, self.leave_sheet))
            w.closed.connect(self.close_adviser)
            QShortcut(QKeySequence("Ctrl+Alt+A"), w, w.close)
            for item, goals, spare, work in self.craft_kept or ():
                job = w.job if not w.job.item else w.add_job()
                job.item, job.goals, job.spare, job.work = item, goals, spare, work
            self.craft_kept = None
        if w.isVisible():
            return w
        self.craft_over = self.rect is not None
        x, y, gw, gh = self.rect or self.qt.primaryScreen().availableGeometry().getRect()
        s = self.scale("craft")
        w.style(s, (x, y, gw, gh))
        at = self.cfg["craft_at"]
        wide = w.WIDE * s
        left, top = (at[0] * gw, at[1] * gh) if at else ((gw - wide) / 2, gh * .12)
        w.move(round(x + left), round(y + top))
        w.fit()                             # which also keeps it on the screen
        w.show()
        w.raise_()
        return w

    def toggle_adviser(self):
        if self.craft_window and self.craft_window.isVisible():
            self.craft_window.close()
        elif not self.may_craft():
            self.tray.showMessage("Blood Exile 2", "The crafting adviser works in your hideout, in towns and in other friendly places.", self.icon())
        else:
            self.open_adviser()
            self.advise()           # the prices may have changed

    def craft_moved(self, g):
        x, y, w, h = self.rect or self.qt.primaryScreen().availableGeometry().getRect()
        self.cfg["craft_at"] = [(g.x() - x) / w, (g.y() - y) / h]
        self.save()

    def in_unit(self, exalted):
        """An amount in Exalted Orbs as text in the chosen currency."""
        rates = self.book.rates if self.book else {"divine": 1, "exalted": crafting.USUAL["Divine Orb"], "chaos": 15}
        small = self.cfg["unit"] == "divine" and exalted < .95 * rates["exalted"]       # "23 ex" says more than "0.1 div"
        value, unit = prices.readable(exalted / rates["exalted"], "exalted" if small else self.cfg["unit"], rates)
        return f"{prices.show(value)} {SHORT[unit]}"

    def cost_of(self, name, times=1):
        if not self.book:
            return self.in_unit(crafting.USUAL[name] * times) if name in crafting.USUAL else None
        worth = self.book.divine.get(name)
        return None if worth is None else self.in_unit(worth * times * self.book.rates["exalted"])

    def look_at_keys(self):
        if screen.held(0x12, 0x45) or screen.held(0x11, 0x45):      # Ctrl+E is PoE Overlay II's key for the same question
            self.e_down = time.monotonic()
        elif screen.held(0x11, 0x12):
            self.keys_down = time.monotonic()
        self.mind_clicks()

    def under_mouse(self):
        """The item on the bench that the mouse is on, or None."""
        mx, my = screen.cursor()
        for job in self.craft_window.jobs if self.craft_window else ():
            if job.frame_at and self.rect == job.frame_at[0]:
                x, y, w, h = job.frame_at[1]
                if x <= mx < x + w and y <= my < y + h:
                    return job
        return None

    def mind_clicks(self):
        """After a click on the item that is worked on, perhaps with an orb, the game copies it once more by itself. It is
        looked at up to three times, because the change comes from the server, and only while the mouse is on it; when
        that has left already, as soon as it comes back."""
        w, now, down = self.craft_window, time.monotonic(), screen.held(1)
        if not self.cfg["craft_follow"] or not self.rect or not w or not w.isVisible() or not self.may_craft():
            self.clicked = self.changed = None
            return
        job = self.under_mouse()
        if down:
            self.clicked = self.clicked or job
            return
        if self.clicked:
            if self.clicked is job:
                self.changed, self.looks, self.look_from = job, 3, now + .25
            self.clicked = None
        if self.changed and self.looks and job is self.changed and now >= self.look_from and not screen.held(0x10) and not screen.held(0x11) and not screen.held(0x12):
            self.looks, self.look_from, self.follow_until = self.looks - 1, now + .6, now + .5
            screen.copy_item(True)

    def followed(self, text):
        """The item was copied by itself after a click. Only a change is news."""
        item, job, w = itemtext.parse(text, self.sheet.facts), self.changed, self.craft_window
        if not item:                    # often the clipboard is emptied first, and the text comes a moment later
            return
        self.follow_until = 0.0
        if not job or job not in w.jobs or not job.item or item.base != job.item.base:
            return
        look = lambda i: (i.rarity, i.locked, i.quality, sorted((a.text, a.kind) for a in i.affixes))
        if look(item) == look(job.item):
            return
        self.changed, self.last_copy = None, (time.monotonic(), text)
        w.job, w.all = job, False
        self.craft_item(item, job.frame_at)

    def on_clipboard(self):
        """Something was copied while the game is in front. The game itself copies the item under the mouse: with
        Ctrl+C for its price, with Ctrl+Alt+C, which names every modifier, for the crafting adviser."""
        clip, w = self.qt.clipboard(), self.craft_window
        if time.monotonic() < self.want_picture and w and w.isVisible() and clip.mimeData() and clip.mimeData().hasImage():
            self.want_picture = 0.0
            self.read_picture(clip.image())
            return
        if not self.rect:
            return
        now = time.monotonic()
        if now < self.follow_until and self.changed:
            self.followed(clip.text())
            return
        if self.cfg["prices"]:
            # Alt+E asks for a price, also when another program with the same key did the copying
            cost = now - self.price_asked < 1.2 or self.cfg["alt_e"] and (now - self.e_down < .7 or screen.held(0x12, 0x45) or screen.held(0x11, 0x45))
            advice = not cost and (now - self.keys_down < .5 or screen.held(0x11, 0x12))
        else:                               # another app does the prices and may copy with Ctrl+Alt+C itself: only our own Alt+C counts
            cost, advice = False, now < self.craft_asked
        if not (cost or advice and self.may_craft() or self.cfg["prices"] and self.cfg["ask_prices"]):
            return
        text = clip.text()
        if cost and text and text == self.last_copy[1] and now - self.last_copy[0] < 1.5 and self.price_window and self.price_window.isVisible():
            self.last_copy = (now, text)
            return                      # both programs copied it
        item = itemtext.parse(text, self.sheet.facts)
        if not item:
            if cost and text.strip():
                self.no_price()
            return
        self.last_copy = (now, text)
        if not cost and self.may_craft() and (advice or "\n{ " in text):     # only Ctrl+Alt+C names the modifiers
            self.craft_item(item, self.place_of(item, screen.cursor()))
        else:
            self.ask_price(item, text)

    def set_budget(self, divines):
        self.cfg["budget"] = divines
        self.advise()

    def set_several(self, on):
        self.cfg["craft_several"] = on
        self.save()

    def set_more(self, on):
        self.cfg["craft_more"] = on
        self.save()

    def job_chosen(self):
        """Another item is open in the window: its frame is the bright one."""
        self.watch_frames()
        w = self.craft_window
        if w.item and w.pool() and w.goals and not w.job.whole and self.asked is not w.job:
            self.advise()               # the open one first

    # the frames on the items in the game
    def toggle_frame(self):
        self.cfg["craft_frame"] = not self.cfg["craft_frame"]
        self.save()
        self.build_menu()
        if not self.cfg["craft_frame"]:
            self.drop_frames()

    def place_of(self, item, where):
        """(the game's place, the item's place on the screen, what it looks like there), or None."""
        size = self.sheet.facts["craft"]["sizes"].get(item.base)
        picture = screen.grab(*self.rect) if size else None
        if picture is None:
            return None
        gx, gy, _, _ = self.rect
        st, slots = self.state, []
        if st:                          # the place for crafting in the Currency tab
            slots = [reader.slot_rect(sl, st["origin"], st["scale"]) for sl in st["slots"] if not sl["name"] and sl["w"] > 90]
        found = spot.find(picture, (where[0] - gx, where[1] - gy), size, slots)
        if not found:
            return None
        x, y, w, h = found
        return self.rect, (gx + x, gy + y, w, h), self.glance(picture[round(y):round(y + h), round(x):round(x + w)])

    def frame_job(self, job, place):
        if job.frame:
            job.frame.hide()
        job.frame_at = place
        if not place or not self.cfg["craft_frame"]:
            return
        if not job.frame:
            job.frame = craft_view.ItemFrame(self.craft_window.icons)
        job.frame.put(place[1], sheet_view.scale(place[0][3]), place[0])
        job.frame.tell(job.plan(), job.goals)
        job.frame.hush(True)
        job.frame.show()
        self.frame_look.start()

    def drop_frames(self):
        self.frame_look.stop()
        for job in self.craft_window.jobs if self.craft_window else ():
            job.frame_at = None
            if job.frame:
                job.frame.hide()

    @staticmethod
    def glance(rgb):
        """What an item looks like, small and without its edge and the corner that the frame uses."""
        h, w = rgb.shape[:2]
        ys, xs = (np.linspace(n * .12, n * .88, 24).astype(int) for n in (h, w))
        g = rgb.max(axis=2)[np.ix_(ys, xs)].astype(np.float32)
        g[15:, 13:] = 0
        g -= g.mean()
        return g / (np.sqrt((g * g).sum()) or 1)

    def in_place(self, job):
        """Whether an item can still be seen where it was."""
        if not job.frame_at or self.rect != job.frame_at[0]:
            return False
        now = screen.peek(*job.frame_at[1])
        return now is not None and float((self.glance(now) * job.frame_at[2]).sum()) > .7

    def watch_frames(self):
        """A frame stays while its item is there to be seen, and only then."""
        w = self.craft_window
        if not w:
            return
        mx, my = screen.cursor()
        for job in w.jobs:
            f = job.frame
            if not f or not job.frame_at:
                continue
            x, y, wide, tall = job.frame_at[1]
            over = x <= mx < x + wide and y <= my < y + tall
            there = over and f.isVisible() or self.in_place(job)        # an orb in the hand covers the item under the mouse
            if there:
                job.seen = time.monotonic()
            # what lies over it for a moment, such as the box of another item, is no reason to go; a closed bag is
            stays = there or self.rect and time.monotonic() - job.seen < self.PATIENCE and self.place_open(job) and not self.place_empty(job)
            f.hush(over, job is not w.job and not w.all or not there)
            if bool(stays) != f.isVisible():
                f.setVisible(bool(stays))

    PATIENCE = 6        # seconds without a sight of the item until its frame goes

    def place_empty(self, job):
        """Whether the item was taken out."""
        now = screen.peek(*job.frame_at[1]) if self.rect == job.frame_at[0] else None
        return now is None or spot.empty(now)

    def place_open(self, job):
        """Whether the bag, or the stash, that the item lies in is open."""
        gx, gy, gw, gh = self.rect
        x, y, w, h = job.frame_at[1]
        left, top, cols, rows, c = spot.grids(gw, gh)[0]
        in_bag = QRectF(gx + left, gy + top, cols * c, rows * c).contains(QPointF(x + w / 2, y + h / 2))
        return self.bag if in_bag else self.stash_open

    def craft_item(self, item, place=None):
        """An item was copied: a new one, or one that is on the bench already, after a step."""
        w = self.open_adviser()
        known = self.known_job(item, place) if w.job.item else None
        if not known and not w.several and w.job.item and w.job.item.base == item.base and (step := w.job.step()) and step.kind == "restart":
            known = w.job               # the new base that was asked for
        if w.several and w.job.item:
            w.job = known or w.add_job()
            w.all = False
        w.job.note(item, w.wished(), lambda n: self.book.divine.get(n, 0) * self.book.rates["exalted"] if self.book else crafting.USUAL.get(n, 0)) if known is w.job else w.job.work.clear()
        goals = w.goals if w.item and w.item.cls == item.cls else self.wishes_for(item)
        pool = self.adviser.pool(item.base) if item.base in self.sheet.facts["affixes"]["bases"] else None
        w.show_item(item, [g for g in goals if pool and all(k in pool.ladders for k in g.keys)], keep=known is w.job)
        self.frame_job(w.job, place if pool else None)
        self.advise()

    def known_job(self, item, place):
        """The item on the bench that this is: at the same place, of the same name, or the one that left its place."""
        jobs = [j for j in self.craft_window.jobs if j.item and j.item.base == item.base]
        if place:
            x, y, wide, tall = place[1]
            for j in jobs:
                if j.frame_at and abs(j.frame_at[1][0] - x) + abs(j.frame_at[1][1] - y) < min(wide, tall) / 2:
                    return j
        same = [j for j in jobs if j.item.rarity == item.rarity == "Rare" and j.item.name == item.name or not self.craft_window.several and j.item.level == item.level and j.item.same_as(item)]
        moved = [j for j in jobs if place and j.frame_at and not self.in_place(j)]
        return (same or moved or [None])[0]

    def wishes_for(self, item):
        return [itemtext.Goal(tuple(k), t, l, x) for k, t, l, x in self.cfg["wishes"].get(item.cls, [])]

    def white(self, base, level=82):
        cls = self.sheet.facts["affixes"]["groups"][self.sheet.facts["affixes"]["bases"][base][0]][0]
        return itemtext.Item(cls, "Normal", base, base, level)

    def craft_base(self, base):
        self.craft_item(self.white(base))

    def next_base_price(self):
        """What a new white base is counted as: the next of a few usual prices."""
        steps = (1, 5, 20, 100, 400, 2000)
        self.cfg["base_ex"] = next((s for s in steps if s > self.cfg["base_ex"]), steps[0])
        self.advise()

    def advise(self):
        """Asks for the way of the open item; only the answer to the newest question counts."""
        w = self.craft_window
        self.craft_turn += 1
        if not w or not w.item or not w.pool():
            return
        kept = [g.save() for g in w.goals]
        if self.cfg["wishes"].get(w.item.cls, []) != kept:
            self.cfg["wishes"][w.item.cls] = kept
        self.save()
        self.ask_about(w.job)

    def ask_about(self, job):
        if job.frame:
            job.frame.tell(None, job.goals)
        if not job.goals:
            job.busy = False
            return self.ask_next()
        job.busy, job.whole, self.asked = True, False, job
        self.craft_window.update()
        book = self.book
        self.craft_book = book.when if book else 0
        now = {n: d * book.rates["exalted"] for n, d in book.divine.items()} if book else crafting.USUAL
        self.helper.ask(self.craft_turn, job.item, [itemtext.Goal(g.keys, g.tier, g.least, g.text) for g in job.goals], now, book.when if book else 0, self.cfg["base_ex"], self.cfg["budget"] * self.craft_window.divine())

    def ask_next(self):
        """An item that was interrupted, or whose prices are old, gets its turn when nothing else is asked."""
        job = next((j for j in self.craft_window.jobs if j.item and j.goals and (j.busy or not j.whole)), None)
        if job:
            self.craft_turn += 1
            self.ask_about(job)

    def got_plan(self, turn, plan, last):
        w, job = self.craft_window, self.asked
        if turn != self.craft_turn or not w or job not in w.jobs:
            return
        plan = plan.unpacked(job.item) if plan else crafting.Plan(job.item, job.goals, trouble="The calculation broke off. Copy the item again to repeat it.")
        w.show_plan(plan, job)
        if job.frame:
            job.frame.tell(job.plan(), job.goals)
        if last:
            job.whole = True
            self.ask_next()

    def take_picture(self):
        """Windows' own cutting tool; what it cuts out comes back through the clipboard."""
        self.want_picture = time.monotonic() + 60
        self.craft_window.tell("Draw a box around the item you want.")
        QDesktopServices.openUrl(QUrl("ms-screenclip:"))

    def read_picture(self, image):
        if image.isNull() or not image.width() or not image.height():
            self.craft_window.tell("That is not a picture I can open.", True)
            return
        self.craft_window.tell("Reading the picture …")
        image = image.convertToFormat(QImage.Format.Format_RGB888)
        w, h, line = image.width(), image.height(), image.bytesPerLine()
        rgb = np.frombuffer(image.constBits(), np.uint8, line * h).reshape(h, line)[:, :w * 3].reshape(h, w, 3).copy()

        def work():
            try:
                lines = itemtext.read_picture(rgb)
            except Exception as e:
                print("picture:", type(e).__name__, e, file=sys.stderr)
                lines = None
            self.picture_ready.emit(lines)
        threading.Thread(target=work, daemon=True).start()

    def got_picture(self, lines):
        if not self.may_craft():
            return
        w = self.open_adviser()
        if not lines:
            w.tell("I found no text in that picture.", True)
            return
        facts = self.sheet.facts
        base = itemtext.class_in(lines, facts)
        cls = base and facts["affixes"]["groups"][facts["affixes"]["bases"][base][0]][0]
        item = w.item
        if not w.pool() or cls and cls != w.item.cls:        # the picture shows another kind of item than the one at hand
            base = base or itemtext.kind_of(lines, facts)
            if not base:
                w.tell("I found nothing in the picture that can be on an item. Draw the box around the modifiers.", True)
                return
            item = self.white(base)
        own = [itemtext.key(t) for t in facts["craft"]["implicits"].get(item.base, ())]
        found, lost = itemtext.goals_from_lines(lines, self.adviser.pool(item.base), own)
        if not found:
            w.tell("I found nothing in the picture that can be on this base.", True)
            return
        w.item = item
        goals, spare = itemtext.main_ones(found, w.pool())
        w.show_item(w.item, goals, spare)
        w.tell(f"Read {len(found)} modifier{'s' if len(found) > 1 else ''} from the picture. Take away what you don't need with ×" + (", add a grey one with a click." if spare else ".")
               + (f" {lost} more I could not read." if lost else ""), bool(lost))
        self.advise()

    # ---------- prices of single items ----------
    def open_prices(self):
        """Makes the window the first time; it opens beside the mouse, or where the player put it."""
        w = self.price_window
        if not w:
            self.asker = market.Asker(self.sheet.facts)
            self.price_window = w = price_view.PriceWindow(self.icons, self.shelf)
            w.setWindowTitle("Prices")
            w.total, w.quote = self.in_unit, self.quote
            w.volume = lambda name: self.book.more[name][2] * self.book.rates["exalted"] if self.book and name in self.book.more else None
            w.names = lambda: [*(self.book.divine if self.book else ()), *((self.unique_prices or {}).get("prices") or ())]
            w.wanted.connect(self.ask_offers)
            w.chosen.connect(self.price_of)
            w.starred.connect(self.star_item)
            w.browser.connect(self.open_site)
            w.listed.connect(self.need_drawings)
            w.moved.connect(self.prices_moved)
            w.sized.connect(lambda s: self.window_sized("price", s))
            w.left.connect(lambda: QTimer.singleShot(300, self.leave_sheet))
            w.copied.connect(self.copy)
            QShortcut(QKeySequence("Ctrl+Alt+P"), w, w.close)
        self.refresh_uniques()
        if not w.isVisible():
            x, y, gw, gh = self.rect or self.qt.primaryScreen().availableGeometry().getRect()
            s = self.scale("price")
            w.style(s, (x, y, gw, gh))
            wide, at, (mx, my) = w.WIDE * s, self.cfg["price_at"], screen.cursor()
            if at:
                w.move(round(x + at[0] * gw), round(y + at[1] * gh))
            else:                               # on the other side of the item, so that both can be seen
                w.move(round(mx - wide - 60 * s if mx > x + gw / 2 else mx + 60 * s), round(my - 160 * s))
            w.fit()
            w.show()
            w.raise_()
        return w

    def nothing_there(self, asked):
        """Alt+E, but no item came: the window says so. It never goes by itself."""
        w = self.price_window
        if w and w.isVisible() and self.price_asked == asked and self.last_copy[0] < asked and self.strange < asked:
            w.tell("No item under the mouse. Point at one and press Alt+E again.")

    def toggle_prices(self):
        w = self.price_window
        if w and w.isVisible():
            w.close()
        else:
            self.open_prices().show_list()

    def mind_alt_e(self):
        """In friendly places Alt+E is always ours; where there is fighting only while the bag is open."""
        bag = False
        if self.rect:
            gx, gy, gw, gh = self.rect
            bag = spot.bag_open(lambda x, y, w, h: screen.peek(gx + x, gy + y, w, h), gw, gh) or self.bag and self.bag_hidden()
        if bag != self.bag:
            self.bag = bag
            self.draw_crystals()
        self.keys.ask(bool(self.rect) and self.cfg["prices"] and self.cfg["alt_e"] and (bag or self.may_craft()))
        self.keys.craft(bool(self.rect) and self.may_craft())

    def bag_hidden(self):
        """The bag was open and can't be seen now: the mouse is on it, so the game's own box about an item covers it, or
        one of our windows does. Then it still counts as open."""
        gx, gy, gw, gh = self.rect
        left, top, cols, rows, c = spot.grids(gw, gh)[0]
        bag = QRectF(gx + left, gy + top, cols * c, rows * c)
        return bag.contains(QPointF(*screen.cursor())) or any(w and w.isVisible() and bag.intersects(QRectF(w.geometry())) for w in (self.price_window, self.sheet_window, self.craft_window))

    def toggle_alt_e(self):
        self.cfg["alt_e"] = not self.cfg["alt_e"]
        self.save()
        self.build_menu()
        self.mind_alt_e()

    def toggle_ask_prices(self):
        self.cfg["ask_prices"] = not self.cfg["ask_prices"]
        self.save()
        self.build_menu()

    def prices_moved(self, g):
        x, y, w, h = self.rect or self.qt.primaryScreen().availableGeometry().getRect()
        self.cfg["price_at"] = [(g.x() - x) / w, (g.y() - y) / h]
        self.save()

    def quote(self, name):
        """(price in Exalted Orbs, change in 7 days in percent) of what has a price of its own."""
        b = self.book
        if b and name == "Divine Orb":              # everything is counted in it, so its own change is that of the Exalted Orb, turned round
            t = b.trend.get("Exalted Orb")
            return b.rates["exalted"], None if t is None or t <= -99 else (100 / (100 + t) - 1) * 100
        if b and name in b.divine:
            return b.divine[name] * b.rates["exalted"], b.trend.get(name)
        u = self.unique_prices
        got = ((u or {}).get("prices") or {}).get(name) if u and u["league"] == self.cfg["league"] else None
        return (got[0] * b.rates["exalted"], (self.unique_facts.get(name) or (0, 0, None))[2]) if got and b else (None, None)

    def ask_price(self, item, text):
        self.asker = self.asker or market.Asker(self.sheet.facts)
        check = self.asker.check(item, text, lambda n: bool(self.book and n in self.book.divine))
        if check:
            self.show_price(check)
        else:
            self.no_price()

    def no_price(self):
        self.strange = time.monotonic()
        if self.price_window and self.price_window.isVisible():
            self.price_window.tell("I can't find a price for that one.", True)

    def show_price(self, check):
        w = self.open_prices()
        w.show_check(check)
        self.need_drawings()
        if check.kind == "exchange":
            self.shelf.note(check)
        self.ask_offers(check)

    def check_of(self, key):
        """What a row of the list stands for, or something that was searched by name."""
        row = self.shelf.find(key)
        if row and row["text"]:
            item = itemtext.parse(row["text"], self.sheet.facts)
            check = item and self.asker.check(item, row["text"], lambda n: bool(self.book and n in self.book.divine))
            if check:
                return check
        name = row["name"] if row else key
        if self.book and name in self.book.divine:
            return market.Check("exchange", name)
        base = (self.unique_facts.get(name) or (row or {}).get("base") and [row["base"]] or [""])[0]
        return market.Check("unique", name, base, itemtext.Item("", "Unique", name, base))

    def price_of(self, key):
        self.show_price(self.check_of(key))

    def open_site(self, what):
        """To the official trade site, in the player's own browser."""
        check = self.check_of(what) if isinstance(what, str) else what
        QDesktopServices.openUrl(QUrl.fromEncoded(market.page(self.cfg["league"], check, self.asker.exchange).encode()))

    def star_item(self, what):
        if isinstance(what, str):
            if not self.shelf.find(what):
                self.shelf.note(market.Check("exchange" if self.book and what in self.book.divine else "unique", what))
            self.shelf.star(what)
        else:
            if not self.shelf.find(what.key):
                self.shelf.note(what, what.worth())
            self.shelf.star(what.key)

    def ask_offers(self, check):
        """In the background: the offers of the trade site, or the days before of an exchange item."""
        if check.busy:
            return
        check.busy, check.note = True, ""
        league, book = self.cfg["league"], self.book

        def work():
            wrong = ""
            try:
                if check.kind == "exchange":
                    page = book.more.get(check.name) if book else None
                    if page:
                        check.unit, check.history = prices.history(league, page[0], page[1], book.rates)
                else:
                    market.look(self.site, check, league, book.rates if book else {"exalted": crafting.USUAL["Divine Orb"]},
                                book.divine if book else {n: v / crafting.USUAL["Divine Orb"] for n, v in crafting.USUAL.items()})
            except (market.Pause, ValueError) as e:
                wrong = str(e)
            except Exception as e:
                print("prices of an item:", type(e).__name__, e, file=sys.stderr)
                wrong = "poe.ninja can't be reached" if check.kind == "exchange" else "The trade site can't be reached"
            self.price_ready.emit(check, wrong)
        threading.Thread(target=work, daemon=True).start()

    def got_offers(self, check, wrong):
        check.busy, check.note = False, wrong
        w = self.price_window
        if not w or w.check is not check:
            return
        if not wrong and check.kind != "exchange" and check.total >= 0:
            self.shelf.note(check, check.worth())
        w.fit()

    def need_drawings(self):
        """Pictures of exchange items that are not in the package come from poe.ninja, once, and are kept."""
        w = self.price_window
        names = [n for n in w.shown_names() if self.book and self.book.images.get(n) and n not in self.drawn and self.icons.get(n).isNull()][:12]
        if not names:
            return
        self.drawn.update(names)
        images = {n: self.book.images[n] for n in names}

        def work():
            self.drawings_ready.emit(prices.drawings(images, STORE / "pictures"))
        threading.Thread(target=work, daemon=True).start()

    def got_drawings(self, found):
        for name, data in found.items():
            pm = QPixmap()
            if pm.loadFromData(data):
                self.icons.made[name] = pm
        if self.price_window and found:
            self.price_window.update()
        if self.sheet_window:
            self.sheet_window.pictures_came()

    # ---------- the area the player walks into ----------
    def follow_player(self):
        went = self.place.read()
        if went:
            self.crystals_by_log()
        if went and self.rect:
            self.keys_look.start() if self.may_craft() else self.keys_look.stop()
        if self.craft_window and not self.may_craft():
            self.rest_adviser()
        if went and self.rect:
            self.sheet_here(True)

    def beside_game(self, window, w, h):
        """A second screen keeps a window off the game."""
        here = self.qt.primaryScreen()
        if self.rect:
            here = self.qt.screenAt(QCursor.pos()) or here
        other = next((sc for sc in self.qt.screens() if sc is not here), here)
        a = other.availableGeometry()
        w, h = min(w, a.width() - 60), min(h, a.height() - 60)
        window.setGeometry(a.x() + (a.width() - w) // 2, a.y() + (a.height() - h) // 2, w, h)

    def planner_closed(self):
        web = self.planner.centralWidget()
        web.setPage(None)
        self.planner.deleteLater()
        self.planner = None
        self.watch.again = True     # show what was changed in the planner
        if not self.console_open:
            self.idle.start()

    def drop_temple(self):
        """The solver page costs memory; let it go when the console has been closed a while."""
        if self.temple and not self.planner and not self.console_open:
            self.temple.close()
            self.temple = None

    def quit(self):
        self.helper.stop()
        self.track_flush()
        self.keys.claim(False)
        self.watch.stop()
        self.tray.hide()
        self.qt.quit()


def main():
    import temple
    temple.register_scheme()
    qt = QApplication(sys.argv)
    qt.setApplicationName("Blood Exile 2")
    qt.setQuitOnLastWindowClosed(False)
    STORE.mkdir(parents=True, exist_ok=True)
    lock = QLockFile(str(STORE / "running.lock"))
    if not lock.tryLock(100):       # already running
        if not hello.knock(STORE, update.version()):
            screen.say("An older version is running already.\n\nLook for its icon by the clock (Windows may hide it behind the ^), right-click it and choose Quit. Then start this one again.")
        return 0
    if sys.stderr is None:      # started without a console window
        sys.stderr = sys.stdout = open(STORE / "log.txt", "w", encoding="utf-8", buffering=1)
    app = App(qt)
    door = hello.Door(STORE, app)
    door.knocked.connect(app.knocked)
    if (update.ROOT / "start.py").is_file() and HERE.name == "app":
        app.started()
    code = qt.exec()
    door.close()
    restart = app.restart
    del app
    if restart:
        lock.unlock()
        subprocess.Popen([sys.executable, str(update.ROOT / "start.py")], cwd=update.ROOT)
    return code


if __name__ == "__main__":
    sys.exit(main())
