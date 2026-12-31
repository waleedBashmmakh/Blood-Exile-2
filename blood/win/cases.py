"""Writes what the text reader of the Python overlay reads in the test pictures, for the tests in Blood.

Run it from anywhere: python cases.py
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(ROOT))

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from uniques import Eye


def words(eye, g):
    """What Eye.read gets, and the words it does not pass on."""
    from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
    from winrt.windows.storage.streams import DataWriter
    writer = DataWriter()
    writer.write_bytes(g.tobytes())
    picture = SoftwareBitmap.create_copy_from_buffer(writer.detach_buffer(), BitmapPixelFormat.GRAY8, g.shape[1], g.shape[0])
    return [[[w.text, w.bounding_rect.x, w.bounding_rect.y, w.bounding_rect.width, w.bounding_rect.height] for w in line.words]
            for line in eye.engine.recognize_async(picture).get().lines]


def ring():
    """The picture of tests/test_craft.py: an item's text as the game writes it."""
    im = Image.new("RGB", (460, 230), (8, 8, 8))
    d, f = ImageDraw.Draw(im), ImageFont.truetype("C:/Windows/Fonts/georgia.ttf", 19)
    for k, (t, c) in enumerate((("Sapphire Ring", (255, 255, 119)), ("Item Level: 81", (127, 127, 127)), ("+127 to maximum Life", (136, 136, 255)), ("+38% to Fire Resistance", (136, 136, 255)),
                                ("+22% to Chaos Resistance", (136, 136, 255)), ("17% increased Rarity of Items found", (136, 136, 255)))):
        d.text((230 - d.textlength(t, f) / 2, 14 + 34 * k), t, c, f)
    return im


def main():
    (HERE / "cases").mkdir(exist_ok=True)
    ring().save(HERE / "cases" / "ring.png", optimize=True)
    eye, out = Eye(), []
    pictures = [ROOT / "tests" / f"{n}.png" for n in ("currency_a", "currency_b", "currency_c", "essences_tooltip")] + [HERE / "cases" / "ring.png"]
    for path in pictures:
        rgb = np.asarray(Image.open(path).convert("RGB"))
        h, w, _ = rgb.shape
        for x0, y0, x1, y1 in ((0, 0, w, h), (w // 7, h // 5, w - 11, h - 3)):      # the whole picture, and an odd part of it
            g = np.ascontiguousarray(rgb[y0:y1, x0:x1].max(axis=2))
            lines = [{"text": t, "left": l, "top": o, "right": r, "bottom": b} for t, l, o, r, b in eye.read(g)]
            for line, inside in zip(lines, words(eye, g), strict=True):
                line["words"] = [dict(zip(("text", "x", "y", "w", "h"), v)) for v in inside]
            out.append({"file": path.relative_to(ROOT).as_posix(), "x": x0, "y": y0, "w": x1 - x0, "h": y1 - y0, "lines": lines})
    (HERE / "cases" / "text.json").write_text(json.dumps({"pictures": out}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(len(out), "pictures,", sum(len(p["lines"]) for p in out), "lines,", (HERE / "cases" / "text.json").stat().st_size, "bytes")


if __name__ == "__main__":
    main()
