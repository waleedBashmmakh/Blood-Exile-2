"""How many tries at the temple there are.

The Temple Console tells it: the counter under its large button is the stock of Energised Crystals, and the button itself
tells whether a run is paid for already. Six crystals are paid when the old temple is closed, not when the new one is
entered. In maps nothing on the screen tells the number, but on the game's own map the golden triangle of a Vaal Beacon
turns grey the moment its crystal is taken.
"""
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image

import reader

PER_RUN = 6
# where the counter is and how large its digits are, in parts of the picture's height
LEFT, RIGHT, TOP, SIZE = -0.035, 0.075, 0.950, 0.01635      # left and right of the middle
SURE, MAYBE = 0.82, 0.78                                    # all digits together, and each of them


@lru_cache(maxsize=1)
def _marks():
    with np.load(Path(__file__).parent / "data" / "marks.npz") as z:
        return z["beacon"], z["plaque"].astype(np.float32)


# ---------- the console ----------
def read(g):
    """g: grey picture of the whole game. Returns (crystals, limit), or None if no counter shows."""
    h, w = g.shape
    px = round(SIZE * h, 2)
    advances = reader._bank(px)[4]
    top, around = round(TOP * h), range(-round(h / 480), round(h / 480) + 1)
    found = []
    for x in range(round(w / 2 + LEFT * h), round(w / 2 + RIGHT * h)):
        score, digit, at, _ = reader._best_at(g, x, top, px, (0,), around)
        if digit is not None and score >= MAYBE:
            found.append((score, digit, at))
    row = []
    for score, digit, at in sorted(found, reverse=True):        # the clearest digit wins its place
        # the game sets what follows a 1 closer than anything else
        if all(abs(at - x) > (0.24 if (digit if at < x else d) == 1 else 0.36) * px for _, d, x in row):
            row.append((score, digit, at))
    row.sort(key=lambda d: d[2])
    # digits of one number stand close together; the stroke between the two numbers leaves a gap
    parts = [""]
    for i, (_, digit, at) in enumerate(row):
        if i:
            gap = at - row[i - 1][2] - advances[row[i - 1][1]]
            if gap > 0.9 * px:
                return None
            if gap > 0.12 * px:
                parts.append("")
        parts[-1] += str(digit)
    if not row or np.mean([r[0] for r in row]) < SURE:
        return None
    if len(parts) == 1:                 # a 1 before the stroke can close the gap: what are the two numbers?
        parts = [(parts[0][:k], parts[0][k:]) for k in (1, 2) if _fits(parts[0][:k], parts[0][k:])]
        parts = parts[0] if len(parts) == 1 else ()
    return tuple(map(int, parts)) if len(parts) == 2 and _fits(*parts) else None


def _fits(count, limit):
    return all(1 <= len(p) <= 2 and str(int(p)) == p for p in (count, limit)) and int(limit) % PER_RUN == 0 and int(count) <= int(limit) <= 60 and limit != "0"


def paid(rgb):
    """rgb: picture of the whole game with the console open. Whether a run is paid for and waits: True while the large
    button says Place a Room, or Run Temple in orange; False when it is grey or red (that run was used, or there is none);
    None when something covers it."""
    h, w = rgb.shape[:2]
    s, mid = reader.scale_for(h), w / 2
    strip = rgb[round(h - 168 * s):round(h - 154 * s), round(mid - 170 * s):round(mid + 170 * s)]         # above the words
    r, g, b = np.median(strip.reshape(-1, 3), axis=0).astype(float)
    if r - b > 40 and g - b > 14:
        return True
    if r - b > 14 and g - b < 6:
        return False
    words = rgb[round(h - 148 * s):round(h - 123 * s)].astype(np.int16)
    gold = (words[..., 0] - words[..., 2] > 50) & (words[..., 0] > 130)
    off = np.abs(np.arange(w) - mid) / s
    if gold[:, off < 105].mean() < 0.12 or r > 60:
        return None
    return bool(gold[:, (off > 113) & (off < 130)].mean() > 0.12)       # Place a Room is wider than Run Temple


