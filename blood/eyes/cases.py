"""Runs the Python readers on real and made-up pictures and writes what they say to cases/*.json, for the tests in Blood.

    python cases.py [group ...]         from anywhere; needs what the overlay itself needs
    python cases.py --times             how long the Python looks take, on the pictures of times.blood

A picture is a list of strokes. scenes.blood draws the same ones, and the checksum beside each tells whether they are
the same to the last byte. So no picture is stored here.
"""
import json
import sys
import time
import zlib
from functools import lru_cache
from pathlib import Path
from unittest import mock

import numpy as np
from PIL import Image

HERE = Path(__file__).parent
ROOT = HERE.parent.parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT))
import crystals
import mapreader
import reader
import spot

FILTER = {"box": Image.BOX, "bicubic": Image.BICUBIC, "lanczos": Image.LANCZOS}


# ---------- drawing ----------
def dice(seed, n, first=0):
    """n random numbers of a row that only depends on its seed (splitmix64)."""
    with np.errstate(over="ignore"):
        z = np.uint64(seed) * np.uint64(0x1000000001b3) + (np.arange(first, first + n, dtype=np.uint64) + np.uint64(1)) * np.uint64(0x9e3779b97f4a7c15)
        z = (z ^ (z >> np.uint64(30))) * np.uint64(0xbf58476d1ce4e5b9)
        z = (z ^ (z >> np.uint64(27))) * np.uint64(0x94d049bb133111eb)
        return z ^ (z >> np.uint64(31))


def through(on, mask, left, top, colour):
    """Pastes a colour, or a picture, through a mask as Pillow does."""
    h, w = mask.shape
    y0, x0, y1, x1 = max(0, top), max(0, left), min(on.shape[0], top + h), min(on.shape[1], left + w)
    if y0 >= y1 or x0 >= x1:
        return
    a = mask[y0 - top:y1 - top, x0 - left:x1 - left, None].astype(np.uint32)
    c = np.broadcast_to(np.asarray(colour, np.uint32), (h, w, 3))[y0 - top:y1 - top, x0 - left:x1 - left]
    t = on[y0:y1, x0:x1] * (255 - a) + c * a + 128
    on[y0:y1, x0:x1] = ((t >> 8) + t) >> 8


def lay(on, picture, left, top):
    if picture.ndim == 2:
        picture = np.repeat(picture[..., None], 3, axis=2)
    mask = picture[..., 3] if picture.shape[2] == 4 else np.full(picture.shape[:2], 255)
    through(on, mask, left, top, picture[..., :3])


def lettering(big, k, off):
    w, h = int(big.shape[1] / k) + 4, int(big.shape[0] / k) + 4
    return reader._shrunk(big, 1 + off, 1, k, w, h).astype(np.uint8)


def write(on, text, px, x, y, level):
    z = reader._glyphs()
    k = float(z["size"]) / px
    for c in text:
        left = int(np.floor(x))
        mask = lettering(z["digits"][int(c)], k, x - left)
        wide = np.pad(mask, 1)
        dark = np.max([wide[1 + dy:wide.shape[0] - 1 + dy, 1 + dx:wide.shape[1] - 1 + dx] for dy in (-1, 0, 1) for dx in (-1, 0, 1)], axis=0)
        through(on, dark, left - 1, int(np.floor(y)) - 1, (0, 0, 0))
        through(on, mask, left - 1, int(np.floor(y)) - 1, (level,) * 3)
        x += z["advances"][int(c)] / k - 0.02 * px


