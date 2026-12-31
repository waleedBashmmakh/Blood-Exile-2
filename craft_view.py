"""The crafting adviser's window: a line that says what to do next, what the player wants, what the last step brought,
what to use now as one big picture, the way after it and everything it takes as small ones. Other ways are folded away.
Words stand at the bottom, for what the mouse points at.

Like the sheet it leaves the keyboard to the game until the player clicks into the text field.
"""
import re
from collections import Counter
from dataclasses import dataclass, field

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFontMetricsF, QImage, QKeySequence, QPainter, QPen, QPixmap, QShortcut

import crafting
from board import CENTER, GOOD, RIGHT, Board, amount
from itemtext import POPULAR, Goal, goal_from_words, goals_from_item, main_ones, settled, suggestions, usual_tier, wish
from look import BACK, BLOOD, BRIGHT, DIM, HOT, LIVE, PRESSED, SOFT, TEXT, TILE, TILE_EDGE, WARN, Glass, font
from sheet_view import Words


CHANGES = {                 # what a step does to an item: (fewest, most) modifiers that come, and that go
    "transmute": ((1, 2), (0, 0)), "augment": ((1, 1), (0, 0)), "regal": ((1, 1), (0, 0)), "alchemy": ((4, 4), (0, 2)), "essence": ((1, 1), (0, 0)), "exalt": ((1, 2), (0, 0)),
    "chaos": ((1, 1), (1, 1)), "swap": ((1, 1), (1, 1)), "annul": ((0, 0), (1, 1)), "bone": ((1, 1), (0, 1)), "reveal": ((1, 1), (1, 1)), "flux": ((1, 3), (1, 3))}


@dataclass(eq=False)
class Work:
    """One step that was done, as the item showed it when it was copied again."""
    step: object                # the Step that was advised, None when something else was done
    came: list                  # the texts of the new modifiers
    gone: list
    good: int                   # wishes that were filled, less those that were lost
    cost: float = 0             # in Exalted Orbs

    def says(self):
        came, gone = " and ".join(t.replace("\n", " / ") for t in self.came), " and ".join(t.replace("\n", " / ") for t in self.gone)
        if self.step and self.step.kind == "restart":
            return "A new base"
        if self.good > 0:
            return f"✓  {came or 'One step closer'}: what you wanted"
        if self.good < 0:
            return f"✗  Lost {gone}" + (f", got {came}" if came else "")
        return f"Got {came}: not on your list" if came else f"Took away {gone}" if gone else "Changed"


@dataclass(eq=False)
class Job:
    """One item being worked on, with all that belongs to it."""
    item: object = None
    goals: list = field(default_factory=list)
    spare: list = field(default_factory=list)       # wishes left out for now: a click takes them back
    result: object = None                           # the Plan
    busy: bool = False                              # it is being worked out, or waits for that
    whole: bool = False                             # the other ways and the cheaper wishes are there too
    stale: bool = False                             # the plan is from before the last step; it stays until the new one is there
    way: str = "Cheapest"                           # what the player looks at: a way,
    alt: int = -1                                   # another first step,
    branch: bool = False                            # what comes after bad luck
    frame: object = None                            # the frame on the item in the game
    frame_at: tuple = None                          # where that is, and what the item looks like
    seen: float = 0                                 # when it was seen there last
    work: list = field(default_factory=list)        # what was done to it so far

    def step(self):
        """The step the player was shown."""
        q = self.plan()
        if not q or not q.steps:
            return None
        return q.other[self.alt][1][0] if 0 <= self.alt < len(q.other) else q.steps[0]

    def note(self, item, filled, worth):
        """The item was copied again: what the step did to it. filled: item -> the wishes that are on it; worth: name -> its price."""
        before, now = (Counter(a.text for a in i.affixes) for i in (self.item, item))
        came, gone = list((now - before).elements()), list((before - now).elements())
        if not came and not gone and self.item.rarity == item.rarity:
            return                                  # only looked at
        step, was, has = self.step(), filled(self.item), filled(item)
        if step and step.kind != "restart":
            (a, b), (c, d) = CHANGES.get(step.kind, ((0, 9), (0, 9)))
            if not (a <= len(came) <= b and c <= len(gone) <= d):
                step = None                         # something else was used
        elif step and item.rarity != "Normal" and before & now:
            step = None
        cost = sum(worth(n) * (step.count if k == 0 else 1) for k, n in enumerate(step.items)) if step else 0
        self.work = (self.work + [Work(step, came, gone, 0 if step and step.kind == "restart" else len(has - was) - len(was - has), cost)])[-60:]

    def plan(self):
        """The plan of the way that is chosen."""
        return next((q for name, q in self.result.ways if name == self.way), self.result) if self.result else None


def budget_of(text, divine):
    """A sum in Divine Orbs that somebody wrote: "50 div", "budget 50", "2000 ex". None: it is something else."""
    m = re.fullmatch(r"\s*(my |max\w* |up to )?(budget)?\s*:?\s*([\d.,]+)\s*(k?)\s*(d|divs?|divines?|ex|exalts?|exalteds?)?\s*(budget|max\w*)?\s*", text, re.I)
    if not m or not (m[4 + 1] or m[2] or m[6]):
        return None
    try:
        n = float(m[3].replace(",", "")) * (1000 if m[4] else 1)
    except ValueError:
        return None
    return round(n / divine, 2) if (m[5] or "").lower().startswith("e") else n


def _of_the_job(name):
    return property(lambda w: getattr(w.job, name), lambda w, value: setattr(w.job, name, value))


