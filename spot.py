"""Where on the screen the item under the mouse lies. Looks at one picture, when an item is copied for the adviser.

The bag and the stash are grids of equal squares, and the game's files say how many squares an item takes. Which of
them the mouse is on is told by the item's picture: it runs over the lines inside the item, never over those around it.
"""
import numpy as np

import reader

CELL = 78                       # a square of the bag and of the stash, in the units of reader.py
STASH = (23.8, 186)             # where the first square begins
BAG = (962.2, 873.3)            # the same for the bag, counted from the right edge
FOLDER = reader.FOLDER_SHIFT    # a tab inside a folder sits lower


def _line_fit(g, x0, y0, cols, rows, c):
    """(how clearly the lines of a grid can be seen, where it really begins) looking a few pixels around."""
    out = []
    for at, count, first, across in ((x0, cols, y0, 0), (y0, rows, x0, 1)):
        long = (rows if across == 0 else cols) * c
        part = g[max(0, round(first)):round(first + long)] if across == 0 else g[:, max(0, round(first)):round(first + long)].T
        mean = np.median(part, axis=0) if len(part) else np.zeros(0)
        best = (-1e9, 0.0)
        for d in np.arange(-5, 5.1, .5):
            on = np.round(at + d + np.arange(1, count) * c).astype(int)
            if len(on) and on.min() >= 6 and on.max() + 7 < len(mean):
                line = np.maximum(mean[on], np.maximum(mean[on - 1], mean[on + 1]))
                best = max(best, (float(np.mean(line - np.minimum(mean[on + 6], mean[on - 6]))), d))
        out.append(best)
    return min(out[0][0], out[1][0]), x0 + out[0][1], y0 + out[1][1]


def grids(w, h):
    """[(left, top, columns, rows, square)] of all grids there can be, in pixels."""
    s = reader.scale_for(h)
    c = CELL * s
    found = [(w - BAG[0] * s, BAG[1] * s, 12, 5, c)]
    for shift in (0, FOLDER):
        x, y = STASH[0] * s, (STASH[1] + shift) * s
        found += [(x, y, 12, 12, c), (x, y, 24, 24, c / 2)]
    return found


def bag_open(look, w, h):
    """Whether the bag is open. look: (left, top, width, height) in the game's picture -> that part of it, or None."""
    left, top, cols, rows, c = grids(w, h)[0]
    x, y = int(left - 12), int(top - 12)
    part = look(x, y, min(w - x, int(cols * c + 26)), int(rows * c + 26))
    if part is None:
        return False
    g = part.max(axis=2).astype(np.float32)
    clear, l, t = _line_fit(g, left - x, top - y, cols, rows, c)
    if clear < 1.5:
        return False
    # a real grid shows nearly all of its lines, each brighter than both of its sides; a scene has a few by chance
    shown = []
    for at, count, mean in ((l, cols, np.median(g, axis=0)), (t, rows, np.median(g, axis=1))):
        for k in range(1, count):
            i = round(at + k * c)
            if 6 <= i < len(mean) - 6:
                shown.append(mean[i - 1:i + 2].max() - max(mean[i - 5], mean[i + 5]) > 1)
    return bool(len(shown) > 10 and sum(shown) >= .6 * len(shown))


