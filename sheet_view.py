"""The cheat sheet over the game: one column that says what helps right here, with a search over everything.

From the top: where the player is or what is shown, the search field, six tabs, the topics of the tab as chips, the
contents, and one line for what the mouse points at. Things open where they stand and stay open; the window keeps its
size and place, the words in the field stay until they are cleared, and nothing pulls a page away.
"""
import json
import re
import zipfile
from pathlib import Path

import numpy as np
from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QImage, QKeySequence, QPainter, QPainterPath, QPen, QPixmap, QShortcut

from board import CENTER, GOOD, RIGHT, Board, Words
from look import BACK, BRIGHT, DIM, EDGE, HOT, LIVE, PRESSED, SOFT, TAGS, TEXT, TILE, TILE_EDGE, WARN, font
import look
from price_view import moved
from sheet import ITEM, TABS, Boss, Chips, Pics, Row, Topics, brief, tries

DATA = Path(__file__).parent / "data"
SAYS = {"deadly": "Danger", "careful": "Careful", "fine": "Fine", "good": "Good"}      # the marks as the player reads them
NAVY = np.array((4, 4, 26), np.float32)     # the backdrop of the small pictures


def scale(height, size=None):
    """How large the reading windows are drawn: with the game, but never too small to read. size: what the player made of it, 1 is as usual."""
    return min(max(height / 1600, .82) * (size or look.zoom()), height / 900)


def flow(text, f, color, width, marks=()):
    """Words that never break a line between ")" and "%"."""
    while True:
        words = Words(text, f, color, width, marks)
        for k in range(words.lay.lineCount()):
            line = words.lay.lineAt(k)
            end = line.textStart() + line.textLength()
            space = text.rfind(" ", line.textStart(), end)
            if text[end - 1:end + 1] == ")%" and space > 0:
                text = text[:space] + "\n" + text[space + 1:]
                break
        else:
            return words


class Pictures:
    """An item's picture, wherever there is one: those for crafting and those that were loaded, the uniques, and small
    ones for the rest until the sharp one is there."""

    def __init__(self, icons):
        self.icons, self.made, self.zip, self.files, self.small = icons, {}, None, {}, None

    def get(self, name):
        pm = self.icons.get(name)
        if pm.isNull():
            if name == "temple" and name not in self.made:
                self.made[name] = QPixmap(str(DATA / "core.png"))
            if name not in self.made:
                self.made[name] = self._unique(name) or self._rough(name) or pm
            pm = self.made[name]
        return pm

    def _unique(self, name):
        if self.zip is None:
            self.zip = zipfile.ZipFile(DATA / "uniques.zip")
            self.files = json.loads(self.zip.read("names.json"))
        if name not in self.files:
            return None
        pm = QPixmap()
        pm.loadFromData(self.zip.read(self.files[name]))
        return pm

    def _rough(self, name):
        if self.small is None:
            with np.load(DATA / "icons.npz") as z:
                self.small = dict(zip(z["names"].tolist(), z["icons"]))
        if name not in self.small:
            return None
        rgb = self.small[name].astype(np.float32)
        solid = np.clip(np.abs(rgb - NAVY).max(2) / 34, 0, 1)      # what is not backdrop
        out = np.dstack([np.clip((rgb - NAVY * (1 - solid[..., None])) / np.maximum(solid[..., None], .05), 0, 255), solid * 255]).astype(np.uint8)
        return QPixmap.fromImage(QImage(out.tobytes(), 24, 24, 96, QImage.Format.Format_RGBA8888))