class CraftWindow(Board):
    WIDE, LOW, MOST = 620, 250, 8
    item, goals, spare, result, busy, way, alt, branch = (_of_the_job(n) for n in ("item", "goals", "spare", "result", "busy", "way", "alt", "branch"))
    LEAD = 66                       # the height of the guide
    chosen = Signal()               # another item, or one item fewer
    more_changed = Signal(bool)
    several_changed = Signal(bool)
    asked = Signal()                # item or wishes changed: work out the way
    picture = Signal()              # the player wants to give a picture
    dropped = Signal(object)        # a picture as QImage
    named = Signal(str)             # a base typed by its name
    copied = Signal(str)
    base_price = Signal()
    spend = Signal(float)           # what the player can spend, in Divine Orbs; 0: any

    def __init__(self, facts, adviser):
        super().__init__()
        self.facts, self.adviser = facts, adviser
        self.job = Job()
        self.jobs, self.several, self.all = [self.job], False, False    # all: the view of all items together
        self.more = False                           # the other ways are unfolded
        self.price, self.total, self.worth = lambda name, times=1: None, lambda ex: f"{ex:,.0f} ex", lambda name: 0
        self.divine = lambda: crafting.USUAL["Divine Orb"]          # its price in Exalted Orbs
        self.budget = 0.0                           # in Divine Orbs
        self.follows = lambda: False                # whether the item is looked at again by itself after a click on it
        self.setAcceptDrops(True)
        self.field.pasted.connect(self.dropped)
        self.field.textChanged.connect(self._typed)
        self.field.returnPressed.connect(self._enter)
        QShortcut(QKeySequence("Esc"), self, self._escape)
        QShortcut(QKeySequence.StandardKey.Paste, self, self.field.picture)

    def hint(self):
        return "Point at a picture to read more." if self.result and self.result.steps else "✕ closes this. Ctrl+Alt+A opens it again."

    def loading(self):
        return self.busy and not self.all

    def wished(self):
        """item -> the numbers of the wishes that are on it, as they are now."""
        goals = list(self.goals)
        return lambda item: set(self.adviser.match(item, goals)[0]) if goals and item.base in self.facts["affixes"]["bases"] else set()

    def _place_field(self):
        s = self.s
        pm = QPixmap(1, 1)
        p = QPainter(pm)
        off = self._strip(p, self.WIDE * s)
        p.end()
        self.field.setPlaceholderText("What do you want?  life, fire res 40, 35% movement speed …" if self.item else "… or type a base, such as Sapphire Ring")
        self.field.setVisible(not self.all)
        self.field.setGeometry(round(16 * s), round((52 + self.LEAD) * s + off), round((self.WIDE - 32 - 46) * s), round(36 * s))

    # ---------- what is shown ----------
    def show_item(self, item, goals, spare=(), keep=False):
        """keep: the same item after a step; what was shown stays, dimmed, until the new way is there."""
        before = self.result if keep and self.result and not self.result.trouble and self.result.steps else None
        if not self.item or item.cls != self.item.cls or spare:
            self.spare = list(spare)
        self.item, self.goals, self.result, self.busy, self.job.stale = item, goals, before, False, bool(before)
        pool = self.pool()
        self.spare = [g for g in self.spare if pool and all(k in pool.ladders for k in g.keys)]
        self.alt, self.branch = -1, False
        self.fit()

    def show_plan(self, plan, job=None):
        if job and job is not self.job:             # an item in the background
            job.result, job.busy, job.stale = plan, False, False
            self.fit()
            return
        first = lambda q: [(s.kind, s.items, s.count) for s in q.steps[:1]] if q else None
        if first(self.result) != first(plan):
            self.alt, self.branch = -1, False
        self.result, self.busy, self.job.stale = plan, False, False
        self.fit()

    def add_job(self):
        """Room for one more item; the oldest goes when there are too many."""
        if len(self.jobs) >= self.MOST:
            self.remove(self.jobs[0])
        self.job = Job()
        self.jobs.append(self.job)
        return self.job

    def remove(self, job):
        if job.frame:
            job.frame.hide()
            job.frame.deleteLater()
            job.frame = None
        if job in self.jobs:
            self.jobs.remove(job)
        if not self.jobs:
            self.jobs = [Job()]
        if self.job not in self.jobs:
            self.job = self.jobs[-1]
        self.all = self.all and len(self.jobs) > 1

    def set_several(self, on):
        self.several = on
        if not on:                                  # only the one that is open stays
            for job in [j for j in self.jobs if j is not self.job]:
                self.remove(job)
            self.all = False

    def working(self):
        self.busy = True
        self.update()

    def pool(self):
        return self.adviser.pool(self.item.base) if self.item and self.item.base in self.facts["affixes"]["bases"] else None

    # ---------- drawing ----------
    def _step(self, p, box, step, glow=None):
        own = {"restart": "base", "reveal": "well", "reforge": "bench"}.get(step.kind)
        if own:
            p.setPen(QPen(glow or TILE_EDGE, 1.6 if glow else 1))
            p.setBrush(TILE)
            p.drawRoundedRect(box, 7 * self.s, 7 * self.s)
            self._sign(p, box, own, BRIGHT)
        else:
            self._tile(p, box, step.items, f"×{step.count}" if step.count > 1 else "", glow)

    def _draw(self, p):
        """Everything but the frame and the words at the bottom. Returns the height it needs."""
        s, w = self.s, self.WIDE * self.s
        self.zones = []
        off = self._strip(p, w)
        pad, y = 16 * s, 8 * s + off
        title = "Crafting adviser" if not self.item else self.item.base
        if self.all:
            return self._together(p, pad, y, w)
        end = w - (204 if self.item and self.pool() else 94) * s            # the dots begin there
        level = f"item level {self.item.level}" if self.item else ""
        room = end - pad - (self._long(level, 13) + 14 * s if level else 0)
        self._text(p, QRectF(pad, y, room, 38 * s), title, 19, BRIGHT, bold=True)
        if level:
            x = pad + min(self._long(title, 19, True), room) + 12 * s
            self._text(p, QRectF(x, y + 2 * s, end - x + 4 * s, 38 * s), level, 13, DIM)
            self._slots(p, w - 92 * s, y + 13 * s)
        box = QRectF(w - 46 * s, y, 34 * s, 38 * s)
        self._text(p, box, "✕", 17, TEXT if self._zone(box, "close") else SOFT, CENTER)
        self._switch(p, QRectF(w - 80 * s, y, 32 * s, 38 * s))
        self._rule(p, pad, y + 37 * s, w - 2 * pad)
        self._guide(p, pad, y + 42 * s, w)
        self._rule(p, pad, y + (39 + self.LEAD) * s, w - 2 * pad)
        off += self.LEAD * s
        # the camera beside the text field
        box = QRectF(w - pad - 40 * s, 52 * s + off, 40 * s, 36 * s)
        hot = self._zone(box, "picture", "Show me a picture of the item you want: click and draw a box around it on the screen. You can also paste one with Ctrl+V or drop a file here.")
        p.setPen(QPen(LIVE if hot else TILE_EDGE, 1))
        p.setBrush(HOT if hot else TILE)
        p.drawRoundedRect(box, 6 * s, 6 * s)
        c = box.center()
        p.setPen(QPen(LIVE, 1.6 * s))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(QRectF(c.x() - 11 * s, c.y() - 6 * s, 22 * s, 15 * s), 3 * s, 3 * s)
        p.drawLine(QPointF(c.x() - 4 * s, c.y() - 9 * s), QPointF(c.x() + 4 * s, c.y() - 9 * s))
        p.drawEllipse(QPointF(c.x(), c.y() + 1.5 * s), 4.2 * s, 4.2 * s)
        y = 98 * s + off
        if self.field.text().strip():
            return self._offers(p, pad, y, w) + 66 * s
        if not self.item:
            return self._hello(p, y, w) + 66 * s
        y = self._wishes(p, pad, y, w)
        r = self.result
        if self.busy and not (r and r.steps):
            self._text(p, QRectF(pad, y + 20 * s, w - 2 * pad, 60 * s), "Looking for the cheapest way …", 16, DIM, CENTER)
            return y + 170 * s
        if not self.goals or not r:
            return y + 66 * s
        if r.trouble:
            box = Words(r.trouble, font(16 * s), WARN, w - 2 * pad)
            box.draw(p, pad, y + 14 * s)
            return y + box.height + 94 * s
        p.setOpacity(.45 if self.busy else 1)
        if r.done:
            box = QRectF(w / 2 - 38 * s, y + 14 * s, 76 * s, 76 * s)
            p.setPen(QPen(GOOD, 2))
            p.setBrush(QColor(30, 46, 28))
            p.drawEllipse(box)
            self._sign(p, box, "done", GOOD)
            self._text(p, QRectF(pad, y + 96 * s, w - 2 * pad, 26 * s), "Finished: it has all you want", 17, GOOD, CENTER, True)
            y += 128 * s
            y = self._did(p, pad, y, w)
        else:
            if self.way != "Cheapest" and self.way not in [name for name, _ in r.ways]:
                self.way = "Cheapest"
            v = next((q for name, q in r.ways if name == self.way), r)
            steps = v.other[self.alt][1] if 0 <= self.alt < len(v.other) else v.steps
            y = self._did(p, pad, y, w)
            y = self._verdict(p, pad, y, w, r)
            y = self._now(p, pad, y, w, steps[0])
            y = self._after(p, pad, y, w, steps[1:], v.missed if self.alt < 0 else [])
            y = self._needs(p, pad, y, w, v)
            y = self._budget(p, pad, y, w, r)
            y = self._fold(p, pad, y, w, r, v)
            if self.more:
                y = self._ways(p, pad, y, w, r)
                y = self._others(p, pad, y, w, v)
        if self.more or r.done:
            y = self._less(p, pad, y, w, r)
        for note in r.notes if self.more or r.done else [n for n in r.notes if n.startswith("No")]:
            box = Words(note, font(12.5 * s), DIM, w - 2 * pad)
            box.draw(p, pad, y + 6 * s)
            y += box.height + 6 * s
        p.setOpacity(1)
        return y + 72 * s

    def now(self):
        """(which of the three steps the player is at, what to do in one sentence)"""
        r, step = self.result, self.job.step()
        if not self.item:
            return 0, "Point at an item in your bag or stash and press Alt+C."
        if not self.goals:
            return 1, "What do you want on it? Click it below, write it, or show a picture."
        if self.job.stale:
            return 2, "Checking what that brought …"
        if r and r.done:
            return 3, "Finished. Point at the next item and press Alt+C."
        if r and r.trouble:
            return 1, "That does not work: change what you want."
        if not step:
            return 2, "Working out the best way …"
        if step.kind == "restart":
            return 2, f"Take a new white {self.item.base}. Then point at it and press Alt+C."
        if r and r.odds and r.odds.state == "failed":
            return 2, f"This one has failed. Take a new white {self.item.base}; going on with it costs just as much."
        what = f"{step.title}." if not step.items else f"Use {step.items[0]}" + (" with " + " and ".join(step.items[1:]) if step.items[1:] else "") + " on it."
        return 2, what + (" Then keep the mouse on it for a moment." if self.follows() and self.job.frame_at else " Then point at it and press Alt+C again.")

    def _guide(self, p, left, y, w):
        """Three steps, the one the player is at lit, and what to do in one sentence."""
        s, (at, says) = self.s, self.now()
        x = left
        for k, name in enumerate(("Pick an item", "Say what you want", "Use, then check")):
            done, on = k < at, k == at
            ring = QRectF(x, y + 2 * s, 20 * s, 20 * s)
            color = GOOD if done else LIVE if on else DIM
            p.setPen(QPen(color, 1.5 * s))
            p.setBrush(LIVE if on else Qt.BrushStyle.NoBrush)
            p.drawEllipse(ring)
            self._text(p, ring, "✓" if done else str(k + 1), 12, BRIGHT if on else color, CENTER, True)
            wide = self._long(name, 13.5, on)
            self._text(p, QRectF(x + 27 * s, y, wide + 4 * s, 24 * s), name, 13.5, TEXT if on else color, bold=on)
            x += wide + 40 * s
            if k < 2:
                p.setPen(QPen(DIM, 1.2 * s))
                p.drawLine(QPointF(x - 4 * s, y + 12 * s), QPointF(x + 18 * s, y + 12 * s))
                x += 28 * s
        self._text(p, QRectF(left, y + 28 * s, w - 2 * left, 24 * s), says, 14.5, GOOD if at == 3 else BRIGHT, bold=True)
        self._zone(QRectF(left, y + 28 * s, w - 2 * left, 24 * s), "", says)

    def _did(self, p, left, y, w):
        """What the last step brought, and all that was done so far."""
        work, s = self.job.work, self.s
        if not work:
            return y
        last = work[-1]
        color = GOOD if last.good > 0 else WARN if last.good < 0 else SOFT
        box = QRectF(left, y + 2 * s, w - 2 * left, 62 * s)
        p.setPen(QPen(color, 1.2))
        p.setBrush(QColor(26, 36, 24) if last.good > 0 else QColor(48, 16, 21) if last.good < 0 else TILE)
        p.drawRoundedRect(box, 7 * s, 7 * s)
        self._zone(box, "", "The last step: " + last.says())
        self._text(p, QRectF(left + 12 * s, y + 5 * s, box.width() - 24 * s, 24 * s), last.says(), 14.5, color, bold=True)
        spent, x, side = sum(d.cost for d in work), left + 12 * s, 24 * s
        text = f"{len(work)} step{'s' if len(work) > 1 else ''}" + (f"  ·  about {self.total(spent)} so far" if spent >= .05 else "")
        room = box.width() - 36 * s - self._long(text, 12.5)
        for d in work[-max(1, int(room / (side + 9 * s))):]:
            cell = QRectF(x, y + 32 * s, side, side)
            self._zone(cell, "", (f"{d.step.title}: " if d.step else "") + d.says())
            if d.step and d.step.items:
                self._picture(p, cell, d.step.items[0])
            else:
                self._sign(p, cell, "base", SOFT)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(GOOD if d.good > 0 else WARN if d.good < 0 else QColor("#85858e"))
            p.drawEllipse(QRectF(cell.right() - 6 * s, cell.bottom() - 6 * s, 8 * s, 8 * s))
            x += side + 9 * s
        self._text(p, QRectF(left, y + 32 * s, box.width() - 12 * s, side), text, 12.5, DIM, RIGHT)
        return y + 74 * s

    def _verdict(self, p, left, y, w, r):
        """Whether this item can still get there or has failed, how close it can get, and what could ruin it."""
        o, s = r.odds, self.s
        if o is None:
            return y
        red = QColor(48, 16, 21)
        lead, color, back = {"new": (f"A new base: about 1 in {max(1, round(1 + r.bases)):,} gets there", BRIGHT, TILE),
                             "goal": ("This item can still get there", GOOD if o.own > .5 else BRIGHT, TILE),
                             "half": ("The whole goal has failed, but not half the value", WARN, red),
                             "near": ("The whole goal has failed, but it can get close", WARN, red),
                             "failed": ("Failed: it is no better than a new base", WARN, red)}[o.state]
        bars, x0 = o.state not in ("new", "failed"), left + 12 * s
        tall = 32 + (28 if bars else 0) + (34 if o.near else 0) + (44 if o.risks else 0)
        box = QRectF(left, y + 2 * s, w - 2 * left, tall * s)
        p.setPen(QPen(color if o.state != "new" else TILE_EDGE, 1.2))
        p.setBrush(back)
        p.drawRoundedRect(box, 7 * s, 7 * s)
        self._zone(QRectF(box.left(), box.top(), box.width(), 30 * s), "", "Worth means what it costs on average to craft one that far, at today's prices. It is not an offer from the trade site.")
        self._text(p, QRectF(x0, y + 5 * s, box.width() - 24 * s, 24 * s), lead, 14.5, color, bold=True)
        if bars:
            self._text(p, QRectF(left, y + 5 * s, box.width() - 12 * s, 24 * s), f"worth {self.total(o.now)} now, finished {self.total(o.full)}", 12.5, DIM, RIGHT)
        at = y + 31 * s
        if bars:
            half = f"without {' and '.join(o.without)} it is still worth {o.share:.0%} of a finished one" if o.without else "nothing less than all of it is worth that much"
            for k, (name, chance, tip) in enumerate((("Goal", o.own, "The chance that this very item gets everything you want, without taking a new base."),
                                                     ("Half the value", o.half, "The chance that it becomes something worth about half of a finished one, or more: " + half + "."))):
                x, wide = x0 + k * 262 * s, 262 * s
                self._zone(QRectF(x, at - s, wide, 28 * s), "", tip)
                long = self._long(name, 13) + 10 * s
                self._text(p, QRectF(x, at, long, 24 * s), name, 13, SOFT)
                bar = QRectF(x + long, at + 5 * s, wide - long - 78 * s, 14 * s)
                hue = self._chance(p, bar, chance)
                self._text(p, QRectF(bar.right() + 8 * s, at, 60 * s, 24 * s), crafting.percent(chance), 14, hue, bold=True)
            at += 28 * s
        if o.near:
            chance, share, gone, _ = o.near
            self._chip(p, x0, at, f"Closest it can get: without {' and '.join(gone)}  ·  {crafting.percent(chance)}  ·  {share:.0%} of the value  →", "near",
                       "Click to go for that instead. What is left out stays below, and a click brings it back.", BRIGHT, wide=box.width() - 24 * s, px=13)
            at += 34 * s
        if o.risks:
            self._text(p, QRectF(x0, at + 6 * s, 78 * s, 28 * s), "If you use", 12.5, DIM)
            wide = (box.width() - 24 * s - 74 * s) / len(o.risks)
            for k, risk in enumerate(o.risks):
                x = x0 + 74 * s + k * wide
                self._zone(QRectF(x, at, wide, 40 * s), "", f"{risk.name}: " + (f"afterwards nothing can be changed any more. Then only what is on it now counts, about {self.total(risk.after)}. It can also change the modifiers." if risk.final
                           else f"{crafting.percent(risk.lose)} that something you want goes. On average it is worth {self.total(risk.after)} then, now {self.total(o.now)}."))
                self._picture(p, QRectF(x, at + 6 * s, 28 * s, 28 * s), risk.name)
                self._text(p, QRectF(x + 34 * s, at + 1 * s, wide - 36 * s, 20 * s), "no way back" if risk.final else f"{crafting.percent(risk.lose)} loses a wish", 12.5, WARN if risk.final or risk.lose > .3 else SOFT, bold=True)
                self._text(p, QRectF(x + 34 * s, at + 19 * s, wide - 36 * s, 18 * s), f"worth {self.total(risk.after)}, no more" if risk.final else f"{self.total(o.now)} → {self.total(risk.after)}", 12, DIM)
        return y + (tall + 12) * s

    def _fold(self, p, left, y, w, r, v):
        """The other ways stay folded until somebody asks for them."""
        many = len(r.ways) + len(v.other) + len(r.cheaper)
        if not many:
            return y
        s, using = self.s, self.way != "Cheapest" or self.alt >= 0
        text = ("▴ Fewer details" if self.more else f"▾ Other ways and cheaper wishes ({many})") + (f"  ·  now: {self.way}" if self.way != "Cheapest" else "  ·  now: your own first step" if using else "")
        self._chip(p, left, y, text, "more", "Fewer clicks, keeping this item, other good orbs, and what it costs to want a little less", BRIGHT if using else SOFT, wide=w - 2 * left, px=13)
        return y + 37 * s

    def _switch(self, p, box):
        """Two sheets on each other: several items at a time."""
        s = self.s
        hot = self._zone(box, "several", "Several items at a time: each Alt+C adds one. Click for one at a time." if self.several else "One item at a time. Click to work on several: each Alt+C then adds one.")
        c, color = box.center(), BRIGHT if self.several else TEXT if hot else SOFT
        p.setPen(QPen(color, 1.5 * s))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(QRectF(c.x() - 8 * s, c.y() - 8 * s, 11 * s, 11 * s), 2 * s, 2 * s)
        p.setBrush(PRESSED if self.several else BACK)
        p.drawRoundedRect(QRectF(c.x() - 3 * s, c.y() - 3 * s, 11 * s, 11 * s), 2 * s, 2 * s)

    def _strip(self, p, w):
        """A small tab for each item, when there are several. Returns how much room it takes."""
        jobs, s = [j for j in self.jobs if j.item], self.s
        if not self.several or not jobs or len(jobs) == 1 and self.job.item:
            return 0
        x, y, gap = 12 * s, 9 * s, 5 * s
        first = 52 * s
        wide = min(150 * s, (w - 24 * s - first - gap * len(jobs)) / len(jobs))
        cells = [(None, first)] + [(j, wide) for j in jobs]
        for job, long in cells:
            box = QRectF(x, y, long, 30 * s)
            on = self.all if job is None else job is self.job and not self.all
            tip = "All items: the next step of each, and everything you need for them together" if job is None else f"{job.item.base}, item level {job.item.level}"
            hot = self._zone(box, "all" if job is None else f"job:{self.jobs.index(job)}", tip)
            p.setPen(QPen(LIVE if on or hot else TILE_EDGE, 1.4 if on else 1))
            p.setBrush(HOT if on else TILE)
            p.drawRoundedRect(box, 6 * s, 6 * s)
            if job is None:
                self._text(p, box, "All", 14, BRIGHT if on else SOFT, CENTER, on)
            else:
                self._mark(p, QRectF(x + 3 * s, y + 3 * s, 24 * s, 24 * s), job)
                shut = long > 74 * s
                self._text(p, box.adjusted(30 * s, 0, -20 * s if shut else -3 * s, 0), job.item.base, 12.5, TEXT if on else SOFT)
                if shut:
                    t = QRectF(box.right() - 20 * s, y, 18 * s, 30 * s)
                    self._text(p, t, "×", 14, TEXT if self._zone(t, f"shut:{self.jobs.index(job)}", "Put this item away") else DIM, CENTER)
            x += long + gap
        return 38 * s

    def _mark(self, p, box, job):
        """The state of an item as one small picture: its next step, a tick, or nothing yet."""
        q = job.plan()
        if q and q.done:
            self._sign(p, box, "done", GOOD)
        elif q and q.steps and q.steps[0].items:
            self._picture(p, box, q.steps[0].items[0])
        elif q and q.steps:
            self._sign(p, box, "base", BRIGHT)
        else:
            self._text(p, box, "…" if job.busy else "?", 14, DIM, CENTER)

    def _together(self, p, left, y, w):
        """All items: the next step of each, and one list of what they need."""
        s = self.s
        self._text(p, QRectF(left, y, w - 150 * s, 38 * s), "All items", 19, BRIGHT, bold=True)
        box = QRectF(w - 46 * s, y, 34 * s, 38 * s)
        self._text(p, box, "✕", 17, TEXT if self._zone(box, "close") else SOFT, CENTER)
        self._switch(p, QRectF(w - 80 * s, y, 32 * s, 38 * s))
        y += 44 * s
        needs, total, bases = {}, 0.0, 0.0
        for n, job in enumerate(self.jobs):
            if not job.item:
                continue
            q = job.plan()
            row = QRectF(left, y, w - 2 * left, 52 * s)
            hot = self._zone(row, f"job:{n}", q.steps[0].text if q and q.steps else q.trouble if q and q.trouble else "")
            p.setPen(QPen(LIVE if hot else TILE_EDGE, 1))
            p.setBrush(HOT if hot else TILE)
            p.drawRoundedRect(row, 7 * s, 7 * s)
            small = QRectF(left + 5 * s, y + 5 * s, 42 * s, 42 * s)
            if q and q.steps and not q.done:
                self._step(p, small, q.steps[0])
            else:
                self._mark(p, small, job)
            x = small.right() + 14 * s
            there = len(q.there) + len(q.flux) if q else 0
            self._text(p, QRectF(x, y + 5 * s, 290 * s, 22 * s), job.item.base, 15, TEXT, bold=True)
            step = q.steps[0] if q and q.steps else None
            says = "Finished" if q and q.done else q.trouble if q and q.trouble else step.title if step else "Working it out …" if job.busy else "Say what you want on it"
            self._text(p, QRectF(x, y + 26 * s, 330 * s, 20 * s), says, 12.5, GOOD if q and q.done else WARN if q and q.trouble else SOFT)
            right = QRectF(row.right() - 190 * s, y + 5 * s, 180 * s, 22 * s)
            if job.goals:
                self._text(p, right, f"{there} of {len(job.goals)}", 13, GOOD if there == len(job.goals) else DIM, RIGHT)
            if step and step.chance < .995 and not q.done:
                self._text(p, right.translated(0, 21 * s), f"{crafting.percent(step.chance)}  ·  {self.total(q.total)}", 13, BRIGHT, RIGHT, True)
            elif q and q.total:
                self._text(p, right.translated(0, 21 * s), self.total(q.total), 13, BRIGHT, RIGHT, True)
            y += 58 * s
            if q and not q.done:
                for name, k in q.needs:
                    needs[name] = needs.get(name, 0) + k
                total, bases = total + q.total, bases + q.bases
        if needs or bases:
            cost = dict(needs)
            both = crafting.Plan(needs=sorted(cost.items(), key=lambda n: -(self.worth(n[0]) * n[1])), total=total, bases=bases, base_cost=max((j.plan().base_cost for j in self.jobs if j.plan()), default=0))
            y = self._needs(p, left, y + 4 * s, w, both)
        return y + 70 * s

    def _slots(self, p, right, y):
        """Six dots: what is wished for, what is in the way, what is free."""
        s, it, pool = self.s, self.item, self.pool()
        if not pool:
            return
        most = 1 if it.rarity == "Magic" else 0 if it.rarity == "Normal" else pool.most
        there = self.result.there if self.result else self.adviser.match(it, self.goals)[0]
        flux = self.result.flux if self.result else {}
        x = right - (max(most, 1) * 2 * 15 + 10) * s
        for side in ("prefix", "suffix"):
            mine = [a for a in it.affixes if a.side == side]
            for k in range(max(most, len(mine))):
                a = mine[k] if k < len(mine) else None
                box = QRectF(x, y, 11 * s, 11 * s)
                good = a and (a in there.values() or a in flux.values())
                state = "" if not a else " It is what you want." if good else " It is in the way."
                self._zone(box.adjusted(-2 * s, -4 * s, 2 * s, 4 * s), "", f"Free {side}" if not a else a.text.replace("\n", " / ") + f"  ({side}{', ' + a.kind if a.kind else ''}).{state}")
                p.setPen(QPen(GOOD if good else LIVE if a and a.kind == "fractured" else QColor("#85858e"), 1.3))
                p.setBrush(GOOD if good else QColor("#5f5f68") if a else Qt.BrushStyle.NoBrush)
                p.drawEllipse(box)
                x += 15 * s
            x += 10 * s

    def _hello(self, p, y, w):
        s = self.s
        self._text(p, QRectF(0, y + 12 * s, w, 26 * s), "Point at an item in the game and press", 16, TEXT, CENTER)
        keys, x = ("Alt", "C"), w / 2 - 69 * s
        for k, name in enumerate(keys):
            wide = (66, 50)[k] * s
            box = QRectF(x, y + 50 * s, wide, 46 * s)
            p.setPen(QPen(LIVE, 1.4))
            p.setBrush(TILE)
            p.drawRoundedRect(box, 7 * s, 7 * s)
            self._text(p, box, name, 18, BRIGHT, CENTER, True)
            x += wide + 22 * s
            if k < 1:
                self._text(p, QRectF(x - 22 * s, y + 50 * s, 22 * s, 46 * s), "+", 17, DIM, CENTER)
        return y + 118 * s

    def _offers(self, p, x, y, w):
        """While typing: what the words could mean. A click takes it."""
        s, text = self.s, self.field.text().strip()
        pool = self.pool()
        if not pool:
            found = [b for b in self.facts["affixes"]["bases"] if all(t in b.lower() for t in text.lower().split())][:8]
            rows = [(b, "", "base:" + b) for b in found]
        else:
            last = text.replace(";", ",").split(",")[-1].strip() or text
            rows = [(l.text.replace("+#", "#"), l.side, "add:" + l.key) for _, l in suggestions(last, pool, self.item.level, 8)]
        for name, side, action in rows:
            box = QRectF(x, y, w - 2 * x, 32 * s)
            hot = self._zone(box, action)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(HOT if hot else TILE)
            p.drawRoundedRect(box, 6 * s, 6 * s)
            self._text(p, box.adjusted(12 * s, 0, -80 * s, 0), name, 15, TEXT if hot else SOFT)
            self._text(p, box.adjusted(0, 0, -12 * s, 0), side, 13, DIM, RIGHT)
            y += 35 * s
        if not rows:
            self._text(p, QRectF(x, y, w - 2 * x, 32 * s), "Nothing on this base is called that." if pool else "I don't know a base with that name.", 15, WARN)
            y += 35 * s
        self._text(p, QRectF(x, y, w - 2 * x, 26 * s), "Enter takes all you wrote; a click takes just one." if pool else "", 13, DIM)
        return y + 30 * s

    def _wishes(self, p, left, y, w):
        s, pool = self.s, self.pool()
        x = left
        if not pool:
            box = Words("The adviser knows weapons, armour, jewellery and jewels. This is something else.", font(15 * s), WARN, w - 2 * left)
            box.draw(p, left, y)
            return y + box.height + 60 * s
        if not self.goals and not self.spare:
            self._text(p, QRectF(left, y, w - 2 * left, 24 * s), "Click what you want on it, or write it above:", 14, DIM)
            y += 30 * s
            shown, seen = 0, set()
            if len([a for a in self.item.affixes if a.mod]) > 1:
                x += self._chip(p, x, y, "★ All that is on it", "same", "Use this item as the model: click here, then point at the item you want to change and press Alt+C.", BRIGHT, LIVE) + 7 * s
            order = sorted((l for l in pool.ladders.values() if l.best(self.item.level)), key=lambda l: POPULAR.index(l.texts[0]) if len(l.texts) == 1 and l.texts[0] in POPULAR else 99)
            for lad in order[:14]:
                name = "+ " + crafting.tiny(Goal((lad.key,), 1), pool).rsplit(" T1", 1)[0]
                if name in seen:
                    continue
                seen.add(name)
                wide = self._long(name, 14) + 20 * s
                if x + wide > w - left:
                    x, y = left, y + 33 * s
                    shown += 1
                    if shown > 3:
                        break
                self._chip(p, x, y, name, "add:" + lad.key, lad.text)
                x += wide + 7 * s
            return y + 36 * s
        there, flux = (self.result.there, self.result.flux) if self.result and not self.job.stale else (self.adviser.match(self.item, self.goals)[0], {})
        for i, g in enumerate(self.goals):
            have = i in there or i in flux
            name = crafting.tiny(g, pool)
            t = re.search(r" T(\d+\+?)$", name) if g.ladders(pool)[0].mods else None
            stem, tier = (name[:t.start()], t[1]) if t else (name, "")
            head = ("✓ " if have else "") + stem
            a, b = self._long(head, 14) + 18 * s, (self._long("T" + tier, 14, True) + 14 * s if tier else 0)
            wide = a + b + 24 * s
            if x + wide > w - left:
                x, y = left, y + 33 * s
            edge = GOOD if have else TILE_EDGE
            box = QRectF(x, y, wide, 28 * s)
            p.setPen(QPen(edge, 1))
            p.setBrush(QColor(30, 42, 27) if have else TILE)
            p.drawRoundedRect(box, 6 * s, 6 * s)
            whole, _ = g.label(pool)
            self._zone(QRectF(x, y, a, 28 * s), "", whole + f"  ({g.side(pool)})" + (": it is there." if have else ""))
            self._text(p, QRectF(x + 9 * s, y, a, 28 * s), head, 14, GOOD if have else TEXT)
            if tier:
                t = QRectF(x + a - 4 * s, y + 3 * s, b, 22 * s)
                hot = self._zone(t, f"tier:{i}", f"{whole}. Click for a weaker tier, right-click for a stronger one. Weaker is cheaper.")
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(PRESSED if hot else QColor(70, 16, 25))
                p.drawRoundedRect(t, 5 * s, 5 * s)
                self._text(p, t, "T" + tier, 14, BRIGHT, CENTER, True)
            t = QRectF(x + wide - 23 * s, y, 21 * s, 28 * s)
            self._text(p, t, "×", 15, TEXT if self._zone(t, f"drop:{i}", "Take this wish away") else DIM, CENTER)
            x += wide + 7 * s
        if len(self.goals) > 1:
            if x + 50 * s > w - left:
                x, y = left, y + 33 * s
            self._chip(p, x, y, "clear", "clear", "Take all wishes away", DIM, QColor(0, 0, 0, 0), px=13)
            x += 58 * s
        for k, g in enumerate(self.spare):          # left out, but at hand
            name = "+ " + crafting.tiny(g, pool)
            wide = self._long(name, 13) + 18 * s
            if x + wide > w - left:
                x, y = left, y + 33 * s
            self._chip(p, x, y, name, f"back:{k}", g.label(pool)[0] + ": left out. Click to want it.", DIM, QColor(60, 24, 30), px=13)
            x += wide + 7 * s
        return y + 38 * s

    def _ways(self, p, left, y, w, r):
        """The ways to go about it, side by side."""
        if not r.ways:
            return y
        s, cells = self.s, [("Cheapest", r), *r.ways]
        if self.way not in [c[0] for c in cells]:
            self.way = "Cheapest"
        wide = (w - 2 * left - 8 * s * (len(cells) - 1)) / len(cells)
        about = {"Cheapest": "Costs least on average", "Fewer clicks": "Dearer orbs, less work", "Keep this item": "Does not give this very item up unless it has to"}
        for k, (name, q) in enumerate(cells):
            box, on = QRectF(left + k * (wide + 8 * s), y, wide, 44 * s), name == self.way
            hot = self._zone(box, "way:" + name, f"{about[name]}: about {self.total(q.total)} and {q.clicks:,.0f} uses." + (f" This item gets there {crafting.percent(q.own)} of the time." if self.item.rarity != "Normal" else ""))
            p.setPen(QPen(LIVE if on or hot else TILE_EDGE, 1.5 if on else 1))
            p.setBrush(HOT if on else TILE)
            p.drawRoundedRect(box, 7 * s, 7 * s)
            self._text(p, QRectF(box.x(), y + 4 * s, wide, 19 * s), name, 14, BRIGHT if on else SOFT, CENTER, on)
            self._text(p, QRectF(box.x(), y + 22 * s, wide, 18 * s), f"{self.total(q.total)}  ·  {q.clicks:,.0f} uses", 12, TEXT if on else DIM, CENTER)
        return y + 54 * s

    def _others(self, p, left, y, w, r):
        """Other good things to do now, with what they cost more."""
        if not r.other:
            return y
        s, x = self.s, left
        self._text(p, QRectF(x, y, 80 * s, 34 * s), "Also good", 13, DIM)
        x += self._long("Also good", 13) + 10 * s
        cells = [(k, more, steps[0]) for k, (more, steps) in enumerate(r.other)]
        if 0 <= self.alt < len(r.other):
            cells = [(-1, 0, r.steps[0])] + [c for c in cells if c[0] != self.alt]
        for k, more, step in cells:
            text = "best" if k < 0 else f"+{self.total(more)}" if more >= .5 else "as good"
            wide = 40 * s + self._long(text, 12.5) + 12 * s
            if x + wide > w - left:
                break
            box = QRectF(x, y, wide, 34 * s)
            hot = self._zone(box, f"or:{k}", f"{step.title}" + (" with " + " and ".join(step.items[1:]) if step.items[1:] else "") + f". {step.text}")
            p.setPen(QPen(LIVE if hot else TILE_EDGE, 1))
            p.setBrush(TILE)
            p.drawRoundedRect(box, 7 * s, 7 * s)
            small = QRectF(x + 5 * s, y + 2 * s, 30 * s, 30 * s)
            self._picture(p, small, step.items[0] if step.items else "")
            rank = self._rank(step.items[0]) if step.items else ""
            if rank:
                self._badge(p, x + 2 * s, y + 2 * s, rank, BRIGHT, 40 * s)
            if step.items[1:]:
                p.setPen(QPen(LIVE, 1.2))
                p.setBrush(QColor(16, 16, 19))
                p.drawEllipse(QRectF(x + 22 * s, y + 17 * s, 16 * s, 16 * s))
                self._picture(p, QRectF(x + 23.5 * s, y + 18.5 * s, 13 * s, 13 * s), step.items[1])
            self._text(p, QRectF(x + 40 * s, y, wide - 42 * s, 34 * s), text, 12.5, GOOD if k < 0 or more < .5 else SOFT)
            x += wide + 7 * s
        return y + 42 * s

    def _now(self, p, left, y, w, step):
        """The next step, large."""
        s = self.s
        big = QRectF(left, y + 4 * s, 104 * s, 104 * s)
        self._zone(big, "copy:" + step.items[0] if step.items else "", step.text)
        self._step(p, big, step, LIVE)
        x = big.right() + 18 * s
        wide = w - left - x
        self._text(p, QRectF(x, y + 2 * s, wide, 26 * s), step.title, 18, TEXT, bold=True)
        line = y + 30 * s
        if step.items[1:]:
            self._text(p, QRectF(x, line, wide, 20 * s), "with " + " and ".join(step.items[1:]), 13.5, BRIGHT)
            line += 21 * s
        if step.want:
            self._text(p, QRectF(x, line, wide, 20 * s), " or ".join(step.want), 14, GOOD)
            line += 23 * s
        if step.chance < .995:
            bar = QRectF(x, line + 4 * s, min(wide - 90 * s, 210 * s), 10 * s)
            color = self._chance(p, bar, step.chance)
            self._text(p, QRectF(bar.right() + 10 * s, line - 2 * s, 90 * s, 22 * s), crafting.percent(step.chance), 16, color, bold=True)
            line += 25 * s
        else:
            self._text(p, QRectF(x, line, wide, 20 * s), {"reveal": "Pick the best of three", "reforge": "", "restart": "Cheaper than mending this one"}.get(step.kind, "Certain" if step.want or step.kind in ("flux", "essence", "swap") else "Any result is fine"), 14, DIM)
            line += 23 * s
        if step.miss:
            self._text(p, QRectF(x, line, 70 * s, 26 * s), "Missed?", 13.5, DIM)
            self._miss(p, QRectF(x + 62 * s, line, 26 * s, 26 * s), step, True)
            line += 26 * s
        self._zone(QRectF(x, y, wide, line - y), "", step.text)
        return max(y + 116 * s, line + 8 * s)

    def _miss(self, p, box, step, words=False):
        """What to do after a miss, as a small picture."""
        s = self.s
        text = {"again": "same again", "base": "new base"}.get(step.miss) or " + ".join(step.miss_items[:2])
        if step.miss == "then":
            self._picture(p, box, step.miss_items[0] if step.miss_items else "")
        else:
            self._sign(p, box.adjusted(-3 * s, -3 * s, 3 * s, 3 * s), step.miss, WARN if step.miss == "base" else SOFT)
        if words:
            self._text(p, QRectF(box.right() + 7 * s, box.y(), 330 * s, box.height()), text, 13.5, SOFT)

    def _after(self, p, left, y, w, rest, missed):
        """The rest of the way: tiles with arrows, the end last. Two of them when it can go wrong."""
        s = self.s
        if not rest and not missed:
            return y
        if missed:
            x = left
            for name, bad in (("If it hits", False), ("If it misses", True)):
                on = self.branch == bad
                wide = self._long(name, 13, True) + 18 * s
                hot = self._zone(QRectF(x, y, wide, 24 * s), f"branch:{int(bad)}", "What comes after a hit" if not bad else "What comes after a miss")
                self._text(p, QRectF(x, y, wide, 22 * s), name, 13, (WARN if bad else GOOD) if on else TEXT if hot else DIM, bold=True)
                if on:
                    p.setPen(QPen(WARN if bad else GOOD, 2 * s))
                    p.drawLine(QPointF(x, y + 23 * s), QPointF(x + wide - 18 * s, y + 23 * s))
                x += wide
            y += 32 * s
            rest = missed if self.branch else rest
        else:
            y = self._head(p, left, y, w, "THEN")
        side, gap, x = 62 * s, 24 * s, left
        cells = [*rest, None]
        for k, step in enumerate(cells):
            if x + side > w - left + 1:
                x, y = left, y + side + 42 * s
            if k:
                p.setPen(QPen(DIM, 1.6 * s, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                m = QPointF(x - gap / 2 + 4 * s, y + side / 2)
                if x > left:
                    p.drawLine(m + QPointF(-8 * s, 0), m)
                    p.drawLine(m + QPointF(-4 * s, -4 * s), m)
                    p.drawLine(m + QPointF(-4 * s, 4 * s), m)
            box = QRectF(x, y, side, side)
            under = QRectF(x - 11 * s, y + side + 2 * s, side + 22 * s, 17 * s)
            if step is None:
                if rest and rest[-1].kind == "restart":
                    break
                self._zone(box, "", "Then it is finished.")
                p.setPen(QPen(GOOD, 1.4))
                p.setBrush(QColor(30, 42, 27))
                p.drawEllipse(box.adjusted(8 * s, 8 * s, -8 * s, -8 * s))
                self._sign(p, box.adjusted(8 * s, 8 * s, -8 * s, -8 * s), "done", GOOD)
            else:
                hot = self._zone(box, "copy:" + step.items[0] if step.items else "", f"{step.title}. {step.text}")
                self._step(p, box, step, LIVE if hot else None)
                sure = step.chance > .995
                self._text(p, under, "sure" if sure and step.want else "any" if sure else crafting.percent(step.chance), 12.5, GOOD if sure or step.chance > .5 else BRIGHT if step.chance > .12 else WARN, CENTER, True)
                self._text(p, under.translated(0, 15 * s), step.want[0].rsplit(" T", 1)[0] + (f" +{len(step.want) - 1}" if len(step.want) > 1 else "") if step.want else "", 11, DIM, CENTER)
            x += side + gap
        return y + side + 42 * s

    def _needs(self, p, left, y, w, r):
        """Everything it takes on average, like a stash tab."""
        s = self.s
        rows = [(n, k) for n, k in r.needs if k >= .05]
        if r.bases >= .05:
            rows.insert(0, ("", r.bases))
        fit = 9 * self.rows
        rows, more = (rows, []) if len(rows) <= fit else (rows[:fit - 1], rows[fit - 1:])
        if not rows:
            return y
        y = self._head(p, left, y, w, "YOU NEED, ON AVERAGE", "")
        self._text(p, QRectF(left, y - 25 * s, w - 2 * left, 22 * s), "about " + self.total(r.total), 16, BRIGHT, RIGHT, True)
        side, x = 54 * s, left
        step = side + 13 * s
        for name, k in rows:
            if x + side > w - left + 1:
                x, y = left, y + side + 25 * s
            box = QRectF(x, y, side, side)
            if name:
                cost = self.price(name, k)
                hot = self._zone(box, "copy:" + name, f"{name}: about {amount(k)}" + (f", {cost} together" if cost else "") + (f" ({self.price(name)} each)" if cost and k > 1.5 else "") + ". Click copies the name.")
                self._tile(p, box, (name,), amount(k), LIVE if hot else None)
                self._text(p, QRectF(x - 6 * s, y + side + 1 * s, side + 12 * s, 17 * s), cost or "?", 12, SOFT, CENTER)
            else:
                which = f"New white {self.item.base}, item level {self.item.level} or more" if not self.all else "New white bases"
                hot = self._zone(box, "base", f"{which}: about {amount(k)}. I count {self.total(r.base_cost)} for each; click to change that.")
                p.setPen(QPen(LIVE if hot else TILE_EDGE, 1))
                p.setBrush(TILE)
                p.drawRoundedRect(box, 7 * s, 7 * s)
                self._sign(p, box.adjusted(8 * s, 4 * s, -8 * s, -12 * s), "base", TEXT)
                self._badge(p, x + 3 * s, box.bottom() - side * .30, amount(k), TEXT, side)
                self._text(p, QRectF(x - 6 * s, y + side + 1 * s, side + 12 * s, 17 * s), "bases", 12, SOFT, CENTER)
            x += step
        if more:                                        # the small rest, when the screen is low
            box = QRectF(x, y, side, side)
            self._zone(box, "", "Also: " + ", ".join(f"{amount(k)} × {n}" for n, k in more))
            self._text(p, box, f"+{len(more)}", 16, DIM, CENTER, True)
        return y + side + 26 * s

    SUMS = (5, 10, 25, 50, 100, 250)

    def _budget(self, p, left, y, w, r):
        """What the player can spend, and the best versions of the item that this is enough for."""
        if not self.budget and r.total < self.SUMS[0] * self.divine():
            return y
        s = self.s
        y = self._head(p, left, y, w, "MY BUDGET", "" if self.budget in (0, *self.SUMS) else f"{self.budget:g} div")
        x, sums = left, (*self.SUMS, 0)
        wide = (w - 2 * left - 6 * s * (len(sums) - 1)) / len(sums)
        for n in sums:
            on = n == self.budget
            self._chip(p, x, y, f"{n} div" if n else "any", f"spend:{n}", f"I look for what {n} div are enough for, on average. You can also write a sum above, such as 60 div." if n else "Money does not matter.",
                       BRIGHT if on else SOFT, LIVE if on else None, wide=wide, px=13)
            x += wide + 6 * s
        y += 35 * s
        if not self.budget:
            return y
        limit = r.budget or self.budget * self.divine()
        if r.total <= limit:
            self._text(p, QRectF(left, y, w - 2 * left, 22 * s), f"It fits: about {self.total(r.total)} on average. Bad luck can cost more.", 13, GOOD)
            return y + 26 * s
        fits = [o for o in r.within if o[0] <= limit]
        text = f"For {self.budget:g} div you can get, on average:" if fits else f"Nothing close to it fits {self.budget:g} div. The least is:" if r.looked and r.within else "" if r.looked else f"Looking for what {self.budget:g} div are enough for …"
        if text:
            self._text(p, QRectF(left, y, w - 2 * left, 22 * s), text, 13, SOFT if fits or not r.looked else WARN)
            y += 25 * s
        for k, (cost, _, differs) in enumerate(r.within[:3]):
            says = differs[:1].upper() + differs[1:]
            box = QRectF(left, y, w - 2 * left, 30 * s)
            hot = self._zone(box, f"within:{k}", f"{says}: about {self.total(cost)} instead of {self.total(r.total)}. Click to go for that; what is left out stays above to be taken back.")
            p.setPen(QPen(LIVE if hot else BLOOD if not k else TILE_EDGE, 1))
            p.setBrush(HOT if hot else TILE)
            p.drawRoundedRect(box, 6 * s, 6 * s)
            self._text(p, box.adjusted(10 * s, 0, -96 * s, 0), says, 13, BRIGHT if not k else TEXT)
            self._text(p, box.adjusted(0, 0, -10 * s, 0), self.total(cost), 13.5, GOOD if cost <= limit else WARN, RIGHT, True)
            y += 35 * s
        return y

    def _less(self, p, left, y, w, r):
        if not r.cheaper:
            return y
        s = self.s
        y = self._head(p, left, y, w, "CHEAPER")
        x = left
        for k, (what, cost, _) in enumerate(r.cheaper):
            text = f"{what[:1].upper()}{what[1:]}  →  {self.total(cost)}"
            wide = min(self._long(text, 13) + 20 * s, w - 2 * left)
            if x + wide > w - left:
                x, y = left, y + 32 * s
            self._chip(p, x, y, text, f"less:{k}", f"{what[:1].upper()}{what[1:]}: about {self.total(cost)} instead of {self.total(r.total)}. Click to do that.", SOFT, wide=wide, px=13)
            x += wide + 7 * s
        return y + 34 * s

    # ---------- what the player does ----------
    def _typed(self, _):
        self.fit()

    def _enter(self):
        text = self.field.text().strip()
        if not text:
            return
        pool = self.pool()
        if not pool:
            z = next((z for z in self.zones if z[1].startswith("base:")), None)
            if z:
                self._do(z[1])
            return
        if (sum_ := budget_of(text, self.divine())) is not None:
            self.field.clear()
            self._do(f"spend:{sum_:g}")
            return
        goals, lost = wish(text, pool, self.item.level)
        if goals:
            self._take(goals)
        self.field.blockSignals(True)
        self.field.setText(", ".join(lost))
        self.field.blockSignals(False)
        if lost:
            self.tell("I did not understand: " + ", ".join(lost), True)
        elif not goals:
            self.tell("Nothing new in that.", True)
        self.fit()
        if goals:
            self.asked.emit()

    def _take(self, goals):
        """Adds wishes; the same modifier wished again only changes its strength."""
        for g in goals:
            old = next((o for o in self.goals if o.keys == g.keys), None) if len(g.keys) == 1 else None
            if old:
                old.tier, old.least = g.tier, g.least
            else:
                self.goals.append(g)
            self.spare = [x for x in self.spare if x.keys != g.keys]
        self.goals = settled(self.goals)
        self.result = None

    def _do(self, action, back=False):
        what, _, rest = action.partition(":")
        pool = self.pool()
        if what == "close":
            self.close()
        elif what == "several":
            self.set_several(not self.several)
            self.several_changed.emit(self.several)
            self.tell("Point at the next item and press Alt+C to add it." if self.several else "One item at a time.")
            self.fit()
            self.chosen.emit()
        elif what in ("all", "job"):
            self.all = what == "all"
            if what == "job":
                self.job = self.jobs[int(rest)]
            self.field.clear()
            self.fit()
            self.chosen.emit()
        elif what == "shut":
            self.remove(self.jobs[int(rest)])
            self.fit()
            self.chosen.emit()
        elif what == "more":
            self.more = not self.more
            self.more_changed.emit(self.more)
            self.fit()
        elif what == "picture":
            self.picture.emit()
        elif what == "copy":
            self.copied.emit(rest)
            self.tell(f"Copied: {rest}")
        elif what == "base" and rest:
            self.field.clear()
            self.named.emit(rest)
        elif what == "base":
            self.base_price.emit()
        elif what == "add":
            lad = pool.ladders[rest]
            words = self.field.text()
            goals = []
            if words.strip():
                goals = [goal_from_words(lad, words.replace(";", ",").split(",")[-1], 0, self.item.level)]
            self._take(goals or [Goal((rest,), usual_tier(lad, self.item.level), 0, "")])
            self.field.blockSignals(True)
            self.field.setText(", ".join(x.strip() for x in words.replace(";", ",").split(",")[:-1]))
            self.field.blockSignals(False)
            self.fit()
            self.asked.emit()
        elif what == "drop":
            self.spare = [self.goals.pop(int(rest))] + self.spare[:7]
            self.result = None
            self.fit()
            self.asked.emit()
        elif what == "tier":
            g = self.goals[int(rest)]
            lad = g.ladders(pool)[0]
            low = min((m.tier for m in lad.mods if m.level <= self.item.level), default=1)
            most = max(len(lad.mods), low)
            g.tier = most if back and g.tier <= low else g.tier - 1 if back else low if g.tier >= most else g.tier + 1
            g.least = 0
            self.result = None
            self.fit()
            self.asked.emit()
        elif what == "back":
            self._take([self.spare.pop(int(rest))])
            self.fit()
            self.asked.emit()
        elif what in ("way", "or", "branch"):
            if what == "way":
                self.way, self.alt = rest, -1
            elif what == "or":
                self.alt = int(rest)
            self.branch = what == "branch" and rest == "1"
            self.fit()
        elif what in ("clear", "same"):
            self.goals, self.spare = main_ones(goals_from_item(self.item, pool)[0], pool) if what == "same" else ([], [])
            self.result = None
            if what == "same":
                self.tell("Now point at the item you want to change and press Alt+C.")
            self.fit()
            self.asked.emit()
        elif what == "spend":
            self.budget = float(rest)
            self.fit()
            self.spend.emit(self.budget)
        elif what == "within":
            keep = self.result.within[int(rest)][1]
            self.spare = [g for g in self.goals if not any(g.keys == k.keys for k in keep)] + self.spare[:6]
            self.goals, self.result = list(keep), None
            self.fit()
            self.asked.emit()
        elif what == "near":
            keep = self.result.odds.near[3]
            self.spare = [g for g in self.goals if g not in keep] + self.spare[:6]
            self.goals, self.result = list(keep), None
            self.fit()
            self.asked.emit()
        elif what == "less":
            self.goals = list(self.result.cheaper[int(rest)][2])
            self.result = None
            self.fit()
            self.asked.emit()

    def _escape(self):
        if self.field.text():
            self.field.clear()
        else:
            self.close()


    def dragEnterEvent(self, e):
        if e.mimeData().hasImage() or e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        data = e.mimeData()
        image = data.imageData() if data.hasImage() else QImage(next((u.toLocalFile() for u in data.urls() if u.isLocalFile()), ""))
        image = image.toImage() if isinstance(image, QPixmap) else image if isinstance(image, QImage) else QImage()
        if image.isNull():
            self.tell("That is not a picture I can open.", True)
        else:
            self.dropped.emit(image)


class ItemFrame(Glass):
    """The frame on the item itself, with the next step on its corner, and above it whether this item has failed or what
    it is still good for. For a few seconds after each look it says the next step in words too. Clicks go through it to
    the game."""
    PAD, SIDE = 74, 190         # room around the item for the corner and the words

    def __init__(self, icons):
        super().__init__(False)
        self.icons, self.s, self.item, self.step, self.state, self.quiet, self.faint = icons, 1.0, QRectF(), None, "", False, False
        self.words, self.room, self.verdict, self.waits = "", (0, 1e9), ("", 0), False
        self.fade = QTimer(self, singleShot=True, interval=7000)
        self.fade.timeout.connect(lambda: self.speak(""))

    def put(self, box, s, area=None):
        """box: the item's place on the screen. area: the game, where the words have to stay."""
        x, y, w, h = box
        self.s, pad, side = s, self.PAD * s, self.SIDE * s
        self.place(x - side, y - pad, w + 2 * side, h + 2 * pad)
        self.item = QRectF(side, pad, w, h)
        self.room = (area[0] - x + side, area[0] + area[2] - x + side) if area else (0, w + 2 * side)
        self.update()

    def tell(self, plan, goals=()):
        """What the corner shows: the next step, a tick when it is finished. While a new one is worked out the one before
        stays, only the verdict makes room for the news."""
        self.waits = not plan and bool(goals)
        if self.waits and self.state:
            self.speak("Checking …")
            return
        self.state = "" if not plan else "done" if plan.done else "stuck" if plan.trouble else "go"
        self.step = plan.steps[0] if plan and plan.steps else None
        self.verdict = ("", 0) if self.state == "done" else crafting.verdict(plan)
        lost = plan and plan.odds and plan.odds.state == "failed"          # then the verdict says all there is to say
        self.speak("What do you want on it?" if not goals else "" if lost else "" if not plan else "Finished" if plan.done else "Change what you want" if plan.trouble
                   else "Take a new base" if self.step.kind == "restart" else "Use " + self.step.items[0] if self.step.items else self.step.title)

    def speak(self, words):
        """The words under the item go by themselves, once they could be read."""
        self.words = words
        self.fade.stop()
        self.update()

    def hush(self, quiet, faint=False):
        """quiet: the mouse is on it, and the game's own item box opens above; the verdict then stands below the item.
        faint: another item is open, or something lies over this one."""
        if (quiet, faint) != (self.quiet, self.faint):
            self.quiet, self.faint = quiet, faint
            self.update()

    def _tag(self, p, box, bottom, words, px, color, edge):
        """A line of words above the item."""
        s, f = self.s, font(px * self.s, True)
        wide = QFontMetricsF(f).horizontalAdvance(words) + 20 * s
        tag = QRectF(min(max(box.center().x() - wide / 2, self.room[0] + 4 * s), self.room[1] - wide - 4 * s), bottom - 25 * s, wide, 25 * s)
        p.setPen(QPen(edge, 1.3))
        p.setBrush(QColor(12, 12, 14, 246))
        p.drawRoundedRect(tag, 6 * s, 6 * s)
        p.setFont(f)
        p.setPen(color)
        p.drawText(tag, CENTER, words)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        s, box = self.s, self.item
        says, how = self.verdict
        failed = how < 0 and says.startswith("Failed")
        color = WARN if failed else {"done": GOOD, "stuck": WARN}.get(self.state, LIVE)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for wide, strong in ((9, 38), (5, 80), (2.4, 255)) if not self.faint else ((1.8, 190),):         # a soft light around a clear line
            c = QColor(color)
            c.setAlpha(strong)
            p.setPen(QPen(c, wide * s))
            p.drawRoundedRect(box.adjusted(-1, -1, 1, 1), 4 * s, 4 * s)
        if self.quiet and not self.faint and (says or self.waits):
            self._tag(p, box, box.bottom() + 34 * s, "Checking …" if self.waits else says, 13, TEXT if self.waits else WARN if how < 0 else GOOD if how else BRIGHT, color)
        if not self.quiet and not self.faint:
            top = box.top() - 9 * s
            if says and not self.waits:         # stays as long as the frame does
                self._tag(p, box, top, says, 13, WARN if how < 0 else GOOD if how else BRIGHT, color)
                top -= 28 * s
            if self.words:
                self._tag(p, box, top, self.words, 14, TEXT, color)
                if not self.fade.isActive():
                    self.fade.start()
            p.setBrush(Qt.BrushStyle.NoBrush)
        if self.quiet or not self.state or self.state == "stuck":
            return
        r = 21 * s
        at = QRectF(box.right() - r, box.bottom() - r, 2 * r, 2 * r)
        p.setPen(QPen(color, 2 * s))
        p.setBrush(QColor(12, 12, 14, 246))
        p.drawEllipse(at)
        step = self.step
        if self.state == "done" or not step or not step.items:
            kind = "done" if self.state == "done" else {"restart": "base", "reveal": "well", "reforge": "bench"}.get(step.kind if step else "", "base")
            CraftWindow._sign(self, p, at, kind, color)
        else:
            pm = self.icons.get(step.items[0])
            if not pm.isNull():
                p.drawPixmap(at.adjusted(5 * s, 5 * s, -5 * s, -5 * s), pm, QRectF(pm.rect()))
            if step.chance < .995:
                f = font(13 * s, True)
                text = crafting.percent(step.chance)
                wide = QFontMetricsF(f).horizontalAdvance(text) + 10 * s
                tag = QRectF(at.left() - wide + 6 * s, at.center().y() - 1 * s, wide, 18 * s)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(8, 8, 10, 238))
                p.drawRoundedRect(tag, 5 * s, 5 * s)
                p.setPen(GOOD if step.chance > .5 else BRIGHT if step.chance > .12 else WARN)
                p.setFont(f)
                p.drawText(tag, CENTER, text)
