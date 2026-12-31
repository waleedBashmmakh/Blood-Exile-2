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
    """Follows the console while it is open; what it says counts when it was read twice in a row."""

    def __init__(self):
        self.now = self.maybe = None

    def look(self, counter, is_paid):
        """counter: what read() returned, is_paid: what paid() returned. (crystals, limit, paid) when that is news, else None."""
        got = counter and (*counter, is_paid)
        news = got and got == self.maybe and got != self.now
        self.maybe = got
        if news:
            self.now = got
            return got
        return None


# ---------- the game's own map ----------
ICON = 22 / 0.9                 # how large it draws an icon, in the units of reader.py
CORNER, WHOLE = (211.1, 210), 775.6                     # where the player stands: on the small map, from the right and from the top; on the large one, from the top
REACH = {"corner": 80, "whole": 150}                    # how far from there a beacon is that can be used
THERE = 0.80                    # a real icon has more than 0.81, anything else on the map less than 0.77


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


def beacons(part, s):
    """part: a piece of the game's picture. [(score, whether the crystal is still there, x, y)] of the beacons on it."""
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
        found.append((float(best[y, x]), bool(((p[..., 0] - p[..., 2]) * mask).sum() / mask.sum() > 32), x + size / 2, y + size / 2))
        best[max(0, y - size // 2):y + size // 2 + 1, max(0, x - size // 2):x + size // 2 + 1] = -1
    return found


class Beacons:
    """Watches the beacon beside the player: golden first, and grey a moment later, means one crystal more."""

    def __init__(self):
        self.gold = None        # (when, which map, x, y) of the last look at one that still has its crystal
        self.times = self.grey = 0

    def look(self, grab, w, h, now):
        """grab(x, y, wide, tall): that piece of the game's picture, or None. Returns how many crystals were won."""
        s = reader.scale_for(h)
        for where, (cx, cy) in (("corner", (w - CORNER[0] * s, CORNER[1] * s)), ("whole", (w / 2, WHOLE * s))):
            r = REACH[where] * s
            half = round(r + ICON * s / 2)
            left, top = max(0, round(cx) - half), max(0, round(cy) - half)
            part = grab(left, top, min(2 * half, w - left), min(2 * half, h - top))
            near = [(score, full, left + x - cx, top + y - cy) for score, full, x, y in beacons(part, s)] if part is not None else []
            near = [b for b in near if np.hypot(b[2], b[3]) <= r]
            if near:
                return self._follow(where, near, s, now)
        return 0

    def _follow(self, where, near, s, now):
        full = [b for b in near if b[1]]
        if full:
            _, _, x, y = min(full, key=lambda b: np.hypot(b[2], b[3]))
            self.times = self.times + 1 if self.gold and now - self.gold[0] < 10 else 1
            self.gold, self.grey = (now, where, x, y), 0
            return 0
        if not self.gold or self.times < 2 or now - self.gold[0] > 10:
            return 0
        since, there, x, y = self.gold
        # the player goes on running, but another beacon would be farther away; the two maps differ in scale
        far = (40 + 90 * (now - since)) * s
        if there == where and all(np.hypot(b[2] - x, b[3] - y) > far for b in near):
            return 0
        self.grey += 2 if max(b[0] for b in near) > 0.88 else 1
        if self.grey < 2:
            return 0
        self.gold, self.times, self.grey = None, 0, 0
        return 1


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