class SheetWindow(Board):
    WIDE, TALL, SIDE = 520, 760, 12
    ROOM = 520 - 12 - 15            # the width of the contents; right of them is the bar
    FOOT, LINE, CELLS = 42, 27, 8   # the last line; a line of chips; pictures beside each other
    marked = Signal(str)
    copied = Signal(str)
    wanted = Signal(object)         # names of items that are seen without a sharp picture

    def __init__(self, sheet, icons=None):
        super().__init__(icons)
        self.sheet, self.pictures, self.cut, self.lettered = sheet, Pictures(self.icons), {}, None
        self.price = lambda name, raw=False, times=1: None
        self.quote = lambda name: (None, None)      # name -> (price, change in 7 days in percent)
        self.stock = lambda: {}                     # item -> how many are in the stash
        self.here = lambda fresh=False: sheet.now(None)     # what the first page shows: a Here; fresh: the player asked for it
        self.live = lambda page: None               # rows of pages that change with the moment
        self.extra = lambda: ()                     # more rows for the search, such as uniques
        self.foot, self.foot_warn = "", False
        self.tab, self.page, self.parts, self.last = "Now", None, {}, {}        # page: None on the first; page -> its part; tab -> its last page
        self.searching, self.back, self.opened, self.tops = False, [], set(), {}
        self.strip = ""                             # the place the player went to while something else is read
        self.title, self.about, self.blocks, self.partly, self.held = "Now", "", [], None, {}
        self.laid, self.tall, self.start, self.top, self.goal = [], 0.0, 200, 0.0, 0.0
        self.clip = self.hold = None
        self.done = ""                              # the chip that was just copied
        self.known, self.missing = {}, set()
        self.glide = QTimer(self, interval=12)
        self.glide.timeout.connect(self._glide)
        self.calm = QTimer(self, singleShot=True, interval=1700)
        self.calm.timeout.connect(self._calm)
        self.asks = QTimer(self, singleShot=True, interval=250)
        self.asks.timeout.connect(self._ask)
        self.field.setPlaceholderText("Search: an item, a boss, a modifier, a word …")
        self.clearing = self.field.addAction(QIcon(), self.field.ActionPosition.TrailingPosition)
        self.looking = self.field.addAction(QIcon(), self.field.ActionPosition.LeadingPosition)
        self.clearing.triggered.connect(self.field.clear)
        self.clearing.setVisible(False)
        self.looking.triggered.connect(self.field.setFocus)
        self.field.textChanged.connect(self._typed)
        self.field.returnPressed.connect(self._first)
        self.field.installEventFilter(self)
        QShortcut(QKeySequence("Esc"), self, self._escape)
        QShortcut(QKeySequence("Ctrl+F"), self, self.type)
        QShortcut(QKeySequence("Alt+Left"), self, self.go_back)

    # ---------- what is shown ----------
    def view(self):
        """The name of what is shown, to find the place in it again."""
        if self.searching:
            return "search"
        return f"{self.page.id}/{self.parts.get(self.page.id, 0)}" if self.page else "now"

    def open_now(self, find=False):
        """A fresh start: the first page, for where the player is; or with find what was searched the last time."""
        self.back, self.opened, self.tops, self.parts = [], set(), {}, {}
        self.tab, self.page, self.strip, self.searching = "Now", None, "", bool(find and self._words())
        if self.searching:
            self.back = [("Now", None, False)]
        else:
            self.field.blockSignals(True)
            self.field.clear()
            self.field.blockSignals(False)
        self.clearing.setVisible(self.searching)
        self.fill()

    def show_now(self):
        """The player asks where they are: what is open in the game counts anew."""
        self._remember()
        self.tab, self.page, self.searching, self.strip = "Now", None, False, ""
        self.fill(fresh=True)

    def show_page(self, name):
        """name: a page of the sheet, or "page/part"."""
        page = self.sheet.page(name)
        if not page:
            return
        self._remember()
        if "/" in name or page.id not in self.parts:
            self.parts[page.id] = self.sheet.part(name)
        self.page, self.searching = page, False
        if page.group in TABS:
            self.tab = page.group
            self.last[page.group] = page.id
        self.fill()

    def show_tab(self, tab):
        if tab == "Now":
            self.show_now()
        else:
            self.show_page(self.last.get(tab) or self.sheet.topics(tab)[0].id)

    def _remember(self):
        self.tops[self.view()] = self.goal
        here = (self.tab, self.page, self.searching)
        if not self.back or self.back[-1] != here:
            self.back = (self.back + [here])[-30:]

    def go_back(self):
        """To what was shown before; the search is found again as it was."""
        now = (self.tab, self.page, self.searching)
        while self.back and (self.back[-1] == now or self.back[-1][2] and not self._words()):
            self.back.pop()
        if not self.back:
            return
        self.tops[self.view()] = self.goal
        self.tab, self.page, self.searching = self.back.pop()
        if not self.page and not self.searching:
            self.strip = ""
        self.fill()

    def went(self, place="", quiet=False):
        """The player is somewhere else now. The first page follows; whatever else is read stays, and a strip offers the way.
        quiet: only something was opened in the game, no strip for that."""
        if not self.page and not self.searching:
            self.strip = ""
            self.tops.pop("now", None)
            self.opened = {k for k in self.opened if not k.startswith("now|")}
            self.fill()
        elif not quiet:
            self.strip = place
            self.fit()

    def _words(self):
        words = self.field.text().strip()
        return words if len(words) > 1 else ""

    def fill(self, keep=False, fresh=False):
        """Puts together what is shown; with keep the place in it stays."""
        self.held, now = self.stock(), None
        if self.searching:
            groups = self.sheet.groups(self._words(), self.extra())
            total = sum(len(rows) for _, rows in groups)
            self.title, self.about = "Search", f"{total:,} found" if total else ""
            self.blocks = [b for name, rows in groups for b in (Row(name, head=True, few=4, value=f"{len(rows):,}"), *rows[:200])]
            if not groups:
                self.blocks = [Row("", "Nothing found. Try fewer or shorter words.")]
        elif not self.page:
            now = self.here(fresh)
            self.title, self.about = now.title, now.about
            self.blocks = now.blocks + (self._part(now.page) if now.page else []) + now.below
        else:
            rows = self.live(self.page)
            self.title, self.about = self.page.title, ""
            self.blocks = self._part(self.page) if rows is None else [Row("", self.page.about), Pics(rows)] if rows else [Row("", "No prices yet.")]
        self.partly = now.page if now else None if self.searching else self.page
        self.blocks, self.known = self._by_price(self.blocks), {}
        self.top = self.goal = self.goal if keep else self.tops.get(self.view(), 0.0)
        self.fit()

    def _part(self, page):
        part = page.parts[min(self.parts.get(page.id, 0), len(page.parts) - 1)]
        about = part.about or page.about
        same = any(b.rows and b.rows[0] in self.sheet.texts for b in part.blocks if isinstance(b, Chips))
        return [Row("", about)] * bool(about and not same) + part.blocks

    def _by_price(self, blocks):
        """The items under each heading in the order of their prices; what has none stands last, as it was."""
        worth = lambda r: -(self.price(r.item, True, r.times) or 0)
        out, run = [], []
        for b in blocks:
            if isinstance(b, Row) and b.priced and not self.searching:
                run.append(b)
                continue
            out += sorted(run, key=worth)
            run = []
            out.append(Pics(sorted(b.rows, key=worth), b.few) if isinstance(b, Pics) else b)
        return out + sorted(run, key=worth)

    def _typed(self, text):
        self.clearing.setVisible(bool(text))
        if self._words():
            if not self.searching:
                self._remember()
            self.searching = True
            self.opened = {k for k in self.opened if not k.startswith("search|")}
            self.tops.pop("search", None)
            self.fill()
        elif self.searching:
            self.go_back()
            if self.searching:                      # there was nothing before
                self.show_now()

    def _first(self):
        """Enter opens the best of what was found."""
        if self.searching:
            r = next((b for b in self.blocks if isinstance(b, Row) and not b.head and b.title), None)
            if r:
                self._do(("go:" + r.go) if r.go and not r.text else "open:" + self._key(r))
        elif self._words():
            self._typed(self.field.text())

    def eventFilter(self, field, e):
        """A click into the field brings back what its words found."""
        if e.type() == QEvent.Type.MouseButtonRelease and self._words() and not self.searching:
            self._typed(field.text())
        return False

    def _escape(self):
        if self.field.text():
            self.field.clear()
        else:
            self.close()

    def type(self):
        """Ready to write; what was written before is still there, and what it found."""
        super().type()
        if self._words() and not self.searching:
            self._typed(self.field.text())

    # ---------- the room everything takes ----------
    def style(self, s, area=None):
        """How large it is drawn, and where it has to stay. What it shows comes after."""
        self.s, self.area = s, area
        if s != self.lettered:
            self.lettered = s
            self.cut.clear()
            self._letters()

    def _letters(self):
        super()._letters()
        s = self.s
        self.field.setFont(font(15 * s))
        for action, kind in ((self.looking, "find"), (self.clearing, "close")):
            pm = QPixmap(64, 64)
            pm.fill(Qt.GlobalColor.transparent)
            p = QPainter(pm)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            self._sign(p, QRectF(0, 0, 64, 64), kind, SOFT)
            p.end()
            action.setIcon(QIcon(pm))

    def _place_field(self):
        s = self.s
        self.field.show()
        self.field.setGeometry(round(12 * s), round(46 * s), round((self.WIDE - 24) * s), round(33 * s))

    def fit(self, again=False):
        """Always the same size; only what is inside changes."""
        s = self.s
        high = self.TALL * s
        if self.area:
            high = min(high, self.area[3] - 8)
        if (self.width(), self.height()) != (round(self.WIDE * s), round(high)):
            self.resize(round(self.WIDE * s), round(high))
        self._place_field()
        pm = QPixmap(1, 1)
        p = QPainter(pm)
        self.zones = []
        self.start = self._above(p)
        self._lay()
        self.top, self.goal = min(self.top, self._lowest()), min(self.goal, self._lowest())
        seen = self.isVisible() and self.windowHandle() and self.windowHandle().isExposed()
        if not seen:
            self._draw(p)
        p.end()
        if self.area:
            x, y, w, h = self.area
            at = round(min(max(self.x(), x), max(x, x + w - self.width()))), round(min(max(self.y(), y + 4), max(y + 4, y + h - self.height() - 4)))
            if at != (self.x(), self.y()):
                self.move(*at)
        if seen:
            self.repaint()                          # which also finds out what can be clicked now
        else:
            self.update()
        self._follow()

    def _seen(self):
        """The part of the window the contents are seen in."""
        return QRectF(0, self.start, self.width(), self.height() - self.FOOT * self.s - self.start)

    def _lowest(self):
        return max(0.0, self.tall - self._seen().height())

    def _lay(self):
        """Where each block stands, from the top of the contents: [(y, height, how to draw it, with what)]."""
        self.laid, y, s = [], 6 * self.s, self.s
        head, count = None, 0

        def add(tall, draw, *what):
            nonlocal y
            self.laid.append((y, tall, draw, what))
            y += tall
        blocks = self.blocks
        for k, b in enumerate(blocks):
            if isinstance(b, Row) and b.head:
                self._rest(add, head, count)
                head, count = b, 0
                add((34 if self.laid else 28) * s, self._heading, b, not self.laid)
                continue
            count += 1
            if head and head.few and count > head.few and not self._open(head) and not (count == head.few + 1 and self._ends(k + 1)):
                continue
            if isinstance(b, Row):
                add(self._size(self._row, b) if self._open(b) or not b.title else (49 if b.text or self._where(b) else 41) * s, self._row, b)
            elif isinstance(b, Pics):
                self._lay_pics(add, b.rows, self.SIDE * s, self.ROOM * s)
            elif isinstance(b, Chips):
                add(3 * s, self._nothing)
                for line in self._lines(b.rows):
                    add((self.LINE + 5) * s, self._chips, line)
                    for r in line:
                        if self._open(r):
                            add(self._size(self._detail, r), self._detail, r)
                add(5 * s, self._nothing)
            elif isinstance(b, Topics):
                for n in range(0, len(b.rows), 2):
                    add(51 * s, self._topics, b.rows[n:n + 2])
            else:
                add(self._size(self._card, b.boss), self._card, b.boss)
        self._rest(add, head, count)
        self.tall = y + 8 * s

    def _ends(self, k):
        """Whether what stands under a heading ends before block k."""
        return k == len(self.blocks) or isinstance(self.blocks[k], Row) and self.blocks[k].head

    def _size(self, draw, *what):
        """How much room something takes: it is drawn where nobody sees it."""
        clip, self.clip = self.clip, QRectF()
        pm = QPixmap(1, 1)
        p = QPainter(pm)
        tall = draw(p, 0, 0, *what)
        p.end()
        self.clip = clip
        return tall

    def _rest(self, add, head, count):
        """What a heading keeps back until the player asks for it."""
        if head and head.few and count > head.few + 1 and not self._open(head):
            add(34 * self.s, self._more, head, count - head.few)

    def _lay_pics(self, add, rows, left, wide, few=0, key=""):
        cut = few and len(rows) > few and key not in self.opened
        shown = rows[:few - 1] if cut else rows
        n = self.CELLS
        for k in range(0, len(shown) + bool(cut), n):
            line = shown[k:k + n]
            add(73 * self.s, self._pics, line, left, wide, (len(rows) - len(shown), key) if cut and k + n > len(shown) else None)
            for r in line:
                if self._open(r):
                    add(self._size(self._detail, r, left, wide), self._detail, r, left, wide)

    def _lines(self, rows):
        """Chips in lines that fit."""
        s, x, out = self.s, 0, [[]]
        for r in rows:
            wide = self._long(r.short or r.title, 13) + 26 * s
            if x + wide > self.ROOM * s and out[-1]:
                out.append([])
                x = 0
            out[-1].append(r)
            x += wide
        return out

    def _key(self, r):
        key = f"{self.view()}|{r.title}|{r.text[:60]}"
        self.known[key] = r
        return key

    def _open(self, r):
        return bool(self.opened) and self._key(r) in self.opened

    def _where(self, r):
        """For what the search finds: the page it is from."""
        return self.sheet.pages[r.page.partition("/")[0]].title if self.searching and r.page and r.kind in ("Mechanics", "Modifiers") else ""

    def _second(self, r):
        """The line under the name: what it does in few words, or what this is about."""
        if r.head or isinstance(r, Boss):
            return r.text
        text = brief(r.title if r.mark else r.text.partition("\n")[0] if r.pics else r.text)
        return " · ".join(x for x in (self._where(r), text) if x)

    # ---------- drawing ----------
    def _zone(self, box, action="", tip=""):
        if self.clip is not None:
            box = QRectF(box).intersected(self.clip)
            if box.height() < 3:
                return False
        return super()._zone(box, action, tip)

    def _draw(self, p):
        s = self.s
        self.zones = []
        self.clip = None
        self._above(p)
        seen = self._seen()
        p.save()
        p.setClipRect(seen)
        self.clip = seen
        for y, tall, draw, what in self.laid:
            y += seen.y() - self.top
            if y + tall > seen.y() and y < seen.bottom():
                draw(p, y, tall, *what)
        self.clip = None
        p.restore()
        if self.top > 1:                            # there is more above
            self._rule(p, self.SIDE * s, seen.y(), self.ROOM * s)
        if self._lowest():
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(LIVE if self.hold is not None else TILE_EDGE)
            p.drawRoundedRect(self._grip(), 2 * s, 2 * s)
        return self.height()

    def _grip(self):
        """The bar beside the contents."""
        s, seen = self.s, self._seen()
        long = max(34 * s, seen.height() * seen.height() / self.tall)
        return QRectF(self.width() - 9 * s, seen.y() + 4 * s + (seen.height() - 8 * s - long) * self.top / (self._lowest() or 1), 4 * s, long)

    def _above(self, p):
        """Title, tabs and chips. Returns where the contents begin."""
        s, w = self.s, self.width()
        x, end = 14 * s, w - 46 * s
        if self.back:
            box = QRectF(6 * s, 6 * s, 28 * s, 34 * s)
            tab, page, search = self.back[-1]
            hot = self._zone(box, "back", "Back to " + ("the search" if search else page.title if page else "Now"))
            self._text(p, box, "‹", 22, BRIGHT if hot else SOFT, CENTER, True)
            x = 34 * s
        if self.strip:
            text = f"You are in {self.strip} now: show"
            wide = min(self._long(text, 12.5) + 20 * s, end - x - 110 * s)
            self._chip(p, end - wide, 10 * s, text, "now", f"You are in {self.strip} now. Click to see what helps there.", BRIGHT, LIVE, wide, 12.5)
            end -= wide + 8 * s
        long = min(self._long(self.title, 18, True), end - x)
        self._text(p, QRectF(x, 6 * s, long + 2, 34 * s), self.title, 18, BRIGHT, bold=True)
        if self.about and end - x - long > 60 * s:
            self._text(p, QRectF(x + long + 11 * s, 8 * s, end - x - long - 11 * s, 34 * s), self.about, 12.5, DIM)
        box = QRectF(w - 43 * s, 5 * s, 37 * s, 37 * s)
        hot = self._zone(box, "close", "Close")
        if hot:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(HOT)
            p.drawRoundedRect(box.adjusted(3 * s, 3 * s, -3 * s, -3 * s), 6 * s, 6 * s)
        self._text(p, box, "✕", 16, TEXT if hot else SOFT, CENTER)
        # the tabs: a sign and a word
        y, wide = 84 * s, (w - 16 * s) / len(TABS)
        for k, tab in enumerate(TABS):
            box = QRectF(8 * s + k * wide, y, wide, 45 * s)
            on = tab == self.tab and not self.searching and (not self.page or self.page.group == tab)
            hot = self._zone(box, "tab:" + tab)
            color = BRIGHT if on else TEXT if hot else DIM
            self._sign(p, QRectF(box.center().x() - 16 * s, y, 32 * s, 28 * s), tab, LIVE if on else color)
            self._text(p, QRectF(box.x(), y + 24 * s, wide, 18 * s), tab, 12.5, color, CENTER, True)
            if on:
                p.setPen(QPen(LIVE, 2 * s))
                p.drawLine(QPointF(box.x() + 8 * s, y + 45 * s), QPointF(box.right() - 8 * s, y + 45 * s))
        y += 46 * s
        self._rule(p, self.SIDE * s, y, w - 2 * self.SIDE * s)
        y += 7 * s
        # the topics of the tab
        topics = self.sheet.topics(self.tab) if not self.searching and self.page and self.page.group == self.tab else []
        x = self.SIDE * s
        for t in topics:
            wide = self._long(t.title, 13) + 40 * s
            if x + wide > w - self.SIDE * s:
                x, y = self.SIDE * s, y + 32 * s
            self._topic(p, QRectF(x, y, wide, 28 * s), t.title, t.pic, "go:" + t.id, "", t is self.page, 20)
            x += wide + 5 * s
        y += 34 * s if topics else 0
        # and its parts
        parts = self.partly.parts if self.partly else []
        if len(parts) > 1:
            x, now = self.SIDE * s, self.parts.get(self.partly.id, 0)
            for k, part in enumerate(parts):
                wide = self._long(part.title, 13, True) + 18 * s
                box = QRectF(x, y, wide, 25 * s)
                hot = self._zone(box, f"part:{k}")
                self._text(p, box, part.title, 13, BRIGHT if k == now else TEXT if hot else DIM, CENTER, True)
                if k == now:
                    p.setPen(QPen(LIVE, 1.6 * s))
                    p.drawLine(QPointF(x + 9 * s, y + 25 * s), QPointF(x + wide - 9 * s, y + 25 * s))
                x += wide
            y += 29 * s
        return y

    def _topic(self, p, box, text, pic, action, tip, on, side):
        s = self.s
        hot = self._zone(box, action, tip)
        p.setPen(QPen(LIVE if on or hot else TILE_EDGE, 1.4 if on else 1))
        p.setBrush(PRESSED if on or hot and self.down == action else HOT if hot else TILE)
        p.drawRoundedRect(box, 6 * s, 6 * s)
        self._face(p, QRectF(box.x() + 7 * s, box.center().y() - side / 2 * s, side * s, side * s), pic, BRIGHT if on else SOFT)
        self._text(p, box.adjusted((side + 13) * s, 0, -5 * s, 0), text, 13, BRIGHT if on else TEXT)

    def _face(self, p, box, what, color=SOFT):
        """The picture of an item, or one of the drawn signs."""
        if what in SIGNS:
            grow = box.height() * .22
            self._sign(p, box.adjusted(-grow, -grow, grow, grow), what, color)
        elif what:
            self._picture(p, box, what)

    def _picture(self, p, box, name):
        pm = self.pictures.get(name)
        if pm.isNull():
            return super()._picture(p, box, name)
        if pm.width() < 30 and self.clip is not None and name not in self.missing:
            self.missing.add(name)
            self.asks.start()
        wide, tall = max(1, round(box.width())), max(1, round(box.height()))
        key = name, wide, tall, pm.cacheKey()
        if key not in self.cut:                     # cut to size once: sharper, and quicker to draw
            self.cut[key] = pm.scaled(wide, tall, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        pm = self.cut[key]
        p.drawPixmap(QPointF(round(box.x() + (box.width() - pm.width()) / 2), round(box.y() + (box.height() - pm.height()) / 2)), pm)

    def _sign(self, p, box, kind, color):
        make = SIGNS.get(kind)
        if not make:
            return super()._sign(p, box, kind, color)
        p.save()
        p.translate(box.center())
        r = box.height() * .3
        p.scale(r, r)
        p.setPen(QPen(color, .2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.setBrush(Qt.BrushStyle.NoBrush)
        make(p, color)
        p.restore()

    def _nothing(self, p, y, tall):
        return tall

    def _heading(self, p, y, tall, r, first=False):
        s, left = self.s, self.SIDE * self.s
        if not first:
            self._rule(p, left, y + 4 * s, self.ROOM * s)
        box = QRectF(left + 2 * s, y + tall - 26 * s, self.ROOM * s - 4 * s, 22 * s)
        name, _, more = r.title.partition(": ") if not r.few else (r.title, "", "")
        self._text(p, box, name, 13.5, BRIGHT, bold=True)
        self._text(p, box.adjusted(self._long(name, 13.5, True) + 9 * s, 0, 0, 0), more, 12.5, DIM)
        self._text(p, box, r.value, 12.5, DIM, RIGHT)
        return tall

    def _more(self, p, y, tall, head, many):
        s = self.s
        box = QRectF(self.SIDE * s, y, self.ROOM * s, 28 * s)
        hot = self._zone(box, "open:" + self._key(head), "")
        self._text(p, box, f"{many:,} more", 13, BRIGHT if hot else SOFT, CENTER)
        return tall

    def _topics(self, p, y, tall, rows):
        s, wide = self.s, (self.ROOM * self.s + 5 * self.s) / 2
        for k, r in enumerate(rows):
            box, action = QRectF(self.SIDE * s + k * wide, y, wide - 5 * s, 46 * s), "go:" + r.go
            hot = self._zone(box, action, f"{r.title}\n{r.text}")
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(PRESSED if hot and self.down == action else HOT if hot else TILE)
            p.drawRoundedRect(box, 6 * s, 6 * s)
            self._face(p, QRectF(box.x() + 7 * s, y + 7 * s, 32 * s, 32 * s), r.pic)
            self._text(p, QRectF(box.x() + 48 * s, y + 4 * s, box.width() - 54 * s, 21 * s), r.title, 14.5, TEXT)
            self._text(p, QRectF(box.x() + 48 * s, y + 24 * s, box.width() - 54 * s, 17 * s), r.text, 12.5, DIM)
        return tall

    def _chips(self, p, y, tall, rows):
        s, x = self.s, self.SIDE * self.s
        for r in rows:
            key, text = self._key(r), r.short or r.title
            wide = self._long(text, 13) + 20 * s
            color = {"deadly": TAGS["deadly"], "careful": TAGS["careful"], "good": GOOD}.get(r.tag, TEXT)
            action = f"copy:{key}" if r.copy else "go:" + r.go if r.go else "open:" + key
            tip = f"{r.title}\n{brief(r.text)}"
            if self.done == key:
                text, color = "✓ Copied", GOOD
            edge = LIVE if key in self.opened or r.tag == "deadly" else None
            self._chip(p, x, y, text, action if r.copy or not r.sign == "find" else "", tip, color if r.copy or r.sign != "find" else DIM, edge, wide, 13)
            x += wide + 6 * s
        return tall

    def _picture_of(self, r):
        """What stands in front of a row: its own item, one it speaks of, or a sign."""
        step = re.match(r"(\d+)\. ", r.title)
        if step:
            return "#" + step[1]
        if r.pic:
            return r.pic
        if r.item:
            return r.item
        if r.sign:
            return r.sign if r.sign != "topic" else "compass"
        said = ITEM.search(r.title + " " + r.text)
        if said:
            return said[1]
        if r.text in self.sheet.facts["items"]:
            return r.text
        return "warn" if r.tag == "careful" else "dot"

    def _row(self, p, y, tall, r):
        """One thing in one or two lines; opened, all there is to say about it. Returns its height."""
        s, left, wide = self.s, self.SIDE * self.s, self.ROOM * self.s
        if not r.title:                             # only words
            box = flow(self._plain(r.text), font(13 * s), DIM, wide - 8 * s)
            box.draw(p, left + 2 * s, y + 2 * s)
            return box.height + 9 * s
        key = self._key(r)
        on, second = key in self.opened, self._second(r)
        high = (46 if second else 38) * s
        leads = bool(r.go) and (not r.text or r.sign == "topic" or not r.page)
        if on and not leads:
            p.setPen(QPen(LIVE, 1))
            p.setBrush(TILE)
            p.drawRoundedRect(QRectF(left, y, wide, max(tall - 3 * s, high)), 6 * s, 6 * s)
        action = "go:" + r.go if leads else "copy:" + key if r.copy else "open:" + key
        text = left + (11 if r.sign == "none" and not r.item else 48) * s
        what = self._picture_of(r)
        title = r.short if r.mark else re.sub(r"^\d+\. ", "", ITEM.sub(r"\1", r.title))
        # what stands on the right, from the outside in
        x = left + wide - 8 * s
        middle = y + high / 2
        face = QRectF(left + 7 * s, middle - 16 * s, 32 * s, 32 * s)
        price = self.price(r.item, times=r.times) if r.item else None
        room = left + wide - 8 * s - text
        more = bool(r.item or isinstance(r, Boss) or r.go or r.mark or "\n" in r.text) or self._long(title, 14.5) + (self._long(r.value, 12.5) + 40 * s if r.value else 24 * s) > room or self._long(second, 12.5) + 24 * s > room
        if not more and not r.copy:                 # it says all there is already
            action = ""
        arrow = "›" if leads else "" if r.copy or not more else "▴" if on else "▾"
        # the ground first, so that the rest lies on it
        ground = QRectF(left, y, wide, high)
        over = self._zone(ground, action, "")
        if not on or leads:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(PRESSED if over and self.down == action else HOT if over and action else TILE)
            p.drawRoundedRect(ground, 6 * s, 6 * s)
        if arrow:
            self._text(p, QRectF(x - 14 * s, y, 14 * s, high), arrow, 15 if leads else 11, BRIGHT if over else DIM, CENTER)
        x -= 20 * s if not r.copy else 0
        if r.copy:
            done = self.done == key
            wide_chip = self._long("✓ Copied", 13) + 20 * s
            self._chip(p, x - wide_chip, middle - 13.5 * s, "✓ Copied" if done else "Copy", action, r.copy, GOOD if done else BRIGHT, None, wide_chip, 13)
            x -= wide_chip + 8 * s
        if r.mark or r.tag in SAYS and r.sign != "warn":
            says = SAYS.get(r.tag, r.tag)
            chip = max(self._long(says, 12.5) + 18 * s, 66 * s if r.mark else 0)
            color = TAGS.get(r.tag, TEXT) if r.tag != "fine" else SOFT
            self._chip(p, x - chip, middle - 13.5 * s, says, "mark:" + r.mark if r.mark else action, "How this modifier feels to your character. Click to change it: Danger, Good, Fine, Careful." if r.mark else "", color,
                       LIVE if r.tag == "deadly" else None, chip, 12.5)
            x -= chip + 8 * s
        elif r.tag and r.tag not in SAYS:
            self._text(p, QRectF(left, y, x - left, high), r.tag, 12.5, TAGS.get(r.tag, DIM), RIGHT, True)
            x -= self._long(r.tag, 12.5, True) + 8 * s
        if isinstance(r, Boss):
            x = self._keys_on_row(p, r, x, y, high)
        for says, px, color, bold in ((price, 14, BRIGHT, True), (r.value, 12.5, DIM, False)):
            if says:
                size = min(self._long(says, px, bold) + 2, wide * .42)
                self._text(p, QRectF(x - size, y, size, high), says, px, color, RIGHT, bold)
                x -= size + 9 * s
        for name in reversed(r.pics):
            self._picture(p, QRectF(x - 25 * s, middle - 12.5 * s, 25 * s, 25 * s), name)
            x -= 28 * s
        if text < face.right():
            pass
        elif what.startswith("#"):
            self._number(p, face, what[1:])
        else:
            self._face(p, face if what not in SIGNS else face.adjusted(5 * s, 5 * s, -5 * s, -5 * s), what,
                       TAGS.get(r.tag, SOFT) if what == "warn" else GOOD if what == "plus" and r.tag != "take it" else SOFT if what != "dot" else LIVE)
            if self._rank(what):
                self._badge(p, face.x() - 2 * s, face.y() - 2 * s, self._rank(what), BRIGHT, 48 * s)
        room = x - text
        unfold = on and not leads and not isinstance(r, Boss)
        y0, at = y, y + (24 if second else 27) * s
        if unfold and self._long(title, 14.5) > room:
            box = flow(title, font(14.5 * s), TEXT, room)
            box.draw(p, text, y + 5 * s)
            at = y + box.height + 8 * s
        else:
            self._text(p, QRectF(text, y + (4 if second else 0) * s, room, (21 if second else 38) * s), title, 14.5, TEXT)
        if second and not unfold:
            self._text(p, QRectF(text, y + 24 * s, room, 17 * s), second, 12.5, DIM)
        if not on or leads:
            return high + 3 * s
        if unfold:                                  # the line under the name goes on where it stands
            return max(self._about(p, text, at, room, r) + 6 * s - y0, high + 3 * s)
        return self._about_boss(p, left + 7 * s, y + high + 2 * s, wide - 14 * s, r) + 8 * s - y0

    def _number(self, p, box, text):
        s, c = self.s, box.center()
        p.setPen(QPen(LIVE, 1.4 * s))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(c, 11.5 * s, 11.5 * s)
        self._text(p, box, text, 13, BRIGHT, CENTER, True)

    def _keys_on_row(self, p, boss, x, y, high):
        """How many keys for a boss are in the stash."""
        n, have, parts = tries(boss.need, self.held)
        if have:
            says = (f"{n} tries" if n > 1 else "Key in the stash") if n else f"{have} of {parts} keys"
            self._text(p, QRectF(self.SIDE * self.s, y, x - self.SIDE * self.s, high), says, 12.5, GOOD if n else DIM, RIGHT, bool(n))
            x -= self._long(says, 12.5, bool(n)) + 8 * self.s
        return x

    def _rich(self, text):
        """The text with its {items} in white and their prices behind them, and where those are."""
        out, marks, last = "", [], 0
        for m in ITEM.finditer(text):
            out += text[last:m.start()]
            marks.append((len(out), len(m[1]), BRIGHT))
            out += m[1]
            cost = self.price(m[1])
            if cost:
                marks.append((len(out) + 1, len(cost), TEXT))
                out += "\u00a0" + cost.replace(" ", "\u00a0")
            last = m.end()
        return out + text[last:], marks

    @staticmethod
    def _plain(text):
        return ITEM.sub(r"\1", text)

    def _about(self, p, x, y, wide, r):
        """All the words of a row, how its price moved, how many are in the stash, and what can be done."""
        s = self.s
        text, marks = self._rich(f"{r.title}\n{r.text}" if r.mark else r.text)
        if text:
            box = flow(text, font(13.5 * s), SOFT, wide, marks)
            box.draw(p, x, y)
            y += box.height + 6 * s
        parts = []
        if r.item:
            says, color = moved(self.quote(r.item)[1])
            if says:
                parts.append((f"{says} in 7 days", color))
            if self.held.get(r.item):
                parts.append((f"in the stash: {self.held[r.item]:,}", TEXT))
        at = x
        for says, color in parts:
            self._text(p, QRectF(at, y, wide, 18 * s), says, 13, color, bold=True)
            at += self._long(says, 13, True) + 18 * s
        y += 23 * s if parts else 0
        at, any_chip = x, False
        if r.item:
            key = "name:" + r.item
            text = "✓ Copied" if self.done == key else "Copy the name"
            at += self._chip(p, at, y, text, "copy:" + key, "Copies the name, for the search in the stash or on the trade site", GOOD if self.done == key else BRIGHT, None, self._long("Copy the name", 13) + 20 * s, 13) + 7 * s
            any_chip = True
        home = r.go or (r.page if self.searching or not self.page else "")
        page = self.sheet.page(home) if home else None
        if page and (page is not self.page or r.go) and page is not self.partly:
            part = page.parts[self.sheet.part(home)].title
            name = f"{page.title}: {part}" if part and "/" in home else page.title
            self._chip(p, at, y, f"Open {name} ›", "go:" + home, "", TEXT, px=13)
            any_chip = True
        return y + (30 * s if any_chip else 0)

    def _pics(self, p, y, tall, rows, left, wide, more=None):
        """A line of pictures with their prices."""
        s, n = self.s, self.CELLS
        step = (wide + 5 * s) / n
        for k, r in enumerate(rows):
            box = QRectF(left + k * step, y, step - 5 * s, 50 * s)
            key = self._key(r)
            on = key in self.opened
            hot = self._zone(QRectF(box.x(), y, box.width(), 68 * s), "open:" + key, f"{r.title}\n{brief(r.text)}")
            p.setPen(QPen(LIVE if on or hot else TILE_EDGE, 1.5 if on else 1))
            p.setBrush(PRESSED if hot and self.down == "open:" + key else HOT if hot or on else TILE)
            p.drawRoundedRect(box, 6 * s, 6 * s)
            self._picture(p, box.adjusted(6 * s, 4 * s, -6 * s, -4 * s), r.item)
            level = re.search(r"\(Level (\d+)\)", r.title)
            rank = level[1] if level else self._rank(r.title)
            if rank:
                self._badge(p, box.x() + 2 * s, y + 2 * s, rank, BRIGHT, 60 * s)
            if self.held.get(r.item):
                says = f"{self.held[r.item]:,}"
                self._badge(p, box.right() - 10 * s - self._long(says, 12, True), box.bottom() - 18 * s, says, GOOD, 60 * s)
            cost = self.price(r.item)
            self._text(p, QRectF(box.x() - 2 * s, y + 51 * s, box.width() + 4 * s, 17 * s), cost or "–", 12, BRIGHT if cost else DIM, CENTER)
        if more:
            box = QRectF(left + len(rows) * step, y, step - 5 * s, 50 * s)
            hot = self._zone(box, "open:" + more[1], "Show all")
            p.setPen(QPen(LIVE if hot else TILE_EDGE, 1))
            p.setBrush(HOT if hot else TILE)
            p.drawRoundedRect(box, 6 * s, 6 * s)
            self._text(p, box, f"+{more[0]}", 15, BRIGHT, CENTER, True)
        return tall

    def _detail(self, p, y, tall, r, left=None, wide=None):
        """What a picture or a chip opens under its line."""
        s = self.s
        left, wide = self.SIDE * s if left is None else left, self.ROOM * s if wide is None else wide
        p.setPen(QPen(LIVE, 1))
        p.setBrush(QColor(18, 18, 21))
        p.drawRoundedRect(QRectF(left, y - 1 * s, wide, max(0, tall - 6 * s)), 6 * s, 6 * s)
        x, y0 = left + 12 * s, y
        cost = self.price(r.item) if r.item else ""
        price = self._long(cost or "", 15, True) + (10 * s if cost else 0)
        self._text(p, QRectF(x, y + 5 * s, wide - 48 * s - price, 24 * s), r.short if r.mark else r.title, 15, TAGS.get(r.tag, TEXT) if r.tag and r.tag != "fine" else TEXT, bold=True)
        self._text(p, QRectF(x, y + 5 * s, wide - 44 * s, 24 * s), cost or "", 15, BRIGHT, RIGHT, True)
        box = QRectF(left + wide - 28 * s, y + 4 * s, 24 * s, 25 * s)
        self._text(p, box, "▴", 11, BRIGHT if self._zone(box, "open:" + self._key(r), "Close it") else DIM, CENTER)
        y = self._about(p, x, y + 31 * s, wide - 24 * s, r)
        return y + 13 * s - y0

    def _card(self, p, y, tall, boss):
        """A boss with the whole place for itself."""
        s, left, wide = self.s, self.SIDE * self.s, self.ROOM * self.s
        self._face(p, QRectF(left + 6 * s, y + 6 * s, 24 * s, 24 * s), "skull", LIVE)
        self._text(p, QRectF(left + 42 * s, y + 1 * s, wide - 42 * s, 34 * s), boss.title, 19, BRIGHT, bold=True)
        n, have, parts = tries(boss.need, self.held)
        return self._about_boss(p, left, y + 40 * s, wide, boss) + 4 * s - y

    def _about_boss(self, p, left, y, wide, boss):
        """What to look out for, how to fight, the key, and the drops as pictures. Returns where it ends."""
        s, x = self.s, left + 1 * self.s
        for says in boss.warn:
            x += self._chip(p, x, y, says, "", "", TAGS["deadly"], LIVE, px=13) + 6 * s
        y += 34 * s if boss.warn else 0
        fight = boss.part("Fight")
        if fight:
            box = flow(fight.text, font(14 * s), TEXT, wide - 4 * s)
            box.draw(p, left + 2 * s, y)
            y += box.height + 9 * s
        for key in (boss.part("Key"), boss.part("Harder version")):
            if key:
                y = self._key_line(p, left, y, wide, key)
        drops = boss.part("Drops")
        rows = sorted((self._drop(n) for n in boss.drops), key=lambda r: -(self.price(r.item, True) or 0))
        self._rule(p, left, y + 1 * s, wide)
        self._text(p, QRectF(left + 2 * s, y + 4 * s, wide, 22 * s), "Drops", 13.5, BRIGHT, bold=True)
        rest = re.sub(r"^[\s,.]*(and)?\s*", "", ITEM.sub("", drops.text)).strip(" ,.")
        self._text(p, QRectF(left, y + 4 * s, wide - 2 * s, 22 * s), rest and "and " + rest, 12.5, DIM, RIGHT)
        y += 29 * s

        def add(tall, draw, *what):
            nonlocal y
            draw(p, y, tall, *what)
            y += tall
        self._lay_pics(add, rows, left, wide, self.CELLS, f"{self.view()}|drops of {boss.title}")
        if self.searching:
            self._chip(p, left, y, "Open Bosses ›", "go:bosses", "", TEXT, px=13)
            y += 30 * s
        return y

    def _drop(self, name):
        """The row of an item that drops: what the game says about it, or what it is as a unique."""
        items = self.sheet.facts["items"]
        if name in items:
            return Row(name, items[name][1], item=name)
        return next((Row(name, r.text, item=name) for r in self.extra() if r.title == name), None) or Row(name, "", item=name)

    def _key_line(self, p, left, y, wide, key):
        """The key of a boss: its pictures with price and how many are in the stash, and where it comes from."""
        s, x = self.s, left
        seen = dict.fromkeys(i for way in key.need for _, i in way)
        tall = 0
        for name in seen:
            many = next(n for way in key.need for n, i in way if i == name)
            box = QRectF(x, y, 48 * s, 46 * s)
            r = self._drop(name)
            act = "open:" + self._key(r)
            on = act[5:] in self.opened
            hot = self._zone(QRectF(x, y, 48 * s, 62 * s), act, f"{name}\n{brief(r.text)}")
            have = self.held.get(name, 0)
            p.setPen(QPen(LIVE if hot or on else GOOD if have >= many else TILE_EDGE, 1.4 if have >= many else 1))
            p.setBrush(HOT if hot else TILE)
            p.drawRoundedRect(box, 6 * s, 6 * s)
            self._picture(p, box.adjusted(5 * s, 4 * s, -5 * s, -4 * s), name)
            if many > 1:
                self._badge(p, x + 2 * s, y + 2 * s, f"×{many}", BRIGHT, 60 * s)
            if have:
                self._badge(p, box.right() - 10 * s - self._long(f"{have}", 12, True), box.bottom() - 18 * s, f"{have}", GOOD, 60 * s)
            self._text(p, QRectF(x - 3 * s, y + 46 * s, 54 * s, 16 * s), self.price(name) or "–", 12, BRIGHT, CENTER)
            x += 54 * s
            tall = 66 * s
        x += 8 * s if seen else 2 * s
        n, have, parts = tries(key.need, self.held)
        says = f"{key.title}: {n} in your stash" if n and parts == 1 else f"{key.title}: enough for {n} {'try' if n == 1 else 'tries'}" if n else f"{key.title}: {have} of {parts} in your stash" if have else key.title
        self._text(p, QRectF(x, y - 1 * s, left + wide - x, 19 * s), says, 13, GOOD if n else BRIGHT, bold=True)
        box = flow(self._plain(key.text), font(12.5 * s), SOFT, left + wide - x)
        box.draw(p, x, y + 18 * s)
        y += max(tall, box.height + 22 * s) + 4 * s
        for name in seen:
            r = self._drop(name)
            if self._key(r) in self.opened:
                high = self._size(self._detail, r, left, wide)
                self._detail(p, y, high, r, left, wide)
                y += high
        return y

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        s, w, h = self.s, self.width(), self.height()
        p.setPen(QPen(EDGE, 1))
        p.setBrush(BACK)
        p.drawRoundedRect(QRectF(.5, .5, w - 1, h - 1), 9 * s, 9 * s)
        self._draw(p)
        # the last line: what the mouse points at, or how fresh all this is
        y = h - self.FOOT * s
        self._rule(p, self.SIDE * s, y, w - 2 * self.SIDE * s)
        box = QRectF(w - 52 * s, y + 7 * s, 28 * s, 28 * s)
        hot = self._zone(box, "help", "Keys and tips\nWhat the overlay can do, and the keys for it")
        p.setPen(QPen(LIVE if hot else TILE_EDGE, 1))
        p.setBrush(HOT if hot else TILE)
        p.drawEllipse(box.adjusted(3 * s, 3 * s, -3 * s, -3 * s))
        self._text(p, box, "?", 13, BRIGHT if hot else SOFT, CENTER, True)
        self._draw_corner(p)
        tip = next((z[2] for z in self.zones if z is self.over), "") if self.over else ""
        x, room = 16 * s, w - 74 * s
        if self.say and not tip:
            self._text(p, QRectF(x, y, room, self.FOOT * s), self.say, 13, WARN if self.say_bad else BRIGHT)
        elif tip:
            name, _, more = tip.partition("\n")
            more = more.replace("\n", " · ")
            if more:
                self._text(p, QRectF(x, y + 3 * s, room, 19 * s), name, 13, TEXT, bold=True)
                self._text(p, QRectF(x, y + 20 * s, room, 18 * s), more, 12.5, SOFT)
            else:
                self._text(p, QRectF(x, y, room, self.FOOT * s), name, 13, SOFT)
        else:
            lines = self.foot.split("\n")
            for k, text in enumerate(lines):
                self._text(p, QRectF(x, y + (3 + 17 * k if len(lines) > 1 else 0) * s, room, (18 if len(lines) > 1 else self.FOOT) * s), text, 12, WARN if self.foot_warn else DIM)

    # ---------- what the player does ----------
    def _do(self, action, back=False):
        what, _, rest = action.partition(":")
        if what == "close":
            self.close()
        elif what == "back":
            self.go_back()
        elif what == "now":
            self.show_now()
        elif what == "help":
            self.show_page("keys")
        elif what == "tab":
            self.show_tab(rest)
        elif what == "go":
            self.show_page(rest)
        elif what == "part":
            self.tops[self.view()] = self.goal
            self.parts[self.partly.id] = int(rest)
            if not self.page:
                self.tops.pop("now", None)
            self.fill()
        elif what == "open":
            self.opened ^= {rest}
            self.fit()
            if rest in self.opened:
                self._into_view(rest)
        elif what == "mark":
            self.marked.emit(rest)
        elif what == "copy":
            r = self.known.get(rest)
            text = rest[5:] if rest.startswith("name:") else r.copy if r else ""
            if text:
                self.copied.emit(text)
                self.done = rest
                self.calm.start()
                self.update()

    def _calm(self):
        self.done = ""
        self.update()

    def _into_view(self, key):
        """What was opened is seen, without moving more than needed."""
        r = self.known.get(key)
        for k, (y, tall, _, what) in enumerate(self.laid):
            if what and what[0] is r and tall > 60 * self.s:
                over = y + tall + 6 * self.s - self.goal - self._seen().height()
                if over > 0:
                    self._scroll(min(self.goal + over, y - 78 * self.s))
                return

    def _ask(self):
        """Sharp pictures are wanted for what was seen."""
        if self.missing:
            self.wanted.emit(sorted(self.missing))

    def pictures_came(self):
        """Some of the pictures that were wanted are there."""
        self.missing = {n for n in self.missing if self.icons.get(n).isNull()}
        if self.missing:
            self.asks.start()                       # they come a few at a time
        self.update()

    # ---------- moving through the contents ----------
    def _scroll(self, to):
        self.goal = min(max(0.0, to), self._lowest())
        if self.isVisible():
            self.glide.start()
        else:
            self.top = self.goal

    def _glide(self):
        """Moves softly to where the wheel wants to be."""
        way = self.goal - self.top
        self.top = self.goal if abs(way) < 1 else self.top + way * .38
        if self.top == self.goal:
            self.glide.stop()
        self.repaint()
        self._follow()

    def wheelEvent(self, e):
        if self._sized_by_wheel(e):
            return
        self._scroll(self.goal - e.angleDelta().y() / 120 * 98 * self.s)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.BackButton:
            self.go_back()
            return
        at, grip = e.position(), self._grip() if self._lowest() else QRectF()
        if grip and self._seen().contains(at) and at.x() > self.width() - 14 * self.s:
            if not grip.y() <= at.y() <= grip.bottom():
                self._drag_bar(at.y() - grip.height() / 2)
            self.hold = at.y() - self._grip().y()
            self.update()
            return
        super().mousePressEvent(e)

    def _drag_bar(self, y):
        s, seen, long = self.s, self._seen(), self._grip().height()
        self.top = self.goal = min(max(0.0, (y - seen.y() - 4 * s) / max(1, seen.height() - 8 * s - long) * self._lowest()), self._lowest())
        self.update()

    def mouseMoveEvent(self, e):
        if self.hold is not None:
            self._drag_bar(e.position().y() - self.hold)
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if self.hold is not None:
            self.hold = None
            self.update()
            return
        super().mouseReleaseEvent(e)

    def hideEvent(self, e):
        self.glide.stop()
        self.hold, self.top = None, self.goal
        super().hideEvent(e)


# ---------- the drawn signs, each in a field from -1 to 1 ----------
def _path(p, *points, shut=False):
    path = QPainterPath(QPointF(*points[0]))
    for x, y in points[1:]:
        path.lineTo(x, y)
    if shut:
        path.closeSubpath()
    p.drawPath(path)


def _dots(p, color, *points, r=.13):
    p.setBrush(color)
    for x, y in points:
        p.drawEllipse(QPointF(x, y), r, r)


def _pin(p, color):
    path = QPainterPath(QPointF(0, 1.1))
    path.cubicTo(-.35, .55, -.8, .2, -.8, -.3)
    path.arcTo(QRectF(-.8, -1.1, 1.6, 1.6), 180, -180)
    path.cubicTo(.8, .2, .35, .55, 0, 1.1)
    p.drawPath(path)
    _dots(p, color, (0, -.3), r=.2)


def _compass(p, color):
    p.drawEllipse(QPointF(0, 0), 1, 1)
    p.setBrush(color)
    _path(p, (.45, -.45), (.14, .14), (-.45, .45), (-.14, -.14), shut=True)


def _swirl(p, color):
    for k in range(3):
        r = 1.05 - k * .36
        p.drawArc(QRectF(-r, -r, 2 * r, 2 * r), (40 + 120 * k) * 16, 235 * 16)


def _glass(p, color):
    _path(p, (-.75, -1), (.75, -1))
    _path(p, (-.75, 1), (.75, 1))
    _path(p, (-.55, -1), (-.55, -.6), (.55, .6), (.55, 1))
    _path(p, (.55, -1), (.55, -.6), (-.55, .6), (-.55, 1))


def _anvil(p, color):
    _path(p, (-1, -.55), (1, -.55), (.6, .02), (.25, .08), (.42, .75), (-.42, .75), (-.25, .08), (-.6, 0), shut=True)


def _person(p, color):
    p.drawEllipse(QPointF(0, -.52), .45, .45)
    path = QPainterPath(QPointF(-.9, 1))
    path.cubicTo(-.85, .1, .85, .1, .9, 1)
    p.drawPath(path)


def _skull(p, color):
    path = QPainterPath(QPointF(-.45, 1))
    path.lineTo(-.45, .55)
    path.cubicTo(-1.25, .2, -1.05, -1.05, 0, -1.05)
    path.cubicTo(1.05, -1.05, 1.25, .2, .45, .55)
    path.lineTo(.45, 1)
    path.closeSubpath()
    p.drawPath(path)
    _dots(p, color, (-.38, -.12), (.38, -.12), r=.16)


def _plus(p, color):
    p.drawEllipse(QPointF(0, 0), 1, 1)
    _path(p, (-.45, 0), (.45, 0))
    _path(p, (0, -.45), (0, .45))


def _shield(p, color):
    path = QPainterPath(QPointF(0, -1.05))
    path.cubicTo(.4, -.8, .7, -.75, .9, -.75)
    path.cubicTo(.95, .2, .6, .8, 0, 1.1)
    path.cubicTo(-.6, .8, -.95, .2, -.9, -.75)
    path.cubicTo(-.7, -.75, -.4, -.8, 0, -1.05)
    p.drawPath(path)


def _warn(p, color):
    _path(p, (0, -.95), (1.05, .85), (-1.05, .85), shut=True)
    _path(p, (0, -.3), (0, .22))
    _dots(p, color, (0, .53), r=.04)


def _find(p, color):
    p.drawEllipse(QPointF(-.2, -.2), .7, .7)
    _path(p, (.32, .32), (.95, .95))


def _close(p, color):
    _path(p, (-.65, -.65), (.65, .65))
    _path(p, (.65, -.65), (-.65, .65))


def _book(p, color):
    _path(p, (0, -.65), (-1, -.85), (-1, .65), (0, .85), (1, .65), (1, -.85), (0, -.65))
    _path(p, (0, -.65), (0, .85))


def _gem(p, color):
    _path(p, (-.55, -.8), (.55, -.8), (1, -.2), (0, .95), (-1, -.2), shut=True)
    _path(p, (-1, -.2), (1, -.2))
    _path(p, (-.35, -.2), (0, .95), (.35, -.2))


def _node(p, color):
    p.drawEllipse(QPointF(0, 0), .55, .55)
    for x, y in ((0, -1), (1, 0), (0, 1), (-1, 0)):
        _path(p, (x * .6, y * .6), (x, y))
    _dots(p, color, (0, 0), r=.12)


def _stone(p, color):
    _path(p, (0, -1.05), (.8, -.55), (.8, .55), (0, 1.05), (-.8, .55), (-.8, -.55), shut=True)
    _path(p, (0, -.5), (.38, 0), (0, .5), (-.38, 0), shut=True)


def _coin(p, color):
    p.drawEllipse(QPointF(0, 0), 1, 1)
    p.drawEllipse(QPointF(0, 0), .5, .5)


def _dot(p, color):
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(color)
    _path(p, (0, -.42), (.42, 0), (0, .42), (-.42, 0), shut=True)


SIGNS = {"Now": _pin, "Endgame": _compass, "Mechanics": _swirl, "Trials": _glass, "Craft": _anvil, "Character": _person, "compass": _compass, "skull": _skull, "plus": _plus,
         "shield": _shield, "warn": _warn, "find": _find, "close": _close, "book": _book, "gem": _gem, "node": _node, "stone": _stone, "coin": _coin, "dot": _dot, "person": _person}