def counter(on, text, after_one):
    z, h = reader._glyphs(), on.shape[0]
    px = crystals.SIZE * float(h) * 8
    k, x = px / float(z["size"]), h * .06 * 8 - len(text) * px / 5
    sw, sh = round(h * .12) * 8, round(px * 1.6)
    strip = np.zeros((sh, sw), np.uint8)
    for c in text:
        if c == "/":
            for y in range(sh):
                part = (y - .32 * px) / (.95 * px)
                if 0 <= part <= 1:
                    mid = x + .27 * px - .25 * px * part
                    strip[y, int(mid - px / 30):int(mid + px / 30)] = 255
            x += px / 4
            continue
        g = z["digits"][int(c)]
        big = np.asarray(Image.fromarray(g).resize((round(g.shape[1] * k), round(g.shape[0] * k)), Image.LANCZOS))[:sh]
        at = round(x)
        a, b = max(0, at), min(sw, at + big.shape[1])
        strip[:big.shape[0], a:b] = np.maximum(strip[:big.shape[0], a:b], big[:, a - at:b - at])
        x += z["advances"][int(c)] * k - (after_one * px if c == "1" else 0)
    small = np.asarray(Image.fromarray(strip).resize((sw // 8, sh // 8), Image.BOX))
    through(on, small, on.shape[1] // 2 - round(h * .04), round(crystals.TOP * h), (200, 200, 200))


def tab(on, which, down, s, seed):
    lay_ = reader.LAYOUTS[which]
    origin = (reader.ORIGIN[0] * s, (reader.ORIGIN[1] + down + lay_.get("lower", 0)) * s)
    plain = reader._icons()[3].astype(np.uint8)
    for sl, r in zip(lay_["slots"], dice(seed, len(lay_["slots"])).tolist()):
        if sl.get("opt") and r % 3 == 0:
            continue
        x, y, w, h = reader.slot_rect(sl, origin, s)
        x0, y0, x1, y1 = round(x), round(y), round(x + w), round(y + h)
        on[max(0, y0):max(0, y1 + 1), max(0, x0):max(0, x1 + 1)] = (74, 66, 52)
        on[max(0, y0 + 1):max(0, y1), max(0, x0 + 1):max(0, x1)] = (9, 8, 12)
        if (r >> 4) % 4 == 0 or sl["w"] != sl["h"]:
            continue
        on[max(0, y0 + 1):max(0, y1), max(0, x0 + 1):max(0, x1)] = (4, 4, 26)
        side = round(w - 4 * s)
        lay(on, np.asarray(Image.fromarray(plain[(r >> 20) % len(plain)]).resize((side, side), Image.BICUBIC)), x0 + round(2 * s), y0 + round(2 * s))
        n = r >> 32
        count = [1 + n % 9, 10 + n % 90, 100 + n % 900, 1000 + n % 4000][(r >> 8) % 4]
        write(on, str(count), reader.TEXT_H * s, x + reader.TEXT_AT[0] * s, y + reader.TEXT_AT[1] * s, 250)


@lru_cache(maxsize=None)
def png(name):
    return Image.open(ROOT / "tests" / f"{name}.png").convert("RGB")


def draw(w, h, strokes, on=None):
    """The picture (red, green, blue) that these strokes make."""
    on = np.zeros((h, w, 3), np.uint8) if on is None else on.copy()
    for what, *v in strokes:
        if what == "fill":
            on[max(0, v[1]):max(0, v[3]), max(0, v[0]):max(0, v[2])] = v[4:]
        elif what == "rough":
            by, dark, seed = v
            sw, sh, f = w // by, h // by, np.uint64(15)
            r = dice(seed, sw * sh * 3)
            a = dark + sum(((r >> np.uint64(k)) & f) for k in (0, 4, 8, 12))
            on = np.array(Image.fromarray(a.astype(np.uint8).reshape(sh, sw, 3)).resize((w, h), Image.BICUBIC))
        elif what == "dots":
            x0, y0, x1, y1, low, span, seed, grey = v
            x0, y0, x1, y1 = max(0, x0), max(0, y0), min(w, x1), min(h, y1)
            r = dice(seed, (y1 - y0) * (x1 - x0)).reshape(y1 - y0, x1 - x0)
            on[y0:y1, x0:x1] = np.stack([low + (r >> np.uint64(0 if grey else c * 16)) % np.uint64(span) for c in range(3)], axis=2).astype(np.uint8)
        elif what == "blob":
            cx, cy, a, b, x0, y0, x1, y1, seed = v
            yy, xx = np.mgrid[y0:y1, x0:x1]
            inside = ((xx - cx) / a) * ((xx - cx) / a) + ((yy - cy) / b) * ((yy - cy) / b) < 1
            r = dice(seed, (y1 - y0) * (x1 - x0)).reshape(inside.shape)
            for c in range(3):
                on[y0:y1, x0:x1, c][inside] = (np.uint64(60) + r % np.uint64(140) + (r >> np.uint64(16 + c * 8)) % np.uint64(20)).astype(np.uint8)[inside]
        elif what == "png":
            name, tw, th, left, top = v
            lay(on, np.asarray(png(name).resize((tw, th), Image.LANCZOS)), left, top)
        elif what == "stamp":
            kind, which, tw, th, how, left, top = v
            a = (crystals._marks()[0][int(which != "full")] if kind == "beacon" else crystals._marks()[1][int(which != "left")].astype(np.uint8) if kind == "plaque"
                 else mapreader._icons()[which] if kind == "map" else reader._icons()[3][reader._icons()[0].index(which)].astype(np.uint8))
            lay(on, np.asarray(Image.fromarray(a).resize((tw, th), FILTER[how])), left, top)
        elif what == "number":
            write(on, *v)
        elif what == "title":
            text, px, x, y, *colour = v
            mask = lettering(reader._glyphs()[text], float(reader._glyphs()["size"]) / px, x - np.floor(x))
            through(on, mask, int(np.floor(x)) - 1, int(np.floor(y)) - 1, colour)
        elif what == "pale":                # as from a screen with HDR: less colour, less contrast, brighter
            a = on.astype(np.int64)
            on = (50 + (a * 11 + a.sum(axis=2, keepdims=True) * 3) * 3 // 100).astype(np.uint8)
        elif what == "counter":
            counter(on, *v)
        elif what == "tab":
            tab(on, *v)
        else:
            raise ValueError(what)
    return on


def total(rgb):
    return zlib.adler32(np.ascontiguousarray(rgb).tobytes())


class Scenes:
    """The pictures of one group, each drawn once."""

    def __init__(self):
        self.rows, self.drawn = [], []

    def add(self, w, h, *strokes, base=None):
        """The number of the picture. base: another one to draw on."""
        strokes = [list(x) for x in strokes]
        rgb = draw(w, h, strokes, None if base is None else self.drawn[base])
        self.rows.append([w, h, -1 if base is None else base, strokes, total(rgb)])
        self.drawn.append(rgb)
        return len(self.rows) - 1


def luma(a):
    return a.astype(np.float32) @ np.array([0.3, 0.6, 0.1], np.float32)


def near(x, digits=5):
    return round(float(x), digits)


# ---------- the stash ----------
def state_row(st):
    if st is None:
        return None
    items = []
    for i, sl in enumerate(st["slots"]):
        got = st["items"].get(i)
        n = None if got is None else -1 if got[1] is None else got[1]
        items.append(n if got is None or got[0] == sl["name"] and sl["name"] else [got[0], n])
    return [st["tab"], near(st["origin"][0]), near(st["origin"][1]), items, "".join("01"[bool(c)] for c in st["clear"]), st["hover"], st["unseen"]]


def stash():
    from watcher import StashReader
    p, runs = Scenes(), []

    def panel(h):
        s = reader.scale_for(h)
        return reader.panel_size(h), s

    def real(name, h):
        k = h / 1080
        w, t = round(665 * k), round(803 * k)
        return p.add(w, t, ["png", name, w, t, 0, 0])

    def run(h, *looks):
        reader._nudge.clear()
        r, s, want, last = StashReader(), reader.scale_for(h), [], None
        for scene, *cursor in looks:
            row = state_row(r.look(p.drawn[scene], s, tuple(cursor) or None))
            want.append("same" if want and row == last else row)
            last = row
        runs.append([h, [list(x) for x in looks], want])
    a, b = {}, {}
    for h in (1080, 1440, 2160):
        for name in ("currency_a", "currency_b", "currency_c", "essences_tooltip"):
            a[name, h] = real(name, h)
            run(h, (a[name, h],))
    for h in (720, 900, 1200, 1600):
        run(h, (real("currency_a", h),))
    run(1440, (a["essences_tooltip", 1440], 805, 440))
    a1, b1, c1 = (a[f"currency_{x}", 1080] for x in "abc")
    covered = p.add(665, 803, ["fill", 150, 130, 660, 300, 5, 5, 5], base=a1)
    run(1080, (a1,), (covered,), (covered, 300, 200), (a1,), (a1,))
    run(1080, (covered,), (a1,), (a1,), (b1,), (b1,))
    run(1080, (a1,), (b1,), (a1,), (b1,), (b1,), (c1,), (c1,), (c1,))
    run(1080, (a1,), *[(a1, x, 90) for x in range(40, 640, 25)])
    black = p.add(665, 803)
    noise = p.add(665, 803, ["dots", 0, 0, 665, 803, 0, 255, 1, 0])
    run(1080, (black,), (noise,))
    run(1080, (a1,), *[(noise,)] * 15, (a1,))
    most = p.add(665, 803, ["fill", 0, 330, 665, 803, 5, 5, 5], base=a1)            # half of it covered, for long
    run(1080, (a1,), *[(most,)] * 15)
    # every tab the overlay knows, outside and inside a folder
    tabs = []
    for i in range(len(reader.LAYOUTS)):
        h = (1080, 1440, 900, 2160)[i % 4]
        (w, t), s = panel(h)
        tabs.append(p.add(w, t, ["rough", 7, 5, 50 + i], ["tab", i, (0, reader.FOLDER_SHIFT)[i % 2], s, 100 + i]))
        run(h, (tabs[-1],))
    (w, t), s = panel(1440)
    for i, down in ((0, 7), (1, -9), (2, 59)):                                      # drawn beside where the files say
        x = p.add(w, t, ["rough", 7, 5, 80 + i], ["tab", i, down, s, 130 + i])
        run(1440, (x,), (x,))
    (w, t), s = panel(1080)
    two = [p.add(w, t, ["tab", i, 0, s, 140 + i]) for i in range(3)]
    run(1080, (two[0],), (two[1],), (two[1],), (two[2], 300, 300), (two[2],), (black,), (two[0],))
    return {"scenes": p.rows, "runs": runs}


def numbers():
    p, rows, r = Scenes(), [], iter(dice(7, 4000).tolist())
    for i in range(170):
        h = (720, 900, 1080, 1200, 1440, 1600, 1800, 2160, 2880)[i % 9]
        s = reader.scale_for(h)
        n = next(r)
        count = "" if i % 17 == 16 else str([1 + n % 9, 10 + n % 90, 100 + n % 900, 1000 + n % 4000, 10000 + n % 40000][(n >> 40) % 5])
        x, y, side = 6 + (next(r) % 100) / 100, 5 + (next(r) % 100) / 100, 79 * s
        w, t = int(side + 14), int(side + 14)
        dark, span = next(r) % 40, 1 + next(r) % (30 + i)
        off = [(next(r) % 41 - 20) / 10 * s for _ in range(2)]
        k = p.add(w, t, ["dots", 0, 0, w, t, dark, span, i, next(r) % 2],
                  *([["number", count, near(reader.TEXT_H * s, 4), near(x + reader.TEXT_AT[0] * s + off[0], 4), near(y + reader.TEXT_AT[1] * s + off[1], 4), 200 + next(r) % 56]] if count else []))
        got, sure = reader.read_number(reader.grey(p.drawn[k]), (x, y, side, side), s)
        rows.append([k, h, x, y, side, got, near(sure)])
    return {"scenes": p.rows, "reads": rows}


def titles():
    p, rows = Scenes(), []
    for i, h in enumerate((720, 1080, 1440, 1440, 2160)):
        s = reader.scale_for(h)
        for j, text in enumerate(reader.TITLE_PX):
            _, _, w, t = reader.title_box("stash", 1920, s)
            px = reader.TITLE_PX[text] * s * (1, 0.97, 1.03)[(i + j) % 3]
            z = reader._glyphs()[text]
            k = float(reader._glyphs()["size"]) / px
            x, y = (w - z.shape[1] / k) / 2 + (i - 2) * .7, (t - z.shape[0] / k) / 2 + (j - 1) * 1.3
            n = p.add(w, t, ["fill", 0, 0, w, t, 170, 140, 90], ["dots", 0, 0, w, t, 120, 30 + 20 * i, i * 3 + j, 0], ["title", text, near(px, 4), near(x, 4), near(y, 4), 40, 28, 12])
            rows.append([n, s])
    for h in (1080, 1440, 2160):
        s, k = reader.scale_for(h), h / 1080
        x, y, w, t = reader.title_box("stash", 1920, s)
        for name in ("currency_a", "essences_tooltip"):
            n = p.add(w, t, ["png", name, round(665 * k), round(803 * k), -x, -y])
            rows.append([n, s])
    rows.append([p.add(203, 43, ["dots", 0, 0, 203, 43, 0, 255, 5, 0]), .675])
    rows.append([p.add(203, 43), .675])
    rows.append([p.add(50, 12, ["dots", 0, 0, 50, 12, 0, 255, 5, 0]), .675])
    return {"scenes": p.rows, "scores": [[k, s, [near(reader.title_score(luma(p.drawn[k]), t, s)) for t in reader.TITLE_PX]] for k, s in rows]}


LEAGUE = ("Bloodvial of Eldra", "Bloodvial of Komaki", "Bloodvial of Rithva", "Bloodvial of Sevira",
          "Crimson Iron", "Sanguine Iron", "Sovereign Iron", "Vermilion Gold", "Auric Gold", "Eternal Gold",
          "Scarlet Hide", "Incurable Hide", "Undying Hide", "Sanguar Resin", "Sanguar Thread", "Sanguar Oil", "Raw Bloodstone")


def icons():
    p, rows, names = Scenes(), [], reader._icons()[0]

    def ask(k, rect, s):
        name, score, lead = reader.name_icon(p.drawn[k], rect, s)
        rows.append([k, *rect, s, name, near(score), near(lead)])
    for name in LEAGUE:
        ask(p.add(88, 88, ["fill", 0, 0, 88, 88, *reader._NAVY], ["stamp", "icon", name, 84, 84, "bicubic", 2, 2], ["fill", 10, 8, 16, 22, 255, 255, 255]), (0, 0, 88, 88), 1.0)
    for i, name in enumerate(names[::max(1, len(names) // 45)]):
        s = (.675, .9, 1.35)[i % 3]
        side = 79 * s
        w, x, y = int(side + 20), 8 + i % 7 / 7, 9 + i % 5 / 5
        ask(p.add(w, w, ["rough", 5, 10, i], ["fill", round(x), round(y), round(x + side), round(y + side), *reader._NAVY],
                  ["stamp", "icon", name, round(side - 4 * s), round(side - 4 * s), "bicubic", round(x + 2 * s), round(y + 2 * s)],
                  ["number", str(1 + i * 37 % 900), 25 * s, x + 9 * s, y + 2 * s, 250]), (x, y, side, side), s)
    ask(p.add(88, 88, ["dots", 0, 0, 88, 88, 0, 200, 3, 0]), (0, 0, 88, 88), 1.0)
    ask(p.add(88, 88), (0, 0, 88, 88), 1.0)
    return {"scenes": p.rows, "names": rows}


# ---------- the console ----------
def button(h, colour, wide, tip=False):
    """The console's large button. wide: half the width of its golden words in units; tip: a tooltip lies over it."""
    s, mid = h / 1600, h * 16 // 9 // 2
    out = [["fill", 0, 0, h * 16 // 9, h, 14, 14, 14], ["fill", round(mid - 220 * s), round(h - 172 * s), round(mid + 220 * s), round(h - 95 * s), *colour]]
    out += [["fill", mid + x, round(h - 145 * s), mid + x + 3, round(h - 126 * s), 235, 180, 120] for x in range(round(-wide * s), round(wide * s), 6)]
    if tip:
        out.append(["fill", mid - 400, round(h - 200 * s), h * 16 // 9, h, 10, 10, 10])
    return out


def console():
    counts, buttons = [], []

    def count(h, text, tight=0.0, ground=None):
        w = h * 16 // 9
        strokes = [ground or ["fill", 0, 0, w, h, 22, 22, 22], ["counter", text, tight]]
        rgb = draw(w, h, strokes)
        got = crystals.read(luma(rgb))
        counts.append([w, h, strokes, total(rgb), got and list(got)])
    for h in (720, 1080, 1440, 2160):
        for n in range(0, 61, 2 if h == 1440 else 9):
            count(h, f"{n}/60")
        count(h, "3/6")
    for tight in (.08, .14):
        for n in (1, 7, 10, 11, 12, 17, 21, 31, 41, 51, 60):
            count(1440, f"{n}/60", tight)
    for text in ("61/60", "7/61", "0/0", "12", "60", "5/5", "123/60"):
        count(1080, text)
    count(1080, "24/60", 0, ["rough", 8, 0, 5])
    count(1080, "24/60", 0, ["dots", 0, 0, 1920, 1080, 0, 120, 5, 0])
    grey, orange, red = (24, 20, 17), (66, 34, 10), (46, 11, 11)
    for h in (1080, 1440, 2160):
        for colour, wide, tip in ((grey, 131, 0), (orange, 110, 0), (grey, 110, 0), (red, 120, 0), ((30, 8, 8), 120, 0), (grey, 0, 0), (grey, 131, 1), (orange, 0, 0), (grey, 20, 0), ((70, 66, 62), 110, 0)):
            strokes = button(h, colour, wide, tip)
            rgb = draw(h * 16 // 9, h, strokes)
            buttons.append([h * 16 // 9, h, strokes[:2], round(wide * h / 1600), bool(tip), total(rgb), crystals.paid(rgb)])
    follow = []
    c, r = crystals.Console(), dice(11, 400).tolist()
    for i in range(120):
        n = r[i]
        counted, is_paid = ((9, 60), (9, 60), (3, 60), None)[n % 4], (True, True, False, None)[(n >> 8) % 4]
        if i % 3 and follow:
            counted, is_paid = follow[-1][:2]
        got = c.look(counted and tuple(counted), is_paid)
        follow.append([counted and list(counted), is_paid, got and list(got)])
    return {"counts": counts, "buttons": buttons, "follow": follow}


def map_marks(h, marks):
    """Beacons beside the player: (on the large map, has its crystal, how far from the player to the right and down in units)."""
    s, w, out = h / 1600, h * 16 // 9, []
    for whole, full, dx, dy in marks:
        x, y = (w / 2, 775.6 * s) if whole else (w - 211 * s, 210 * s)
        size = round(crystals.ICON * s)
        out.append(["stamp", "beacon", "full" if full else "empty", size, size, "box", round(x + dx * s - size / 2), round(y + dy * s - size / 2)])
    return out


def beacons():
    p, sees, plays = Scenes(), [], []
    ground = {h: p.add(h * 16 // 9, h, ["rough", 8, 10, h]) for h in (720, 1080, 1440, 2160)}
    r = iter(dice(21, 4000).tolist())
    for h, base in ground.items():
        s, w = h / 1600, h * 16 // 9
        for k in range(6):
            marks = [(bool(next(r) % 2), bool(next(r) % 2), next(r) % 200 - 100, next(r) % 180 - 90) for _ in range(k)]
            n = p.add(w, h, *map_marks(h, marks), base=base)
            for x, y, half in ((w - 211.1 * s, 210 * s, 80 * s), (w / 2, 775.6 * s, 150 * s)):
                half = round(half + crystals.ICON * s / 2)
                left, top = round(x) - half, round(y) - half
                got = crystals.beacons(p.drawn[n][top:top + 2 * half, left:left + 2 * half], s)
                sees.append([n, left, top, 2 * half, [[near(a), b, near(c, 3), near(d, 3)] for a, b, c, d in got]])

    def play(h, frames, pace=.45, *over):
        """frames: the beacons of each look. Stores after how many looks a crystal was won, and when one may come."""
        w, b, won, begun = h * 16 // 9, crystals.Beacons(), [], 100.0
        frames = [[*map_marks(h, marks), *over] for marks in frames]
        for k, strokes in enumerate(frames):
            page, now = draw(w, h, strokes, p.drawn[ground[h]]), begun + k * pace
            won.append([b.look(lambda x, y, a, t: page[y:y + t, x:x + a], w, h, now), b.busy(now), b.busy(now + 3.1)])
        plays.append([h, ground[h], pace, frames, won])
    c, m = False, True
    for h in (1080, 1440, 2160):
        for where, k in ((c, 1), (m, 1.8)):
            play(h, [[(where, True, d * k, 10)] for d in (75, 50, 20, 14)] + [[(where, False, d * k, 12)] for d in (14, 5, -30, -60, -30, 10)])
    near_, far, back = [(c, True, 30, 5)], [(c, True, 190, 5)], [(c, False, 20, 0)]
    play(1440, [near_] * 4 + [[]] * 6)
    play(1080, [back] * 6)
    play(1080, [far] * 4 + [back] * 4)
    play(1080, [near_] * 3 + [[]] * 24 + [back] * 4)
    play(1080, [[(c, True, -60, 0)]] * 3 + [[(c, False, 70, 0)]] * 3, .2)
    one, both = [[(c, True, 20, 0)]] * 3 + [[(c, False, 22, 0)]] * 3, [(c, False, -50, 0)]
    play(1080, one + one)
    play(1080, [[(c, True, 20, 0)]] * 3 + [[(m, False, 60, 0)]] * 3)
    play(1080, [both + [(c, True, 20, 0)]] * 3 + [both + [(c, False, 20, 0)]] * 3)
    # a slow PC and a fast player; the next one shines already; one that was passed by; a pale picture; on the large map, from far off
    for h in (1080, 1440):
        for at in ([(-95, 40), (-168, 90), (-170, 130)], [(-170, 60), (-170, 100), (-170, 170)]):
            play(h, [[(c, True, 60, 10)], [(c, True, 8, 5)]] + [[(c, False, *q)] for q in at], 1.5)
    play(1440, [[(c, True, 8, 5)]] + [[(c, False, -120, 40)]] * 2, 2.3)
    other, edge = (c, True, 150, -60), (c, True, 170, 20)
    play(1440, [[(c, True, 10, 0), other]] * 3 + [[(c, False, 10, 0), other]] * 3)
    by = [[(c, True, 25, 5)], [(c, True, 60, 5)], [(c, True, 95, 10)], [(c, True, 130, 15)], [edge], [edge]]
    play(1080, by + [[(c, False, 169, 21)]] * 4)
    play(1080, by + [[edge, (c, False, -160, 0)], [edge, (c, False, -120, 0)]] + [[(c, False, -80, 0)]] * 3)
    for h in (1080, 1440, 2160):
        play(h, one, .45, ["pale"])
    play(1440, [[(c, True, 150, 0)]] * 2 + [[(c, True, 30, 0)]] * 2)
    play(1440, [[(m, True, 100, 0)], [(m, True, 200, 50)], [(m, False, 240, 60)], [(m, False, 240, 60)]])
    return {"scenes": p.rows, "sees": sees, "plays": plays, "walks": walks()}


def walks():
    """The beacons of an area as the looks of a walk through it show them, without pictures: what is known after each look."""
    r, out = iter(dice(61, 60000).tolist()), []
    off = lambda n: next(r) % (2 * n + 1) - n
    for run in range(60):
        b, x, y, now, whole, looks = crystals.Beacons(), 0.0, 0.0, 50.0, False, []
        there = [[off(300), off(300), next(r) % 4 > 0] for _ in range(1 + next(r) % 5)]
        speed = (30, 60, 110)[run % 3]
        for _ in range(40):
            pace = (.22, .45, .45, .9, 1.5, 2.3)[next(r) % 6]
            now = near(now + pace, 2)
            goal = there[next(r) % len(there)] if not looks or next(r) % 6 == 0 else goal
            far = max(1.0, float(np.hypot(goal[0] - x, goal[1] - y)))
            step = min(speed * pace, far)
            x, y = near(x + (goal[0] - x) / far * step, 1), near(y + (goal[1] - y) / far * step, 1)
            if far < 40 and next(r) % 2:
                goal[2] = False
            whole ^= next(r) % 14 == 0
            (k, limit), seen = (1.8, 290) if whole else (1, 170), []
            for bx, by, full in there:
                dx, dy = (bx - x) * k, (by - y) * k
                if whole and max(abs(dx), abs(dy)) > limit or next(r) % 9 == 0:
                    continue
                dx, dy = (dx, dy) if whole else (max(-limit, min(limit, dx)), max(-limit, min(limit, dy)))
                score = (80 + next(r) % 20) / 100
                if score >= crystals.GOLD or not full:
                    seen.append((score, full, near(dx + off(3) / 2, 1), near(dy + off(3) / 2, 1)))
            won = b._follow("whole" if whole else "corner", seen, now) if seen else 0
            looks.append([now, whole, seen, won, b.busy(now), [[a.full, a.x, a.y, a.gold, a.grey, a.missed] for a in b.seen]])
        out.append(looks)
    return out


def panels():
    p, rows = Scenes(), []
    for w, h in ((1280, 720), (1920, 1080), (2560, 1440), (3440, 1440), (3840, 2160), (1921, 1081)):
        s = h / 1600
        k, (x, y, wide, tall) = s / .9, crystals.panel_box(w, s)
        def ends(dx, dy, which=("left", "right")):
            return [["stamp", "plaque", e, round(75 * k), round(56 * k), "bicubic", round(w / 2 + (-185 if e == "left" else 110) * k) - x + dx, round(8 * k) - y + dy] for e in which]
        base = p.add(wide, tall, ["rough", 6, 40, h])
        for strokes in ([], ends(0, 0), ends(2, -3), ends(5, 0), ends(0, 0, ("left",)), [["fill", 0, 0, wide, tall, 90, 90, 90]]):
            n = p.add(wide, tall, *strokes, base=base) if strokes else base
            rows.append([n, w, s, [x, y, wide, tall], crystals.panel_open(luma(p.drawn[n]), s)])
    rows.append([p.add(100, 30, ["dots", 0, 0, 100, 30, 0, 250, 1, 0]), 1920, .675, list(crystals.panel_box(1920, .675)), False])
    assert not crystals.panel_open(luma(p.drawn[-1]), .675)
    return {"scenes": p.rows, "rows": rows}


# ---------- the item under the mouse ----------
ITEMS = [(0, 0, 2, 1, "blue"), (2, 0, 1, 2, "blue"), (3, 0, 2, 4, "red"), (5, 0, 2, 3, "blue"), (7, 0, 2, 3, "blue"), (9, 0, 2, 2, "red"), (0, 1, 1, 1, "blue"), (0, 2, 2, 2, "blue"), (11, 4, 1, 1, "red")]


def grid_of(left, top, cols, rows, c, items, seed):
    """Strokes for a grid of squares with these items in it: (column, row, across, down, ground). And where they lie."""
    out, places = [], []
    for n, (col, row, many, high, ground) in enumerate(items):
        x, y = left + col * c, top + row * c
        x0, y0, x1, y1 = round(x), round(y), round(x + many * c), round(y + high * c)
        out.append(["fill", x0, y0, x1, y1, *{"blue": (6, 6, 42), "red": (48, 2, 2)}[ground]])
        out.append(["blob", near(x + many * c / 2, 3), near(y + high * c / 2, 3), near(many * c * .3, 3), near(high * c * .42, 3), x0, y0, x1, y1, seed + n])
        places.append((x, y, many, high))
    out += [["fill", round(left + k * c), round(top), round(left + k * c) + 1, round(top + rows * c), 52, 48, 44] for k in range(cols + 1)]
    out += [["fill", round(left), round(top + k * c), round(left + cols * c), round(top + k * c) + 1, 52, 48, 44] for k in range(rows + 1)]
    return out, places


def spots():
    p, finds, bags = Scenes(), [], []

    def ask(n, x, y, size, slots=()):
        got = spot.find(p.drawn[n], (x, y), size, slots)
        finds.append([n, near(x, 3), near(y, 3), *size, [list(q) for q in slots], got and [near(v, 3) for v in got]])

    def opened(n):
        rgb = p.drawn[n]
        h, w = rgb.shape[:2]
        bags.append([n, spot.bag_open(lambda x, y, a, b: rgb[y:y + b, x:x + a], w, h)])
    for i, (w, h) in enumerate(((1920, 1080), (2560, 1440), (3840, 2160), (1280, 720), (3440, 1440))):
        s = h / 1600
        c = 78 * s
        strokes, places = grid_of(w - 962.2 * s, 873.3 * s, 12, 5, c, ITEMS, 10 * i)
        n = p.add(w, h, ["fill", 0, 0, w, h, 12, 11, 10], *strokes)
        opened(n)
        for x, y, many, high in places:
            for a in range(many):
                for b in range(high):
                    ask(n, near(x + (a + .5) * c, 3), near(y + (b + .4) * c, 3), (many, high))
        ask(n, w // 2, 300, (1, 1))
        ask(n, w - 400 * s, 1200 * s, (2, 2))
    items = [(1, 1, 2, 4, "blue"), (4, 2, 1, 1, "red"), (6, 5, 2, 2, "blue"), (8, 5, 2, 2, "blue"), (10, 9, 2, 3, "red"), (0, 8, 1, 4, "blue"), (3, 7, 2, 1, "blue")]
    for i, (w, h, cells, shift) in enumerate(((1920, 1080, 12, 0), (1920, 1080, 24, 52), (2560, 1440, 24, 0), (2560, 1440, 12, 52))):
        s = h / 1600
        c = 78 * s * 12 / cells
        strokes, places = grid_of(23.8 * s + i % 3, (186 + shift) * s - i % 2, cells, cells, c, items, 100 + 10 * i)
        n = p.add(w, h, ["fill", 0, 0, w, h, 12, 11, 10], *strokes)
        opened(n)
        for x, y, many, high in places:
            for a, b in ((0, 0), (many - 1, high - 1)):
                ask(n, near(x + (a + .6) * c, 3), near(y + (b + .5) * c, 3), (many, high))
    places = []
    for n in range(len(p.rows)):
        h, w = p.drawn[n].shape[:2]
        s = h / 1600
        for k in range(24):
            x, y = (w - (962.2 - 78 * (k % 12)) * s, (873.3 + 78 * (k // 12 * 2)) * s) if n < 5 else ((23.8 + 78 * (k % 12)) * s, (186 + 156 * (k // 12)) * s)
            box = [round(x), round(y), round(78 * s) * (1 + k % 2), round(78 * s)]
            places.append([n, *box, spot.empty(p.drawn[n][box[1]:box[1] + box[3], box[0]:box[0] + box[2]])])
    black = p.add(1920, 1080)
    dots = p.add(1920, 1080, ["dots", 0, 0, 1920, 1080, 0, 60, 1, 0])
    ground = p.add(1920, 1080, ["rough", 8, 10, 3])
    for n, size in ((black, (1, 1)), (dots, (2, 2)), (ground, (2, 2))):
        ask(n, 1500, 700, size)
        opened(n)
    ask(black, 330, 450, (1, 1), [(291, 364, 81, 162)])
    faint = p.add(1920, 1080, *[[*x[:5], 16, 15, 14] if x[0] == "fill" and x[5] == 52 else x for x in grid_of(1920 - 962.2 * .675, 873.3 * .675, 12, 5, 78 * .675, ITEMS, 5)[0]], base=ground)
    opened(faint)
    for w, h in ((1024, 768), (800, 600), (640, 1080)):         # windows that are not made for the game's bag
        n = p.add(w, h, ["rough", 8, 10, 3])
        opened(n)
        ask(n, w - 60, h - 60, (1, 1))
    places += [[n, 1000, 700, 52, 104, spot.empty(p.drawn[n][700:804, 1000:1052])] for n in (black, dots, ground)] + [[black, 5, 5, 0, 9, spot.empty(p.drawn[black][5:14, 5:5])]]
    return {"scenes": p.rows, "finds": finds, "bags": bags, "empty": places}


# ---------- the campaign map ----------
CROWD = ["Boss", "BossDone", "Boss", "QuestionMark", "QuestionMarkDone", "RareMonster", "RareMonsterDone"]


def map_strokes(symbols, h):
    """A made-up map: rough ground with symbols from the game on it."""
    z = h / 720
    n = round(136 * mapreader.SCALE * z)
    return [["rough", 12, 20, 4]] + [["stamp", "map", name, n, n, "lanczos", round((90 + i % 12 * 90) * z), round((90 + i // 12 * 90) * z)] for i, name in enumerate(symbols)]


def campaign(part=0, parts=1):
    rows = []

    def ask(h, symbols):
        rgb = draw(h * 16 // 9, h, map_strokes(symbols, h))
        first = []
        got = mapreader.find(rgb, early=first.append)
        def marks(g):
            return [[m["kind"], m["open"], near(m["x"], 3), near(m["y"], 3), near(m["r"], 3)] for m in g["marks"]]
        assert not got or marks(first[0]) == marks(got)
        rows.append([h, symbols, total(rgb), got and [got["act"], marks(got)]])
    todo = [(h, CROWD + ["BossUpgrade", "BossUpgradeDone", "Act1_UnaLute", "BossUpgrade"]) for h in (1080, 1440, 2160)]
    todo += [(1080, CROWD + ["QuestionMarkUpgradeDone", "Act3_SnakePotionRed", "BossUpgradeDone"]), (720, CROWD + ["QuestionMarkUpgrade", "Act4_GoddessOfJustice"]), (1080, CROWD), (1080, []), (900, CROWD[:2])]
    todo += [(1080, CROWD + s["open"] + s["done"]) for s in mapreader.table()["symbols"].values()]
    plain = [n for n in mapreader.table()["marks"] if not any(n in s[k] for s in mapreader.table()["symbols"].values() for k in s)]
    todo += [(720, CROWD + [n]) for n in plain[::6]]
    for h, symbols in todo[part::parts]:
        ask(h, symbols)
    return rows


def maps():
    from concurrent.futures import ProcessPoolExecutor
    with ProcessPoolExecutor(3) as pool:
        got = list(pool.map(campaign, range(3), [3] * 3))
    return {"maps": [got[i % 3][i // 3] for i in range(sum(map(len, got)))]}


def lists():
    rows, r = [], iter(dice(31, 20000).tolist())
    t = mapreader.table()
    for i in range(150):
        act = [None, *t["acts"]][i % (len(t["acts"]) + 1)]
        here = t["acts"].get(act, [])
        kinds = sorted({b["symbol"] for b in here if b["symbol"]}) or ["boss"]
        marks = [[kinds[next(r) % len(kinds)], next(r) % 2 == 0] for _ in range(next(r) % 7)]
        known = {b["name"]: ("done", "open", "away")[next(r) % 3] for b in here if i % 3 and next(r) % 3 == 0}
        title, out, note = mapreader.summary({"act": act, "marks": [{"kind": k, "open": o} for k, o in marks]}, known)
        rows.append([act, marks, known, title, [[s, [b["name"] for b in here].index(n)] for s, n, *_ in out], note])
    return {"lists": rows, "table": {"symbols": list(t["symbols"]), "marks": len(t["marks"]), "acts": {str(a): [[b["name"], b["area"], b["reward"], b["symbol"], b["zone"]] for b in v] for a, v in t["acts"].items()}}}


# ---------- what to look at when ----------
def sights():
    """Small grey pictures: a level, and a patch of another one [x0, y0, x1, y1, level]."""
    from watcher import ConsoleSight, MapSight
    r = iter(dice(41, 60000).tolist())

    def small(look):
        w, h, level, patches = look
        a = np.full((h, w), level, np.float32)
        for x0, y0, x1, y1, v in patches:
            a[y0:y1, x0:x1] = v
        return a

    def walk(n):
        """Looks at a sight that rests, flickers and changes."""
        level, patches, out = 20, [], []
        for _ in range(n):
            k = next(r) % 12
            if k == 0:
                level = next(r) % 120
            elif k == 1:
                patches = [[next(r) % 20, next(r) % 10, 20 + next(r) % 20, 10 + next(r) % 14, next(r) % 200]]
            elif k == 2:
                patches = patches[:1] + [[3, 3, 5, 5, next(r) % 200]]
            elif k == 3:
                patches = []
            out.append([40 if next(r) % 60 else 41, 24, level, [list(q) for q in patches]])
        return out
    runs = []
    for i in range(12):
        looks, now, want, sight = walk(45), 3.0, [], MapSight()
        for x in looks:
            now = near(now + (.45, .22, .9)[next(r) % 3], 2)
            got = sight.look(small(x), now)
            shown = got == "read" and next(r) % 3 > 0
            if shown:
                sight.shown = True
            want.append([now, {None: 0, "gone": 1, "read": 2}[got], shown])
        runs.append(["map", 0, looks, want])
    for i in range(14):
        rest = (1.5, .4)[i % 2]
        looks, now, want, sight = walk(45), 10.0, [], ConsoleSight(rest)
        for x in looks:
            now = near(now + (.22, .25, .6)[next(r) % 3], 2)
            again = next(r) % 15 == 0
            want.append([now, again, sight.look(small(x), now, again)])
        runs.append(["console", rest, looks, want])
    return {"runs": runs}


def watch():
    """A whole evening in small: what the watcher tells while these pictures follow each other."""
    import watcher
    p, w, h = Scenes(), 1280, 720
    s = h / 1600
    z, size = reader._glyphs(), float(reader._glyphs()["size"])

    def title(where, text):
        x, y, a, b = reader.title_box(where, w, s)
        k = size / (reader.TITLE_PX[text] * s)
        return [["fill", x, y, x + a, y + b, 170, 140, 90], ["title", text, near(reader.TITLE_PX[text] * s, 4), near(x + (a - z[text].shape[1] / k) / 2, 3), near(y + (b - z[text].shape[0] / k) / 2, 3), 40, 28, 12]]
    k = s / .9
    plaque = [["stamp", "plaque", e, round(75 * k), round(56 * k), "bicubic", round(w / 2 + at * k), round(8 * k)] for e, at in (("left", -185), ("right", 110))]
    field = p.add(w, h, ["rough", 8, 10, 1])
    moved = p.add(w, h, ["rough", 8, 10, 2])
    tab_ = lambda n, seed: ["tab", n, 0, s, seed]
    clean = lambda: ["fill", 0, 60, 443, 536, 10, 9, 9]
    stash1 = p.add(w, h, clean(), tab_(0, 5), *title("stash", "Stash"), base=field)
    stash2 = p.add(w, h, ["fill", 60, 200, 200, 330, 7, 7, 7], base=stash1)
    stash3 = p.add(w, h, clean(), tab_(1, 6), *title("stash", "Stash"), base=field)
    guild = p.add(w, h, clean(), tab_(0, 9), *title("stash", "Guild Stash"), base=field)
    plain = p.add(w, h, clean(), *title("stash", "Stash"), base=field)
    at = lambda *strokes: p.add(w, h, ["fill", 0, 0, w, h, 14, 14, 14], *button(h, (24, 20, 17), 131)[1:], *title("temple", "Temple Console"), *strokes)
    console1 = at(["counter", "9/60", 0.0])
    console2 = at(["counter", "3/60", 0.0], ["fill", 300, 200, 420, 330, 150, 90, 60])
    console3 = at(["counter", "3/60", 0.0], ["fill", 700, 300, 900, 380, 90, 120, 60])
    world = p.add(w, h, *plaque, base=moved)
    act = p.add(w, h, *map_strokes(CROWD + ["BossUpgrade", "Act1_UnaLute"], h), *plaque)      # the map is a panel, with its plaque
    act2 = p.add(w, h, *map_strokes(CROWD + ["QuestionMarkUpgradeDone", "Act3_SnakePotionRed"], h), *plaque)
    full = p.add(w, h, *map_marks(h, [(False, True, 20, 0)]), base=field)
    grey = p.add(w, h, *map_marks(h, [(False, False, 22, 0)]), base=field)
    # (picture, or None when the game is not in front; how often; what is set from outside)
    story = [(None, 2, ""), (field, 1, ""), (moved, 2, ""), (stash1, 3, ""), (stash2, 2, "mouse"), (stash1, 3, ""), (stash3, 3, ""), (field, 3, ""), (guild, 3, ""), (moved, 1, ""), (plain, 2, ""), (field, 1, ""),
             (plain, 1, ""), (moved, 3, ""), (console1, 9, ""), (console2, 9, ""), (console3, 5, "fresh"), (console3, 8, "again"), (console3, 4, "no console"), (field, 1, "console"), (console1, 6, ""), (None, 2, ""),
             (console1, 3, ""), (act, 6, ""), (moved, 1, ""), (act2, 5, ""), (act2, 3, "no map"), (act2, 4, "map"), (world, 3, ""), (field, 1, "beacons"), (moved, 1, ""), (full, 4, ""), (grey, 4, ""),
             (full, 3, ""), (world, 1, ""), (grey, 3, ""), (stash1, 3, "small move"), (moved, 2, ""), (full, 2, ""), (act, 12, ""), (moved, 2, ""), (console1, 5, "no console"),
             (console2, 5, ""), (None, 1, "")]
    looks = [(n, what if i == 0 else "") for n, many, what in story for i in range(many)]
    told, asked, now, steps = [], [], {"i": 0, "t": 50.0, "x": 100, "y": 40}, []
    watching = watcher.Watcher()

    def begin():
        """Before each look: what the rest of the program does."""
        n, what = looks[now["i"]]
        if what == "fresh":
            watching.fresh = True
        elif what == "again":
            watching.again = True
        elif what in ("no console", "console"):
            watching.want_console = what == "console"
        elif what in ("no map", "map"):
            watching.want_map = what == "map"
        elif what == "beacons":
            watching.beacons = crystals.Beacons()
        elif what == "small move":
            now["x"] += 7
        now["cursor"] = (now["x"] + 90, now["y"] + 130) if what == "mouse" else (5, 5)

    class Clock:
        perf_counter = monotonic = staticmethod(lambda: now["t"])

        @staticmethod
        def sleep(pause):
            steps.append([looks[now["i"]][0], looks[now["i"]][1], near(now["t"], 3), near(pause, 3), list(told), list(asked)])
            told.clear()
            asked.clear()
            now["t"] += max(pause, .05) + .03
            now["i"] += 1
            if now["i"] == len(looks):
                watching.running = False
            else:
                begin()

    def rect():
        n = looks[now["i"]][0]
        return None if n is None else (now["x"], now["y"], w, h)

    def grab(x, y, a, b):
        asked.append(f"{a}x{b}")            # each look at the screen costs the game some time
        rgb, x, y = p.drawn[looks[now["i"]][0]], x - now["x"], y - now["y"]
        return rgb[y:y + b, x:x + a].copy()

    def stash_told(st):
        row = state_row(st)
        told.append("stash none" if st is None else f"stash {row[0]} {near(row[1], 2)} {near(row[2], 2)} {sum(i is not None for i in row[3])} {sum(i if isinstance(i, int) else i[1] for i in row[3] if i is not None)} {row[4]} {row[5]} {row[6]} {int(st['guild'])}".replace("None", "-"))
    watching.game.connect(lambda r: told.append("game none" if r is None else "game %d %d %d %d" % r))
    watching.stash.connect(stash_told)
    watching.stash_open.connect(lambda on: told.append(f"stash open {int(on)}"))
    watching.console.connect(lambda got: told.append(f"console {total(got[0])} {got[1][0]}"))
    watching.console_open.connect(lambda on: told.append(f"console open {int(on)}"))
    watching.crystals.connect(lambda a, b, c: told.append(f"crystals {a} {b} {'-' if c is None else int(c)}"))
    watching.crystal_won.connect(lambda: told.append("won"))
    watching.panel.connect(lambda on: told.append(f"panel {int(on)}"))
    watching.vault.connect(lambda name: told.append(f"vault {name}"))
    watching.campaign.connect(lambda got: told.append("map none" if got is None else f"map {got['act'] or '-'} " + " ".join(f"{m['kind']}{int(m['open'])}" for m in got["marks"])))
    # the text reader of Windows is not in here: the name is made of the picture it would get
    def vault(rgb):
        part = luma(rgb[int(h * .04):int(h * .86)]).astype("uint8")
        watching.vault.emit(f"box{zlib.adler32(part.tobytes())}")
    begin()
    with mock.patch.object(watcher, "time", Clock), mock.patch.object(watching, "_read_vault", vault), \
            mock.patch.multiple(watcher.screen, game_rect=rect, grab=grab, cursor=lambda: now["cursor"]):
        reader._nudge.clear()
        watcher._looks.clear()
        watching._watch()
    return {"scenes": p.rows, "steps": steps}


GROUPS = {"stash": stash, "numbers": numbers, "titles": titles, "icons": icons, "console": console, "beacons": beacons, "panels": panels,
          "spots": spots, "maps": maps, "lists": lists, "sights": sights, "watch": watch}


def turns(w, h, page, beacons, runs):
    """How long whole turns of the watcher take without the copying of the screen; page(x) is the picture a look at x gets.
    Returns (milliseconds of each turn, pictures asked for in the last one)."""
    import watcher
    from types import SimpleNamespace
    watching, began, ms, asked = watcher.Watcher(), [0.0], [], [0]
    watching.beacons = beacons

    def grab(x, y, a, b):
        asked[0] += 1
        return page(x)[y:y + b, x:x + a].copy()

    def game_rect():
        began[0], asked[0] = time.perf_counter(), 0
        watcher._looks.clear()
        return 0, 0, w, h

    def sleep(_):
        ms.append((time.perf_counter() - began[0]) * 1000)
        watching.running = len(ms) < runs
    clock = SimpleNamespace(perf_counter=time.perf_counter, monotonic=time.monotonic, sleep=sleep)
    with mock.patch.object(watcher.screen, "grab", grab), mock.patch.object(watcher.screen, "game_rect", game_rect), mock.patch.object(watcher.screen, "cursor", lambda: (0, 0)), mock.patch.object(watcher, "time", clock):
        watching._watch()
    return ms, asked[0]


def times():
    """The looks of times.blood in Python, on the same pictures. The first time of each makes its patterns."""
    from watcher import StashReader

    def clock(what, runs, f):
        ms = []
        for _ in range(runs):
            t = time.perf_counter()
            said = f()
            ms.append((time.perf_counter() - t) * 1000)
        print(f"{what}: {sorted(ms)[runs // 2]:.3f} ms, first {ms[0]:.3f} ms  {said}", flush=True)
    for h in (1080, 1440, 2160):
        w, s, k = h * 16 // 9, reader.scale_for(h), h / 1080
        pw, ph, size = round(665 * k), round(803 * k), round(crystals.ICON * s)
        p = draw(w, h, [["rough", 8, 10, 1], ["png", "currency_a", pw, ph, 0, 0], ["stamp", "beacon", "full", size, size, "box", w - 180 * h // 1600, 215 * h // 1600],
                        ["stamp", "beacon", "full", size, size, "box", w // 2 + 60 * h // 1600, 755 * h // 1600], ["counter", "12/60", 0.0]])
        panel, field = p[:ph, :pw], p[ph:, w // 2:]
        clock(f"{h} stash, first look", 5, lambda: (StashReader().look(panel, s) or {}).get("tab"))
        r = StashReader()
        clock(f"{h} stash, next looks", 5, lambda: (r.look(panel, s) or {}).get("tab"))
        clock(f"{h} no stash there", 5, lambda: StashReader().look(field, s))
        x, y, a, b = reader.title_box("stash", w, s)
        clock(f"{h} one title", 10, lambda: reader.title_score(luma(p[y:y + b, x:x + a]), "Stash", s))
        for name, cx, cy, reach in (("small", w - 211.1 * s, 210 * s, 196), ("large", w / 2, 775.6 * s, 150), ("large again,", w / 2, 775.6 * s, 290)):
            half = round(reach * s + crystals.ICON * s / 2)
            left, top = round(cx) - half, round(cy) - half
            part = p[top:top + 2 * half, left:left + 2 * half]
            clock(f"{h} beacons, {name} map", 20, lambda: len(crystals.beacons(part, s)))
        wild = draw(w, h, [["rough", 8, 10, 1]])
        for name, page in (("a turn without a beacon", lambda x: wild), ("a turn beside a beacon", lambda x: p if x > w * .7 else wild), ("a turn with a tab open", lambda x: p)):
            ms, asked = turns(w, h, page, crystals.Beacons(), 20)
            print(f"{h} {name}: {sorted(ms)[10]:.3f} ms, first {ms[0]:.3f} ms  {asked} pictures", flush=True)
        x, y, a, b = crystals.panel_box(w, s)
        clock(f"{h} panel", 10, lambda: crystals.panel_open(luma(p[y:y + b, x:x + a]), s))

        def read_counter():         # as the watcher does it
            low = np.zeros((h, w), np.float32)
            low[int(h * .9):] = luma(p[int(h * .9):])
            return crystals.read(low)
        clock(f"{h} counter", 5, read_counter)
        clock(f"{h} paid", 10, lambda: crystals.paid(p))
        clock(f"{h} bag open?", 10, lambda: spot.bag_open(lambda x, y, a, b: p[y:y + b, x:x + a], w, h))
        left, top = spot.grids(w, h)[0][:2]
        clock(f"{h} item under the mouse", 5, lambda: spot.find(p, (left + 100 * s, top + 100 * s), (2, 2)))
        if h == 1080:               # these take long, and the picture is made 720 high in any case
            clock(f"{h} no campaign map", 1, lambda: mapreader.find(p))
            sheet = draw(w, h, map_strokes(CROWD + ["BossUpgrade", "BossUpgradeDone", "Act1_UnaLute"], h))
            clock(f"{h} campaign map", 1, lambda: (mapreader.find(sheet) or {}).get("act"))


def main():
    if sys.argv[1:] == ["--times"]:
        return times()
    (HERE / "cases").mkdir(exist_ok=True)
    for name in sys.argv[1:] or GROUPS:
        t = time.time()
        text = json.dumps(GROUPS[name](), separators=(",", ":"), ensure_ascii=False)
        (HERE / "cases" / f"{name}.json").write_text(text, encoding="utf-8", newline="\n")
        print(f"{name}: {len(text)} bytes, {time.time() - t:.1f} s", flush=True)


if __name__ == "__main__":
    main()