class Console:
    """Follows the console while it is open; what it says counts when it was read twice in a row. The number and the
    button are taken each for itself: a button that glows under the mouse must not keep the number from being read."""

    def __init__(self):
        self.now = self.maybe = None        # the number that counts, and the last one read
        self.paid = self.perhaps = None     # the same for the button

    def look(self, counter, is_paid):
        """counter: what read() returned, is_paid: what paid() returned. (crystals, limit, paid) when that is news, else None.
        paid is None as long as the button was not seen twice with this number."""
        news = bool(counter) and counter == self.maybe and counter != self.now
        self.maybe = counter
        if news:
            self.now, self.paid = counter, None         # another number: a run may have been paid with it
        if is_paid is not None:
            if is_paid == self.perhaps and is_paid != self.paid and self.now and counter == self.now:
                self.paid, news = is_paid, True
            self.perhaps = is_paid
        return (*self.now, self.paid) if news else None


# ---------- the game's own map ----------
ICON = 22 / 0.9                 # how large it draws an icon, in the units of reader.py
CORNER, WHOLE = (211.1, 210), 775.6                     # where the player stands: on the small map, from the right and from the top; on the large one, from the top
REACH = {"corner": 80, "whole": 150}                    # how far from there a beacon is that can be used
VIEW = {"corner": 196, "whole": 290}                    # how far a beacon is followed: the whole small map
EDGE = 160                      # one that is off the small map stays drawn at its edge, 170 from the player
THERE = 0.80                    # a real icon has more than 0.81, anything else on the map less than 0.80
GOLD = 0.84                     # sparks and other golden signs come near a golden one, which has more than 0.85
ENOUGH = 0.9                    # the scale of a 1440 screen shows an icon well enough; a larger picture only takes longer
SURE_OF = 0.88                  # above this one look is enough, below two have to agree


def _smooth(n):
    """The next size that a Fourier transform is quick with."""
    while True:
        m = n
        for k in (2, 3, 5):
            while m % k == 0:
                m //= k
        if m == 1:
            return n
        n += 1


@lru_cache(maxsize=8)
def _icons(size, tall, wide):
    """What to look for in a picture of tall x wide: (the pixels of an icon that count, the transform of them, and those
    of the icon with its crystal and without, each less its mean)."""
    icons = [np.asarray(Image.fromarray(a).resize((size, size), Image.LANCZOS), np.float32) for a in _marks()[0]]
    mask = np.logical_and.reduce([a[..., 3] > 190 for a in icons]).astype(np.float32)
    out = []
    for a in icons:
        t = (a[..., :3] - (a[..., :3] * mask[..., None]).sum() / (3 * mask.sum())) * mask[..., None]
        out.append(np.conj(np.fft.rfft2(t / np.sqrt((t * t).sum()), (tall, wide), axes=(0, 1))))
    return mask, np.conj(np.fft.rfft2(mask, (tall, wide))), out


def _golden(p, mask):
    """Whether the triangle still shines: its red against its blue, measured by how lively the whole icon is. So a pale or
    dark picture, as from a screen with HDR, tells the same."""
    on = p[mask > 0]
    return bool((on[:, 0] - on[:, 2]).mean() > .54 * on.mean(axis=1).std())


