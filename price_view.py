"""The window for prices: what people ask for the item that was copied, or how the price of an exchange item moved,
and the player's own list of items.

It stays until the player closes it, and it keeps its size and place while offers come and go: what the mouse is on
must not run away from it. An offer opens where it stands; only "Trade site" leads out of the game."""
import re
import time
from dataclasses import replace

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QKeySequence, QLinearGradient, QPainterPath, QPen, QShortcut

import market
from board import CENTER, GOOD, RIGHT, Board
from itemtext import key
from look import BLOOD, BRIGHT, DIM, FAINT, HOT, LIVE, PRESSED, SOFT, TEXT, TILE, TILE_EDGE, WARN, font
from sheet_view import Words


def ago(when):
    """'3 h' since a moment."""
    s = max(0, time.time() - when)
    return "now" if s < 90 else f"{s / 60:.0f} min" if s < 5400 else f"{s / 3600:.0f} h" if s < 129600 else f"{s / 86400:.0f} days"


def moved(percent):
    """(a change as text, its colour)"""
    if percent is None:
        return "", DIM
    if abs(percent) < .5:
        return "±0%", DIM
    return ("▲ " if percent > 0 else "▼ ") + f"{abs(percent):,.0f}%", GOOD if percent > 0 else WARN


class PriceWindow(Board):
    WIDE, LOW, ROOM = 500, 200, 8       # ROOM: so many offers can be seen at a time
    HINT = "It stays open until you close it with ✕ or Ctrl+Alt+P."
    wanted = Signal(object)         # a Check whose offers are asked for (again)
    chosen = Signal(str)            # the key of a row in the list, or the name of an item that was searched
    starred = Signal(object)        # a Check, or the key of a row
    browser = Signal(object)        # a Check, or the key of a row: to the trade site
    listed = Signal()               # the list is shown: its pictures are needed
    copied = Signal(str)            # a message to a seller
    ROWS = 10

    def __init__(self, icons, shelf):
        super().__init__(icons)
        self.shelf, self.check, self.tab, self.first = shelf, None, "list", 0
        self.top, self.open, self.old, self.past = 0, None, None, []        # the first offer that is seen, the opened one, the answer before, the items before
        self.soon = QTimer(self, singleShot=True, interval=650)             # several clicks on the signs are one question
        self.soon.timeout.connect(self._afresh)
        self.last_row = 0               # the number of the last offer that is seen
        self.total = lambda exalted: f"{exalted:,.1f} ex"
        self.quote = lambda name: (None, None)      # name -> (price in Exalted Orbs, change in 7 days in percent)
        self.volume = lambda name: None
        self.names = lambda: ()                     # everything that can be searched
        self.field.textChanged.connect(self._typed)
        self.field.returnPressed.connect(self._enter)
        QShortcut(QKeySequence("Esc"), self, self.close)

    # ---------- what is shown ----------
    def show_check(self, check, back=False):
        self.soon.stop()
        if self.check and not back and self.check.key != check.key:
            self.past = [c for c in self.past if c.key not in (check.key, self.check.key)][-9:] + [self.check]
        self.check, self.tab, self.top, self.open, self.old = check, "item", 0, None, None
        self.fit()

    def seen(self):
        """What is shown: the answer before stays, paler, until the new one is there."""
        c = self.check
        return self.old if self.old and not c.offers and (c.busy or c.note) else c

    def loading(self):
        return self.tab == "item" and bool(self.check) and (self.check.busy or self.soon.isActive())

    def show_list(self):
        self.tab, self.first = "list", 0
        self.fit()
        self.listed.emit()

    def _place_field(self):
        s = self.s
        self.field.setVisible(self.tab == "list")
        self.field.setPlaceholderText("Search any item: chaos, omen of light, headhunter …")
        self.field.setGeometry(round(14 * s), round(50 * s), round((self.WIDE - 28) * s), round(34 * s))

    def _typed(self, _):
        self.first = 0
        self.fit()
        self.listed.emit()

    def entries(self):
        """[(key, name, below, price in Exalted Orbs, change, starred, kind)] of the list, or of what was searched."""
        words = self.field.text().lower().split()
        if words:
            found = [n for n in self.names() if all(w in n.lower() for w in words)]
            found.sort(key=lambda n: (not n.lower().startswith(words[0]), len(n)))
            out = []
            for n in found[:60]:
                p, c = self.quote(n)
                row = self.shelf.find(n)
                out.append((n, n, "", p, c, bool(row and row["star"]), "exchange"))
            return out
        out = []
        for r in self.shelf.shown():
            if r["kind"] == "gear":
                p, c, below = (r["log"][-1][1] if r["log"] else None), market.change(r["log"]), f"{r['base']}, looked up {ago(r.get('seen', 0))} ago".replace("now ago", "just now")
            else:
                (p, c), below = self.quote(r["name"]), ""
            out.append((r["key"], r["name"], below, p, c, r["star"], r["kind"]))
        return out

    def shown_names(self):
        """The items whose pictures are on the screen now."""
        if self.tab == "item":
            return [self.check.name] if self.check else []
        return [r[1] for r in self.entries()[self.first:self.first + self.ROWS]]

    # ---------- drawing ----------
    def _draw(self, p):
        s, w = self.s, self.WIDE * self.s
        self.zones = []
        x = 12 * s
        if self.tab == "item" and self.past:
            box = QRectF(x - 2 * s, 8 * s, 26 * s, 32 * s)
            self._text(p, box, "‹", 22, BRIGHT if self._zone(box, "back", f"Back to {self.past[-1].name}") else SOFT, CENTER, True)
            x += 26 * s
        for tab, name in (("item", "This item"), ("list", "My items")):
            on, wide = tab == self.tab, self._long(name, 14.5, True) + 22 * s
            hot = self._zone(QRectF(x, 8 * s, wide, 32 * s), "tab:" + tab)
            self._text(p, QRectF(x, 8 * s, wide, 32 * s), name, 14.5, BRIGHT if on else TEXT if hot else DIM, CENTER, True)
            if on:
                p.setPen(QPen(LIVE, 2 * s))
                p.drawLine(QPointF(x + 10 * s, 40 * s), QPointF(x + wide - 10 * s, 40 * s))
            x += wide
        self._rule(p, 12 * s, 41 * s, w - 24 * s)
        box = QRectF(w - 44 * s, 5 * s, 38 * s, 38 * s)
        hot = self._zone(box, "close", "Close")
        if hot:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(HOT)
            p.drawRoundedRect(box.adjusted(3 * s, 3 * s, -3 * s, -3 * s), 6 * s, 6 * s)
        self._text(p, box, "✕", 16, TEXT if hot else SOFT, CENTER)
        y = 52 * s
        if self.tab == "list":
            return self._list(p, 14 * s, 94 * s, w) + 66 * s
        if not self.check:
            self._text(p, QRectF(0, y + 14 * s, w, 30 * s), "Point at an item in the game and press Ctrl+C", 15, SOFT, CENTER)
            return y + 120 * s
        return (self._exchange if self.check.kind == "exchange" else self._gear)(p, 14 * s, y, w) + 66 * s

    def said(self, name, price):
        """A price as text. The Divine Orb is not said in Divine Orbs."""
        return f"{price:,.0f} ex" if name == "Divine Orb" else self.total(price)

    def _star(self, p, box, on, action):
        hot = self._zone(box, action, "On your list. Click to take it off." if on else "Put it on your list")
        self._text(p, box, "★" if on else "☆", 19, LIVE if on or hot else DIM, CENTER)

    def _kept(self, key):
        row = self.shelf.find(key)
        return bool(row and row["star"])

    def _exchange(self, p, left, y, w):
        s, c = self.s, self.check
        self._tile(p, QRectF(left, y, 76 * s, 76 * s), (c.name,))
        x = left + 90 * s
        self._text(p, QRectF(x, y, w - x - 48 * s, 26 * s), c.name, 17, TEXT, bold=True)
        self._star(p, QRectF(w - 48 * s, y - 2 * s, 34 * s, 30 * s), self._kept(c.key), "star")
        price, change = self.quote(c.name)
        text = self.said(c.name, price) if price is not None else "No price right now"
        self._text(p, QRectF(x, y + 26 * s, 240 * s, 34 * s), text, 25 if price is not None else 15, BRIGHT if price is not None else DIM, bold=True)
        says, color = moved(change)
        if says:
            self._text(p, QRectF(x + self._long(text, 25, True) + 14 * s, y + 29 * s, 200 * s, 30 * s), f"{says}  in 7 days", 14, color, bold=True)
        traded = self.volume(c.name)
        many = re.search(r"Stack Size: ([\d,.]+)/", c.text)
        stack = int(re.sub(r"\D", "", many[1])) if many else 1
        below = [f"your {stack}: {self.total(price * stack)}"] if price is not None and stack > 1 else []
        below += [f"{self.total(traded)} traded yesterday"] if traded else []
        self._text(p, QRectF(x, y + 58 * s, w - x - 14 * s, 20 * s), "  ·  ".join(below), 12.5, DIM)
        y += 88 * s
        if c.busy and not c.history:
            self._text(p, QRectF(left, y, w - 2 * left, 120 * s), "Loading the days before …", 14, DIM, CENTER)
        elif c.history:
            self._chart(p, QRectF(left, y, w - 2 * left, 132 * s), c)
        else:
            self._text(p, QRectF(left, y, w - 2 * left, 120 * s), c.note or "No history for this one.", 14, DIM, CENTER)
        self._chip(p, left, y + 140 * s, "Trade site ↗", "browser", "What people offer for it on the official trade site, in your browser", BRIGHT)
        return y + 174 * s

    def _chart(self, p, box, c):
        """A line over the days; the mouse reads off each of them."""
        s, days = self.s, c.history[-30:]
        values = [v for _, v, _ in days]
        low, high = min(values), max(values)
        room = (high - low) or high or 1
        inner = box.adjusted(4 * s, 20 * s, -4 * s, -20 * s)
        step = inner.width() / max(1, len(days) - 1)
        points = [QPointF(inner.x() + k * step, inner.bottom() - (v - low) / room * inner.height()) for k, v in enumerate(values)]
        color = GOOD if values[-1] >= values[0] else WARN
        p.setPen(QPen(FAINT, 1))
        for part in (0, .5, 1):
            p.drawLine(QPointF(inner.x(), inner.y() + part * inner.height()), QPointF(inner.right(), inner.y() + part * inner.height()))
        path = QPainterPath(points[0])
        for q in points[1:]:
            path.lineTo(q)
        under = QPainterPath(path)
        under.lineTo(points[-1].x(), inner.bottom())
        under.lineTo(points[0].x(), inner.bottom())
        g = QLinearGradient(0, inner.y(), 0, inner.bottom())
        for at, strong in ((0, 90), (1, 8)):
            shade = QColor(color)
            shade.setAlpha(strong)
            g.setColorAt(at, shade)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(g)
        p.drawPath(under)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(color, 2.2 * s, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.drawPath(path)
        unit = {"exalted": "ex", "divine": "div", "chaos": "c"}.get(c.unit, "")

        def said(v):
            return (f"{v:,.0f}" if v >= 100 else f"{v:,.1f}" if v >= 1 else f"{v:.2g}") + f" {unit}"
        top, bottom = values.index(high), values.index(low)
        for k, up in ((top, True), (bottom, False)):
            wide = self._long(said(values[k]), 12) + 8 * s
            at = min(max(points[k].x() - wide / 2, box.x()), box.right() - wide)
            edge = not up and min(k, len(days) - 1 - k) * step < 90 * s         # the dates stand there
            self._text(p, QRectF(at + (14 * s if edge and k < len(days) / 2 else -14 * s if edge else 0), points[k].y() - 19 * s if up or edge else points[k].y() + 2 * s, wide, 17 * s), said(values[k]), 12, SOFT, CENTER)
            if high == low:
                break
        for k, (day, v, _) in enumerate(days):
            before = values[k - 1] if k else None
            says, _ = moved((v / before - 1) * 100) if before else ("", None)
            zone = QRectF(points[k].x() - step / 2, box.y(), step, box.height())
            date = time.strftime("%d %b", time.strptime(day, "%Y-%m-%d"))
            if self._zone(zone, "", f"{date}: {said(v)}" + (f"  ({says} from the day before)" if says else "")):
                p.setPen(QPen(DIM, 1))
                p.drawLine(QPointF(points[k].x(), inner.y()), QPointF(points[k].x(), inner.bottom()))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(TEXT)
                p.drawEllipse(points[k], 4 * s, 4 * s)
        first = time.strftime("%d %b", time.strptime(days[0][0], "%Y-%m-%d"))
        self._text(p, QRectF(box.x(), box.bottom() - 16 * s, 120 * s, 16 * s), first, 11.5, DIM)
        self._text(p, QRectF(box.right() - 120 * s, box.bottom() - 16 * s, 120 * s, 16 * s), time.strftime("%d %b", time.strptime(days[-1][0], "%Y-%m-%d")), 11.5, DIM, RIGHT)

    def _gear(self, p, left, y, w):
        s, c = self.s, self.check
        seen = self.seen()
        pale = self.soon.isActive() or seen is not c
        self._text(p, QRectF(left, y, w - left - 48 * s, 26 * s), c.name, 17, BRIGHT if c.kind == "unique" else TEXT, bold=True)
        self._star(p, QRectF(w - 48 * s, y - 2 * s, 34 * s, 30 * s), self._kept(c.key), "star")
        if c.kind == "unique":
            price, change = self.quote(c.name)
            says, color = moved(change)
            text = (f"usually {self.total(price)}" if price is not None else c.base)
            self._text(p, QRectF(left, y + 25 * s, 300 * s, 20 * s), text, 13, DIM)
            self._text(p, QRectF(left + self._long(text, 13) + 10 * s, y + 25 * s, 200 * s, 20 * s), f"{says} in 7 days" if says else "", 13, color)
        elif c.base != c.name:
            self._text(p, QRectF(left, y + 25 * s, 300 * s, 20 * s), f"{c.base}, item level {c.item.level}" if c.item and c.item.level else c.base, 13, DIM)
        # the answer first
        y += 50 * s
        worth = seen.worth()
        p.setOpacity(.45 if pale else 1)
        if worth is not None:
            low = min(o.exalted for o in seen.offers if o.exalted is not None)
            text = f"about {self.total(worth)}"
            self._text(p, QRectF(left, y, w - 2 * left, 36 * s), text, 27, BRIGHT, bold=True)
            many = "100,000+" if seen.total >= 100000 else f"{seen.total:,}"
            self._text(p, QRectF(left, y, w - 2 * left, 20 * s), f"{many} for sale", 13, SOFT, RIGHT)
            self._text(p, QRectF(left, y + 17 * s, w - 2 * left, 20 * s), f"cheapest {self.total(low)}", 13, DIM, RIGHT)
        else:
            text = "Asking the trade site …" if c.busy or self.soon.isActive() else "Nobody sells one like this" if c.total == 0 else "No price yet"
            self._text(p, QRectF(left, y, w - 2 * left, 36 * s), text, 19, SOFT, bold=True)
        p.setOpacity(1)
        y += 44 * s
        self._rule(p, left, y - 3 * s, w - 2 * left)
        y += 4 * s
        # what an offer has to have
        x = left
        if c.filters:
            self._text(p, QRectF(left, y, w - 2 * left, 20 * s), "Compared by what is green. Click a sign to switch it:", 12.5, DIM)
            y += 23 * s
        for k, f in enumerate(c.filters):
            label = ("✓ " if f.on else "" if f.label.startswith("+") else "+ ") + (f.label if len(f.label) < 46 else f.label[:44].rstrip() + "…")
            wide = min(self._long(label, 12.5) + 18 * s, w - 2 * left)
            if x + wide > w - left:
                x, y = left, y + 29 * s
            box = QRectF(x, y, wide, 25 * s)
            hot = self._zone(box, f"filter:{k}", ("Offers must have this. Click to leave it out." if f.on else "Does not count. Click to ask for it.") if len(f.label) < 46 else f.label)
            p.setPen(QPen(LIVE if hot else GOOD if f.on else TILE_EDGE, 1.4 if hot else 1))
            p.setBrush(PRESSED if hot and self.down == f"filter:{k}" else QColor(30, 42, 27) if f.on else TILE)
            p.drawRoundedRect(box, 6 * s, 6 * s)
            self._text(p, box, label, 12.5, GOOD if f.on else TEXT if hot else DIM, CENTER)
            x += wide + 6 * s
        y += 32 * s if c.filters else 0
        if any(f.value for f in c.filters):
            self._text(p, QRectF(left, y, 60 * s, 25 * s), "Rolls:", 12.5, DIM)
            x = left + self._long("Rolls:", 12.5) + 8 * s
            for k, near in enumerate(market.CLOSE):
                says = "any" if not near else "same or better" if near == 1 else f"{near:.0%} or more"
                on, wide = near == c.close, self._long(says, 12.5) + 16 * s
                box = QRectF(x, y, wide, 24 * s)
                hot = self._zone(box, f"near:{k}", "How near an offer has to come to the numbers on your item")
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(PRESSED if on else HOT if hot else TILE)
                p.drawRoundedRect(box, 5 * s, 5 * s)
                self._text(p, box, says, 12.5, BRIGHT if on else TEXT if hot else DIM, CENTER)
                x += wide + 4 * s
            y += 33 * s
        # the offers, always in the same room
        self._rule(p, left, y - 2 * s, w - 2 * left)
        y += 5 * s
        room = QRectF(left, y, w - 2 * left, self.ROOM * 28 * s)
        if c.note and not c.busy and not c.offers:
            box = Words(c.note, font(14 * s), WARN, room.width())
            box.draw(p, left, y + 10 * s)
            self._chip(p, left, y + box.height + 24 * s, "Ask again", "again", "", BRIGHT)
        elif seen.offers:
            p.setOpacity(.45 if pale else 1)
            self._offers_in(p, room, seen)
            p.setOpacity(1)
        elif c.total == 0 and not self.loading():
            box = Words("Click a green sign to leave it out, or allow other rolls.", font(14 * s), SOFT, room.width())
            box.draw(p, left, y + 10 * s)
        else:                                       # empty rows, so that the place is known
            p.setPen(Qt.PenStyle.NoPen)
            for k in range(self.ROOM):
                p.setBrush(QColor(255, 255, 255, 14 - k))
                p.drawRoundedRect(QRectF(left, y + k * 28 * s, room.width() * (1 - k % 3 * .09), 24 * s), 5 * s, 5 * s)
        y = room.bottom() + 8 * s
        x = left + self._chip(p, left, y, "Trade site ↗", "browser", "The same search on the official trade site, in your browser: to buy, or to refine it", BRIGHT) + 7 * s
        self._chip(p, x, y, "Ask again", "again", "Look for new offers", SOFT)
        first, last = self.top + 1, self.last_row
        if seen.offers and (last < len(seen.offers) or self._more(seen) or first > 1):
            self._text(p, QRectF(left, y, room.width(), 27 * s), f"{first}–{last} of {min(seen.total, 100) if seen.total > 0 else len(seen.offers)} · wheel for more", 12, DIM, RIGHT)
        return y + 36 * s

    @staticmethod
    def _more(c):
        """Whether the site has offers that were not fetched yet."""
        return len(c.offers) < min(c.total, len(c.ids))

    def _offers_in(self, p, room, c):
        """As many offers as fit, the opened one with all it has."""
        s = self.s
        mine = {key(l) for a in (c.item.affixes if c.item else ()) for l in a.text.split("\n")} | {key(l) for l in (c.item.others if c.item else ())}
        p.save()
        p.setClipRect(room)
        y, self.last_row = room.y(), self.top
        for k in range(self.top, len(c.offers)):
            o, tall = c.offers[k], self._tall(c, k)
            if y + 28 * s > room.bottom() + 5 * s:
                break
            row, opened = QRectF(room.x(), y, room.width(), tall - 1 * s), k == self.open
            hot = self._zone(QRectF(row.x(), y, row.width(), 27 * s), f"offer:{k}", "Click to close it" if opened else "Click to see all it has")
            p.setPen(QPen(LIVE, 1) if opened else Qt.PenStyle.NoPen)
            p.setBrush(PRESSED if hot and self.down == f"offer:{k}" else HOT if hot else TILE if k % 2 == 0 or opened else QColor(255, 255, 255, 6))
            p.drawRoundedRect(row, 5 * s, 5 * s)
            left = room.x()
            self._picture(p, QRectF(left + 6 * s, y + 2 * s, 23 * s, 23 * s), o.money)
            amount = f"{o.amount:g}"
            self._text(p, QRectF(left + 35 * s, y, 90 * s, 27 * s), amount, 15, TEXT, bold=True)
            if o.exalted is not None and o.money != "Exalted Orb":
                self._text(p, QRectF(left + 35 * s + self._long(amount, 15, True) + 10 * s, y, 130 * s, 27 * s), f"= {self.total(o.exalted)}", 12, DIM)
            self._text(p, QRectF(left + 200 * s, y, 150 * s, 27 * s), (f"level {o.level}" if o.level else "") + ("  ·  corrupted" if o.corrupted else ""), 12.5, WARN if o.corrupted else DIM)
            self._text(p, QRectF(left, y, room.width() - 26 * s, 27 * s), ago(o.when) if o.when else "", 12.5, SOFT, RIGHT)
            self._text(p, QRectF(left, y, room.width() - 9 * s, 27 * s), "▴" if opened else "▾", 11, BRIGHT if hot else DIM, RIGHT)
            if opened:
                at = y + 30 * s
                for line in o.lines[:9] or ["No modifiers"]:
                    same = key(line) in mine
                    self._text(p, QRectF(left + 12 * s, at, room.width() - 24 * s, 18 * s), ("✓ " if same else "    ") + line.replace("\n", " / "), 12.5, GOOD if same else SOFT)
                    at += 18 * s
                if o.message:
                    self._chip(p, left + 10 * s, at + 5 * s, "Copy message", f"write:{k}", f"The message to {o.seller or 'the seller'}: paste it in the game's chat with Enter, Ctrl+V", BRIGHT, px=12.5)
                elif o.seller:
                    self._text(p, QRectF(left + 12 * s, at + 5 * s, room.width() - 24 * s, 27 * s), f"Sold by {o.seller}", 12.5, DIM)
            self.last_row = k + 1
            y += tall
        p.restore()

    def _tall(self, c, k):
        if k != self.open:
            return 28 * self.s
        o = c.offers[k]
        return (28 + 6 + 18 * max(1, min(9, len(o.lines))) + (36 if o.message or o.seller else 4)) * self.s

    def _into_view(self, c):
        """The opened offer is seen whole."""
        while self.open is not None and self.top < self.open and sum(self._tall(c, k) for k in range(self.top, self.open + 1)) > self.ROOM * 28 * self.s:
            self.top += 1

    def _list(self, p, left, y, w):
        s, rows = self.s, self.entries()
        if not rows:
            text = "Nothing is called that." if self.field.text().strip() else "Items you look up with Ctrl+C appear here. Star the ones you want to keep, or search above."
            box = Words(text, font(14.5 * s), DIM, w - 2 * left - 20 * s)
            box.draw(p, left + 10 * s, y + 10 * s)
            return y + box.height + 30 * s
        self.first = min(self.first, max(0, len(rows) - self.ROWS))
        for key, name, below, price, change, star, kind in rows[self.first:self.first + self.ROWS]:
            row = QRectF(left, y, w - 2 * left, 38 * s)
            hot = self._zone(row, "row:" + key, f"{name}: click for " + ("the days before" if kind == "exchange" else "what people ask now"))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(HOT if hot else TILE)
            p.drawRoundedRect(row.adjusted(0, 0, 0, -3 * s), 6 * s, 6 * s)
            self._star(p, QRectF(left + 2 * s, y, 28 * s, 35 * s), star, "mark:" + key)
            self._picture(p, QRectF(left + 32 * s, y + 3 * s, 29 * s, 29 * s), name)
            tall = 35 * s if not below else 21 * s
            self._text(p, QRectF(left + 70 * s, y, w - left - 284 * s, tall), name, 14, TEXT)
            if below:
                self._text(p, QRectF(left + 70 * s, y + 18 * s, w - left - 284 * s, 15 * s), below, 11, DIM)
            self._text(p, QRectF(w - left - 210 * s, y, 96 * s, 35 * s), self.said(name, price) if price is not None else "–", 14.5, BRIGHT, RIGHT, True)
            says, color = moved(change)
            self._text(p, QRectF(w - left - 110 * s, y, 78 * s, 35 * s), says, 13, color, RIGHT)
            box = QRectF(w - left - 28 * s, y, 26 * s, 35 * s)
            self._text(p, box, "↗", 15, BRIGHT if self._zone(box, "site:" + key, "Open it on the official trade site") else DIM, CENTER)
            y += 38 * s
        if len(rows) > self.ROWS:
            self._text(p, QRectF(left, y, w - 2 * left, 20 * s), f"{self.first + 1}–{min(len(rows), self.first + self.ROWS)} of {len(rows)}: the wheel shows more", 12, DIM, CENTER)
            y += 20 * s
        return y + 4 * s

    # ---------- what the player does ----------
    def _enter(self):
        rows = self.entries()
        if rows:
            self.chosen.emit(rows[0][0])

    def _do(self, action, back=False):
        what, _, rest = action.partition(":")
        c = self.check
        if what == "close":
            self.close()
        elif what == "back" and self.past:
            self.show_check(self.past.pop(), True)
        elif what == "tab":
            if rest == "list":
                self.show_list()
            else:
                self.tab = "item"
                self.fit()
        elif what == "star":
            self.starred.emit(c)
            self.fit()
        elif what == "mark":
            self.starred.emit(rest)
            self.fit()
        elif what == "row":
            self.chosen.emit(rest)
        elif what == "browser":
            self.browser.emit(c)
        elif what == "site":
            self.browser.emit(rest)
        elif what == "offer":
            k = int(rest)
            self.open = None if self.open == k else k
            self._into_view(self.seen())
            self.fit()
        elif what == "write":
            self.copied.emit(self.seen().offers[int(rest)].message)
            self.tell("Copied. In the game: Enter, Ctrl+V, Enter.")
        elif what == "filter":
            f = c.filters[int(rest)]
            f.on = not f.on
            self.soon.start()
            self.fit()
        elif what == "near":
            c.close = market.CLOSE[int(rest)]
            self.soon.start()
            self.fit()
        elif what == "again":
            self._afresh()

    def _afresh(self):
        """A question of its own: an answer to the one before, still on its way, finds nobody."""
        self.soon.stop()
        if not self.check or self.check.kind == "exchange":
            return
        if self.check.offers:
            self.old = self.check
        self.top, self.open = 0, None
        self.check = replace(self.check, question="", ids=[], offers=[], total=-1, note="", busy=False)
        self.wanted.emit(self.check)
        self.fit()

    def wheelEvent(self, e):
        if self._sized_by_wheel(e):
            return
        if self.tab == "list":
            self.first = max(0, self.first + (3 if e.angleDelta().y() < 0 else -3))
            self.fit()
            self.listed.emit()
        elif self.check and self.check.offers:
            c, down = self.check, e.angleDelta().y() < 0
            if down and self.last_row < len(c.offers):
                self.top += 1
            elif not down:
                self.top = max(0, self.top - 1)
            if down and self.last_row >= len(c.offers) - 2 and self._more(c) and not c.busy:
                self.wanted.emit(c)
            self.fit()