def find(rgb, cursor, size, slots=()):
    """The item's (left, top, width, height) in the game's picture, or None when that is not certain.
    size: its squares (across, down). slots: places of their own, such as the one for crafting in the Currency tab."""
    x, y = cursor
    for a, b, w, h in slots:
        if a <= x < a + w and b <= y < b + h:
            return a, b, w, h
    H, W = rgb.shape[:2]
    best = None
    for left, top, cols, rows, c in grids(W, H):
        if not (left <= x < left + cols * c and top <= y < top + rows * c):
            continue
        ox, oy = max(0, int(left - 12)), max(0, int(top - 12))              # only this part of the picture matters
        part = rgb[oy:int(top + rows * c + 14), ox:int(left + cols * c + 14)]
        clear, l, t = _line_fit(part.max(axis=2), left - ox, top - oy, cols, rows, c)
        if clear > 2.5 and (best is None or clear > best[0] * 1.15):        # a quarter tab has the lines of a normal one too
            best = (clear, l, t, cols, rows, c, part, ox, oy)
    if not best:
        return None
    _, l, t, cols, rows, c, part, ox, oy = best
    col, row = int((x - ox - l) // c), int((y - oy - t) // c)
    many, high = size
    places = [(i, j) for i in range(max(0, col - many + 1), min(cols - many, col) + 1) for j in range(max(0, row - high + 1), min(rows - high, row) + 1)]
    if not places or not (0 <= col < cols and 0 <= row < rows):
        return None
    i, j = places[0]
    if len(places) > 1:
        ground = {}

        def odd(p):                 # all squares of an item have the same ground, and none of them is empty
            seen = []
            for q in [(p[0] + a, p[1] + b) for a in range(many) for b in range(high)]:
                if q not in ground:
                    ground[q] = _ground(part, l + q[0] * c, t + q[1] * c, c)
                seen.append(ground[q])
            return seen.count("empty") + min(seen.count("red"), seen.count("blue"))
        i, j = max(places, key=lambda p: _fits(part, l + p[0] * c, t + p[1] * c, many, high, c) - 3 * odd(p))
    return ox + l + i * c, oy + t + j * c, many * c, high * c


def empty(rgb):
    """Whether nothing lies in this place: only the dark of the squares, and no words of a box that covers it. The edge
    and the corner that our frame draws on do not count."""
    h, w = rgb.shape[:2]
    a = rgb[round(h * .12):round(h * .88), round(w * .12):round(w * .88)].max(axis=2).astype(np.float32)
    a[round(len(a) * .55):, round(a.shape[1] * .5):] = 0
    return bool(a.size) and float(a.mean()) < 14 and float((a > 70).mean()) < .02


def _ground(rgb, x, y, c):
    """What colour lies behind the item in a square: seen best in its corners."""
    m, k = c * .07, c * .2
    corners = [rgb[round(y + b):round(y + b + k), round(x + a):round(x + a + k)].reshape(-1, 3) for a in (m, c - m - k) for b in (m, c - m - k)]
    middle = np.array([np.median(q, axis=0) for q in corners if len(q)])
    if not len(middle):
        return ""
    red, green, blue = np.median(middle[np.argsort(middle.sum(axis=1))[:3]], axis=0)
    if green > 30:
        return ""                                       # the item covers it all: this square tells nothing
    return "red" if red > blue + 12 else "blue" if blue > red + 8 else "empty" if max(red, green, blue) < 30 else ""


def _fits(rgb, x, y, many, high, c):
    """How well the picture of one item fills these squares: over the inner lines, not over the outer ones, in the middle."""
    x0, y0, x1, y1 = round(x), round(y), round(x + many * c), round(y + high * c)
    m, e = max(3, round(c * .05)), max(1, round(c * .02))        # how far to look beside a line, and how thick it is
    a = rgb[max(0, y0 - m):y1 + m + 1, max(0, x0 - m):x1 + m + 1].astype(np.int16)
    art = (a.min(axis=2) > 26) | (a.max(axis=2) > 100)          # squares are black, deep blue or deep red
    art = art.astype(np.float32)
    H, W = art.shape

    def down(at):               # along an upright line, just beside it, so that the line itself does not count
        k = round(at)
        return (art[m:H - m, max(0, k - m):max(1, k - e)].mean(axis=1) * art[m:H - m, k + e + 1:k + m + 1].mean(axis=1)).sum() if k + e + 1 < W else 0.0

    def across(at):
        k = round(at)
        return (art[max(0, k - m):max(1, k - e), m:W - m].mean(axis=0) * art[k + e + 1:k + m + 1, m:W - m].mean(axis=0)).sum() if k + e + 1 < H else 0.0
    inner = sum(down(m + k * c) for k in range(1, many)) + sum(across(m + k * c) for k in range(1, high))
    outer = down(m) + down(m + many * c) + across(m) + across(m + high * c)
    body = art[m:H - m, m:W - m]
    total = body.sum()
    if not total:
        return -1e9
    ys, xs = np.nonzero(body)
    off = np.hypot(xs.mean() - body.shape[1] / 2, ys.mean() - body.shape[0] / 2)
    empty = sum(body[round(r * c):round((r + 1) * c), round(k * c):round((k + 1) * c)].mean() < .012 for r in range(high) for k in range(many))
    return (inner - outer * 1.4) / c - off / c * 1.1 - empty * .15