def beacons(part, s):
    """part: a piece of the game's picture. [(score, whether the crystal is still there, x, y)] of the beacons on it."""
    if s > 1.15 * ENOUGH:
        tall, wide = part.shape[:2]
        size = max(1, round(wide * ENOUGH / s)), max(1, round(tall * ENOUGH / s))
        small = np.asarray(Image.fromarray(part).resize(size, Image.BOX))
        return [(score, full, x * wide / size[0], y * tall / size[1]) for score, full, x, y in beacons(small, ENOUGH)]
    part, size = part.astype(np.float32), max(8, round(ICON * s))
    if min(part.shape[:2]) <= size:
        return []
    shape = _smooth(part.shape[0] + size), _smooth(part.shape[1] + size)
    tall, wide = part.shape[0] - size + 1, part.shape[1] - size + 1
    mask, m, icons = _icons(size, *shape)
    n = 3 * mask.sum()

    def back(f):
        return np.fft.irfft2(f, shape)[:tall, :wide]
    f = np.fft.rfft2(part, shape, axes=(0, 1))
    total = back(f.sum(axis=2) * m)
    spread = back(np.fft.rfft2((part * part).sum(axis=2), shape) * m) - total * total / n
    best = np.maximum(*(back((f * t).sum(axis=2)) for t in icons)) / np.sqrt(np.maximum(spread, 25 * n))
    found = []
    while len(found) < 6:
        y, x = np.unravel_index(int(best.argmax()), best.shape)
        if best[y, x] < THERE:
            break
        p = part[y:y + size, x:x + size]
        found.append((float(best[y, x]), _golden(p, mask), x + size / 2, y + size / 2))
        best[max(0, y - size // 2):y + size // 2 + 1, max(0, x - size // 2):x + size // 2 + 1] = -1
    return found


class _Seen:
    """One beacon on the map: where it is beside the player, and what is known of it."""

    def __init__(self, full, x, y, now, weight):
        self.full, self.x, self.y, self.when = full, x, y, now
        self.gold, self.grey = (weight, 0) if full else (0, weight)     # what speaks for it having its crystal, and for that being taken
        self.reach = np.inf                 # how far the player was from it when it was golden for the last time
        self.since = 0.0                    # and how long before the first grey look that was
        self.missed = 0

    def sure(self):
        """One doubtful grey look can be anything."""
        return self.full or self.grey > 1


class Beacons:
    """Follows the beacons on the game's map: one that was golden beside the player and turns grey means one crystal more.
    The player goes on running and looks are rare on a slow PC, so each is followed over the whole map: the game never
    takes the icon of a beacon away, it stays at the edge. So a golden one that is gone while a grey one came is the same."""
    KEEP = 10                   # seconds without a sight of it until a beacon is forgotten

    def __init__(self):
        self.seen, self.where, self.when = [], None, None

    def busy(self, now):
        """Whether a beacon can be used just now, so that looking often matters."""
        return any(b.full and b.reach <= REACH["corner"] and now - b.when < 3 for b in self.seen)

    def look(self, grab, w, h, now):
        """grab(x, y, wide, tall): that piece of the game's picture, or None. Returns how many crystals were won."""
        s = reader.scale_for(h)
        for where, (cx, cy) in (("corner", (w - CORNER[0] * s, CORNER[1] * s)), ("whole", (w / 2, WHOLE * s))):
            r = VIEW[where] if where == "corner" or where == self.where else REACH[where]       # the large map costs more to search
            half = round((r + ICON / 2) * s)
            left, top = max(0, round(cx) - half), max(0, round(cy) - half)
            part = grab(left, top, min(2 * half, w - left), min(2 * half, h - top))
            near = [(score, full, (left + x - cx) / s, (top + y - cy) / s) for score, full, x, y in beacons(part, s)
                    if score >= GOLD or not full] if part is not None else []
            if near:
                return self._follow(where, near, now)
        self.seen = [b for b in self.seen if now - b.when <= self.KEEP]
        return 0

    def _follow(self, where, near, now):
        """near: [(score, whether it is golden, x, y)] in units beside the player."""
        old = [b for b in self.seen if now - b.when <= self.KEEP]
        pairs = self._pairs(old, near, where == self.where, now)
        won, left, near_by = 0, set(range(len(near))), REACH[where]
        for b in old:
            b.missed += 1
        for b, i in pairs:
            b.missed = 0
            score, full, x, y = near[i]
            weight = 2 if score > SURE_OF else 1
            left.discard(i)
            if full:
                b.gold, b.grey = b.gold + weight, 0
            elif b.full:
                b.since = b.since if b.grey else now - b.when
                b.grey += weight
                if b.grey < 2:
                    continue                                # as long as that is open, it counts as golden and where it was
                won += int(b.gold > 1 and b.reach <= near_by + 50 * b.since)     # it is used by hand, so the player was there
                b.full = False
            else:
                b.grey += weight
            b.x, b.y, b.when = x, y, now
        new = [_Seen(*near[i][1:], now, 2 if near[i][0] > SURE_OF else 1) for i in left]
        # one that can't be seen although others can is another that was taken for it
        self.seen, self.where = [b for b in old if b.missed < (3 if b.sure() else 1)] + new, where
        for b in self.seen:
            if b.full and b.when == now:
                b.reach = np.hypot(b.x, b.y) if max(abs(b.x), abs(b.y)) < EDGE or where == "whole" else np.inf
        return won

    @staticmethod
    def _pairs(old, near, same_map, now):
        """Which beacon of the last looks is which now: [(the beacon, its number in near)]. The player's own steps move all
        of them alike; the two maps differ in scale."""
        def can_be(b, i):
            _, full, x, y = near[i]
            walked = 60 + 110 * (now - b.when)
            # a grey one never turns golden again, and one that was off the map is not beside the player at once
            return (b.full or not full) and (max(abs(b.x), abs(b.y)) < EDGE or np.hypot(x, y) > EDGE - walked)
        best, chosen = (0, 0, 0), []
        for a in old:
            walked = 60 + 110 * (now - a.when)
            far = walked if same_map else 60 + walked + np.hypot(a.x, a.y)
            for k in range(len(near)):
                dx, dy = near[k][2] - a.x, near[k][3] - a.y
                if not can_be(a, k) or np.hypot(dx, dy) > far:
                    continue
                got, free = [(a, k)], set(range(len(near))) - {k}
                for b in old:
                    def off(i):
                        return np.hypot(near[i][2] - b.x - dx, near[i][3] - b.y - dy)
                    at = [i for i in free if can_be(b, i) and off(i) <= (far if max(map(abs, near[i][2:])) > EDGE else 9 if same_map else 40)]
                    if b is not a and at:
                        free.discard(i := min(at, key=off))
                        got.append((b, i))
                worth = sum(b.sure() for b, _ in got), sum(b.sure() and b.full == near[i][1] for b, i in got), -np.hypot(dx, dy)
                if worth > best or not chosen:
                    best, chosen = worth, got
        return chosen


# ---------- a panel over the whole screen ----------
@lru_cache(maxsize=4)
def _plaque(s):
    k = s / 0.9
    ends = _marks()[1]
    size = round(ends.shape[2] * k), round(ends.shape[1] * k)
    t = np.stack([np.asarray(Image.fromarray(e).resize(size, Image.BOX if k < 1 else Image.BICUBIC)) for e in ends])
    t = t - t.mean()
    return t / np.sqrt((t * t).sum()), k


def panel_box(w, s):
    """The part of the game's picture that panel_open() wants: (x, y, wide, tall)."""
    k = s / 0.9
    return round(w / 2 - 190 * k), 0, round(380 * k), round(70 * k)


def panel_open(g, s):
    """g: grey picture of panel_box(). Whether the golden plaque of a panel that fills the screen is there: the world
    map, the Temple Console and others. They cover the game's own map, and all that stands beside it."""
    t, k = _plaque(s)
    _, tall, wide = t.shape
    mid, best = g.shape[1] / 2, 0.0
    for dy in range(-3, 4):
        for dx in range(-3, 4):
            y, a, b = round(8 * k) + dy, round(mid - 185 * k) + dx, round(mid + 110 * k) + dx
            if y < 0 or a < 0 or b + wide > g.shape[1] or y + tall > g.shape[0]:
                continue
            p = np.stack([g[y:y + tall, a:a + wide], g[y:y + tall, b:b + wide]])
            p = p - p.mean()
            best = max(best, float((p * t).sum() / np.sqrt((p * p).sum() + 1)))
    return best > 0.7
