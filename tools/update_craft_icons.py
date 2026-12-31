"""Downloads the pictures of everything used for crafting and stores them in data/craft_icons.zip.

Only needed after a new league adds such items:  python tools/update_craft_icons.py
"""
import io
import json
import re
import sys
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests
from PIL import Image

sys.path.insert(0, str(Path(__file__).parent.parent))
import prices
import sheet

HOST = "https://assets.poe.ninja/"
SIZE = 80
facts = sheet.facts()
names = {n for g in facts["craft"]["groups"] for n, *_ in g["ess"]} | {b[0] for b in facts["craft"]["bones"]} | {m[0] for m in facts["craft"]["marks"]}
names |= {n for n in facts["items"] if re.search(r"^(Greater |Perfect )?(Orb of|Regal|Exalted|Chaos|Divine|Vaal Orb|Fracturing)|^Omen of|Flux$|Catalyst$|Scrap$|Whetstone$|Etcher$|^Artificer's Orb|^Hinekora", n)}
book = prices.fetch(prices.leagues()[0])
items = {n: book.images[n] for n in sorted(names) if (book.images.get(n) or "").startswith(HOST)}


def one(pair):
    name, url = pair
    try:
        r = requests.get(url, timeout=20)
        r.raise_for_status()
        im = Image.open(io.BytesIO(r.content)).convert("RGBA")
        im = im.crop(im.getbbox() or (0, 0, *im.size))
        im.thumbnail((SIZE, SIZE), Image.LANCZOS)
        out = Image.new("RGBA", (SIZE, SIZE))
        out.paste(im, ((SIZE - im.width) // 2, (SIZE - im.height) // 2))
        data = io.BytesIO()
        out.save(data, "WEBP", quality=86, method=6)
        return name, data.getvalue()
    except Exception as e:
        print("skipped", name, e)


with ThreadPoolExecutor(5) as pool:
    got = [g for g in pool.map(one, items.items()) if g]
with zipfile.ZipFile(sheet.DATA / "craft_icons.zip", "w", zipfile.ZIP_STORED) as z:
    z.writestr("names.json", json.dumps({n: f"{i}.webp" for i, (n, _) in enumerate(got)}, ensure_ascii=False))
    for i, (_, data) in enumerate(got):
        z.writestr(f"{i}.webp", data)
print(len(got), "pictures saved,", len(names) - len(got), "have none:", sorted(names - {n for n, _ in got})[:12])
