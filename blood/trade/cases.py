"""Asks the Python version what it answers, so that the tests in Blood can compare. Nothing is asked on the internet.

Run:  python cases.py [folder [how many items [another seed]]]
"""
import datetime
import hashlib
import io
import json
import random
import sys
import tempfile
import time
import zipfile
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[1]), str(HERE.parents[1] / "tests")]
import itemtext
import market
import prices
import sheet
import uniques
import update
from test_craft import PLAIN, RING
from test_market import BOW, ORB, UNIQUE, Answer, limits, listing

OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "cases"
MANY = int(sys.argv[2]) if len(sys.argv) > 2 else 45
FACTS = sheet.facts()
ASKER = market.Asker(FACTS)
dice = random.Random(int(sys.argv[3]) if len(sys.argv) > 3 else 7)


def write(name, data):
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / name).write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8", newline="\n")


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


# ---------- items ----------
def rolled(base, rarity, tiers):
    """An item as the game writes it, with modifiers this base can have."""
    pool, lines = itemtext.Pool(FACTS, base), []
    mods = [m for l in pool.ladders.values() for m in l.mods]
    for m in dice.sample(mods, min(len(mods), dice.randint(1, 6))):
        if tiers:
            lines.append(f'{{ {m.side.capitalize()} Modifier "{m.name}" (Tier: {m.tier}) — Life }}')
        for text, ranges in m.parts:
            left = iter(ranges)

            def fill(_):
                r = next(left, None)
                if r is None:
                    return "#"
                v = round(dice.uniform(*r), 0 if float(r[0]).is_integer() and float(r[1]).is_integer() else 2)
                return f"{v:g}({r[0]:g}-{r[1]:g})" if tiers else f"{v:g}"
            lines.append(itemtext.re.sub("#", fill, text))
    own = ""
    if dice.random() < .6:
        own += f"Armour: {dice.randint(5, 900)} (augmented)\n" if dice.random() < .5 else f"Evasion Rating: {dice.randint(5, 900)}\nEnergy Shield: {dice.randint(5, 300)}\n"
    if market.CATEGORY.get(pool.cls, "").startswith("weapon.") or dice.random() < .1:
        own += f"Physical Damage: {dice.randint(1, 90)}-{dice.randint(90, 300)} (augmented)\n"
        if dice.random() < .5:
            own += f"Elemental Damage: {dice.randint(1, 90)}-{dice.randint(90, 200)} (fire), {dice.randint(1, 9)}-{dice.randint(9, 200)} (lightning)\n"
        if dice.random() < .3:
            own += f"Cold Damage: {dice.randint(1, 90)}-{dice.randint(90, 1200):,}\n"
        own += f"Attacks per Second: {dice.uniform(.8, 2.2):.2f}\n"
    names = [base] if rarity in ("Normal", "Magic") else [dice.choice(("Doom Loop", "Mjölner’s “Reach”", "Kraken Song")), base]
    text = f"Item Class: {pool.cls}\nRarity: {rarity}\n" + "\n".join(names) + f"\n--------\n{own}--------\nItem Level: {dice.randint(1, 84)}\n--------\n"
    if dice.random() < .4:
        text += dice.choice(("+27% to Cold Resistance (implicit)", "+13% to all Elemental Resistances (implicit)", "+40 to maximum Life (implicit)", "+11% to Chaos Resistance (implicit)")) + "\n--------\n"
    if rarity != "Normal":
        text += "\n".join(lines) + "\n"
    if dice.random() < .2:
        text += "--------\nCorrupted\n"
    return text


def texts():
    yield from (PLAIN, RING, BOW, ORB, UNIQUE, PLAIN + "--------\nCorrupted\n", BOW.replace("\n", "\r\n"))
    yield "Item Class: Boots\nRarity: Normal\nLaced Boots\n--------\nItem Level: 82\n"
    yield "Item Class: Waystones\nRarity: Rare\nBlighted Passage\nWaystone (Tier 15)\n--------\nItem Level: 80\n--------\nMonsters deal 22% of Damage as Extra Chaos\n"
    yield "Item Class: Waystones\nRarity: Normal\nWaystone (Tier 3)\n--------\nItem Level: 68\n--------\nCorrupted\n"
    yield "Item Class: Skill Gems\nRarity: Gem\nSpark\n--------\nSpell, Projectile\nLevel: 19 (Max)\nCost: 30 Mana\n"
    yield "Item Class: Skill Gems\nRarity: Gem\nSpark\n--------\nLevel: many\nLevel: 7\n--------\nCorrupted\n"
    yield "Item Class: Support Gems\nRarity: Gem\nMartial Tempo\n--------\nAttack\n"
    yield "Item Class: Belts\nRarity: Unique\nHeavy Belt\n--------\nItem Level: 80\n--------\nUnidentified\n"
    yield "Item Class: Belts\nRarity: Unique\nMageblood\nUtility Belt\n--------\nItem Level: 80\n--------\n+(12-15) to Strength\n+33 to Dexterity\nAdds 3 to 7.5 Fire Damage to Attacks\n+0 to maximum Life\n--------\nCorrupted\n"
    yield "Item Class: Something New\nRarity: Rare\nOdd Thing\nOdd Base\n--------\nItem Level: 12\n--------\n+12 to maximum Life\n+12 to maximum Mana\n12% increased Movement Speed\n"
    yield "Item Class: Tablet\nRarity: Magic\nBrimming Breach Precursor Tablet of Omens\n--------\nItem Level: 80\n--------\n12% increased Quantity of Waystones found in Map\n"
    yield "Item Class: Jewels\nRarity: Rare\nVivid Star\nEmerald\n--------\nItem Level: 80\n--------\n+12 to maximum Life\n12% increased Evasion Rating\n"
    bases = list({FACTS["affixes"]["groups"][g][0]: b for b, (g, _) in FACTS["affixes"]["bases"].items()}.values())
    n = 0
    while True:
        base = bases[n % len(bases)] if n < len(bases) or dice.random() < .5 else dice.choice(list(FACTS["affixes"]["bases"]))
        yield rolled(base, dice.choice(("Rare", "Rare", "Rare", "Magic", "Normal")), dice.random() < .5)
        n += 1


def gear():
    out = []
    for text in texts():
        if len(out) >= MANY:
            break
        it = itemtext.parse(text, FACTS)
        c = ASKER.check(it, text, lambda n: n == "Chaos Orb")
        row = {"text": text, "item": {"cls": it.cls, "rarity": it.rarity, "name": it.name, "base": it.base, "level": it.level, "locked": it.locked, "unidentified": it.unidentified,
                                      "others": it.others, "affixes": [[a.text, a.mod.tier if a.mod else -1] for a in it.affixes]}, "kind": c.kind if c else ""}
        if c:
            row |= {"name": c.name, "base": c.base, "key": c.key, "filters": [[f.label, list(f.ids), f.value, f.on, f.own] for f in c.filters]}
            c.close = market.CLOSE[len(out) % 4]
            flip = [i for i in range(len(c.filters)) if len(out) % 3 and dice.random() < .4]
            for i in flip:
                c.filters[i].on = not c.filters[i].on
            league = dice.choice(("Fate of the Vaal", "HC Rise: Ä/1"))
            url = market.page(league, c, ASKER.exchange)
            row |= {"close": c.close, "flip": flip, "ask": market.ask(c), "key2": c.key, "league": league, "page": url if len(out) < 5 else sha(url)}
        out.append(row)
    write("gear.json", out)
    every = {}
    for g in ("pseudo", "explicit"):
        ids = {k: v for k, v in ASKER.ids[g].items()}
        every[g] = [len(ids), sha("\n".join(f"{k}={','.join(v)}" for k, v in ids.items()))]
    pages = [["L", "exchange", "Exalted Orb"], ["L", "exchange", "Chaos Orb"], ["A League", "unique", "Mjölner 𝔐 \x7f\"\\"], ["L", "exchange", "Not Traded"]]
    write("asker.json", {"every": every, "bases": len(FACTS["affixes"]["bases"]), "exchange": len(ASKER.exchange),
                         "pages": [p + [market.page(p[0], market.Check(p[1], p[2]), ASKER.exchange)] for p in pages],
                         "same": [[t, market.same(t)] for t in ("+#% to  Fire\tResistance ", "Adds 12.5 to 3. Damage", "+12 a\nb", " 1.2.3 ", "")]})


# ---------- the trade site ----------
def site():
    offers = [listing(1), listing(2.5, "divine"), listing(3, "annul"), listing(4, "some-new-orb"), None, {}, {"listing": {}}, {"listing": {"price": None}},
              listing(5, corrupted=True, explicitMods=None, craftedMods=["[A|B] and [C] [D"], desecratedMods=[{"description": "[x|y|z] [[a|b]]"}], enchantMods=["ench"], fracturedMods=["frac"], ilvl=None),
              {"listing": {"price": {"amount": 7, "currency": "mirror"}, "indexed": "yesterday", "whisper": "@somebody Hi, I would like", "account": None}},
              {"listing": {"price": {"amount": 8, "currency": "exalted"}, "indexed": "2026-02-28T23:59:59Z", "whisper": None, "account": {"name": "Ünï#1234"}}, "item": {"ilvl": 3, "implicitMods": []}}]
    keep = ("amount", "money", "when", "level", "lines", "corrupted", "seller", "message")
    out = {"offers": [[o, (lambda x: x and {k: getattr(x, k) for k in keep})(market.offer(o))] for o in offers], "limits": []}
    many = {"X-Rate-Limit-Rules": "Ip, Account", "X-Rate-Limit-Ip": "5:10:60,15:60:300,30:300:1800", "X-Rate-Limit-Account": "3:5:60"}
    for code, headers in [(200, {}), (200, limits(2)), (200, limits(4)), (200, limits(5, shut=17)), (429, {}), (429, {"Retry-After": "33"}), (429, limits(5, shut=90) | {"Retry-After": "33"}),
                          (200, many | {"X-Rate-Limit-Ip-State": "1:10:0,14:60:0,29:300:0", "X-Rate-Limit-Account-State": "1:5:0"}), (200, many | {"X-Rate-Limit-Ip-State": "1:10:0,1:60:0,29:300:0"}),
                          (200, many | {"X-Rate-Limit-Ip-State": "4:10:0", "X-Rate-Limit-Account-State": "bad"}), (200, many | {"X-Rate-Limit-Ip-State": "1:10:0,1:60", "X-Rate-Limit-Account-State": "2:5:0"})]:
        s = market.Site()
        with mock.patch.object(market.time, "monotonic", return_value=1000.0):
            s._limits("search", Answer({}, code, **headers))
        out["limits"].append([code, headers, s.free["search"] - 1000.0])
    out["pause"] = [[x, str(market.Pause(x))] for x in (.2, .5, 1.5, 2.5, 32.6, 33)]
    write("site.json", out)


# ---------- poe.ninja ----------
def ninja():
    names = [n for n in FACTS["trade"]["static"]][:60]
    pages = []
    for kind in ("Currency", "Runes", "Breach"):
        some = dice.sample(names, 14)
        items = [{"id": n.lower().replace(" ", "-"), "name": n, "image": dice.choice((None, f"https://assets.poe.ninja/{i}.png")), "detailsId": dice.choice((None, "", f"{n.lower()}-x")), "category": "Cat"} for i, n in enumerate(some)]
        items = [{k: v for k, v in i.items() if v is not None or dice.random() < .5} for i in items]
        lines = [{"id": dice.choice((i["id"],) * 6 + ("unknown",)), "primaryValue": dice.choice((None, 0, 1, round(dice.uniform(0, 3), 5), round(dice.uniform(0, 900), 2))),
                  "volumePrimaryValue": dice.choice((None, 0, dice.randint(1, 9999), 12.5)), "sparkline": dice.choice((None, {}, {"totalChange": None}, {"totalChange": round(dice.uniform(-90, 90), 2)}))} for i in items]
        lines = [{k: v for k, v in l.items() if v is not None or dice.random() < .5} for l in lines]
        page = {"core": {"primary": "exalted", "rates": {"divine": 0.0026315, "chaos": .0411}, "items": items[:5]}, "items": items[5:], "lines": lines}
        pages.append(page | ({} if kind == "Breach" else {"kind": kind}))
    b = prices.parse("L", pages)
    has = lambda d: {k: v for k, v in d.items() if v is not None}
    out = {"pages": pages, "book": {"divine": b.divine, "rates": b.rates, "images": has(b.images), "trend": has(b.trend), "more": b.more}}
    out["price"] = [[n, u, b.price(n, u)] for n in (*list(b.divine)[:4], "Nothing") for u in prices.UNITS]
    day = lambda d, rate, v=None: {"timestamp": f"2026-12-{d:02}T00:00:00Z", "rate": rate, "volumePrimaryValue": v}
    out["days"] = []
    for d in ({"pairs": []}, {"pairs": [{"id": "divine", "history": [day(29, .07, 5), day(28, .05)]}]}, {"pairs": [{"id": "divine", "history": [day(29, 1.4, 5), day(28, .5), day(27, 0), day(26, None)]}]},
              {"pairs": [{"id": "exalted", "history": [day(2, 11.5, 1), day(1, 10)]}, {"id": "divine", "history": [day(2, .3), day(1, 5)]}]},
              {"pairs": [{"id": "exalted", "history": [day(2, 11.5, 1)]}, {"id": "divine", "history": [day(2, 3, 7.5), day(2, 3, 7), day(2, 2)]}]},
              {"pairs": [{"id": "chaos", "history": [day(3, 1.5, 7)]}, {"id": "exalted", "history": []}]}, {"pairs": [{"id": "gold", "history": [day(3, 1.5, 7)]}]}):
        with mock.patch.object(prices, "_get", return_value=d):
            out["days"].append([d, prices.history("L", "Currency", "x", {"exalted": 373.7})])
    line = lambda name, base, value, **more: {"name": name, "baseType": base, "primaryValue": value, **more}
    pages = [{"core": {"primary": "divine", "rates": {"exalted": 300}}, "lines": [line("X", "Belt", 2, listingCount=5), line("X", "Runeforged Belt", 90, listingCount=500), line("X", "Belt", 50, corrupted=True, listingCount=9),
              line("X", "Belt", 3.5, listingCount=8, implicitModifiers=[{"text": "a"}], explicitModifiers=[{"text": "+(5-7) b"}, {"text": "c"}], sparkLine={"totalChange": -3.5}), line("Y", "Runemastered Bow", 1), line("Z", "Bow", 0, listingCount=3), line("W", "Bow", 7)]},
             {"core": {"primary": "exalted", "rates": {"divine": .0031}}, "lines": [line("X", "Belt", 700, listingCount=8, explicitModifiers=None), line("Mjölner", "Hammer", 12, listingCount=1, sparkLine={})]}]
    out["uniques"] = [pages, prices.parse_uniques(pages), prices.unique_facts(pages)]
    values = [None, 0, 0.00001, 0.049, 0.05, 0.25, 0.35, 1.55, 12, 310.9, 999.94, 999.95, 1000, 1234, 1250, 45678, 1e7, -3.25, -2000, -.01] + [dice.uniform(0, 10 ** dice.randint(-3, 6)) for _ in range(80)]
    out["show"] = [[v, prices.show(v)] for v in values]
    rates = {"divine": 1.0, "exalted": 380.0, "chaos": 25.0}
    out["readable"] = [[d, u, *prices.readable(d, u, rates)] for d in (.01, .5, 0, .0001, .00001, 3, .002, .05) for u in prices.UNITS]
    out["general"] = [[v, f"{v:g}", round(v, 1), round(v, 3)] for v in [0, 1, 100, 123456, 1234567, 12.5, .25, .35, 2.675, 1e-5, .00012345678, 99999.95, 999999.5] + [dice.uniform(0, 10 ** dice.randint(-6, 8)) for _ in range(80)]]
    out["sums"] = [[v, sum(v)] for v in [[.1] * n for n in range(1, 12)] + [[dice.uniform(-9, 99) for _ in range(5)] for _ in range(20)]]
    out["quote"] = [[t, prices.requests.compat.quote(t)] for t in ("Fate of the Vaal", "HC Ä/1~x_y-z.", "a+b&c=d?e#f%", "“x”")]
    out["files"] = []
    for n in ("Chaos Orb", "Mjölner's  Bite!", "Raven’s Touch (2)", "!x_y"):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(prices.requests, "get", return_value=mock.Mock(content=b"x")):
            prices.drawings({n: "https://assets.poe.ninja/x"}, Path(d))
            out["files"].append([n, next(Path(d).iterdir()).name])
    write("ninja.json", out)


# ---------- the vault ----------
def vault():
    known = list(uniques.names())
    title = [("ANCIENT RELIQUARY VAULT", 520, 550, 900, 580), ("UNIQUES VAULT", 520, 610, 700, 630)]
    small = ["Mageblood", "Mjölner", "Winter's Bite", "Glowswarm", "Agnar"]
    out = {"known": known, "small": small, "found": [], "plain": [], "names": len(known), "picture": [n for n in known if n.isascii()][3]}
    out["picture_sha"] = hashlib.sha256(uniques.picture(out["picture"])).hexdigest()

    def ask(lines, few=False):
        out["found"].append([lines, few, uniques.find(lines, small if few else known, 1440), uniques.text_of(lines)])

    def named(*texts, few=False):
        ask(title + [(t, 600, 660 + 30 * i, 1000, 680 + 30 * i) for i, t in enumerate(texts)], few)
    for t in (("Contains a Reliquary Display which holds Winter's Bite",), ("Contains a Reliquary Display which holds", "MJOLNER"), ("holds a", "Glow swarm"), ("holds a", "Magebl0od"), ("holds a", "Something Else"), ("",)):
        named(*t, few=True)
    ask([("JIQUANI'S VAULT", 520, 550, 900, 580), ("Contains a random high level Rune", 600, 660, 900, 680), ("ANCIENT RELIQUARY", 50, 460, 270, 480)], True)
    ask([("Sacrifice a Unique Item", 520, 550, 900, 580), ("holds an Agnar", 600, 660, 900, 680), ("Mageblood", 5000, 660, 5900, 680), ("Glowswarm", 600, 2660, 900, 2680)], True)
    for _ in range(max(40, MANY // 5)):                                  # names as a text reader gets them wrong
        name = list(dice.choice(known))
        for _ in range(dice.randint(0, 3)):
            i = dice.randrange(len(name))
            name[i] = dice.choice(("", " ", "l", "0", "rn", name[i].upper(), name[i] * 2))
        name = "".join(name)
        cut = name.find(" ")
        named("Contains a Reliquary Display which holds", *((name[:cut], name[cut + 1:]) if cut > 0 and dice.random() < .4 else (name,)))
    letters = [chr(c) for c in (*range(0x20, 0x250), *range(0x1E00, 0x1F00), 0xFB00, 0xFB01, 0xFB02, 0xFB03, 0xFB04, 0x2019, 0x2013, 0x2014, 0x2026, 0x2122)]
    out["plain"] = [[c, uniques.plain(f"a{c}b")] for c in letters]
    write("vault.json", out)


# ---------- the update ----------
def updates():
    url, sum_ = "https://github.com/a/b/releases/download/v1.2.0/app.zip", "sha256:" + "0f" * 32
    release = lambda tag="v1.2.0", url=url, digest=sum_: {"tag_name": tag, "assets": [{"browser_download_url": "https://github.com/a/b/other.zip", "digest": None}, {"browser_download_url": url, "digest": digest}]}
    out = []
    for r, repo, now in ((release(), "a/b", "1.1.9"), (release(), "a/b", "1.2.0"), (release(), "a/b", "1.10.0"), (release(), "other/b", "1.0.0"), (release(url="https://example.com/app.zip"), "a/b", "1.0.0"),
                         (release(digest=None), "a/b", "1.0.0"), (release(digest=sum_.upper()), "a/b", "1.0.0"), (release(tag="1.2.0"), "a/b", "1.0.0"), (release(tag="v1.2"), "a/b", "1.0.0"), (release(tag="v1.2.0-beta"), "a/b", "1.0.0"),
                         (release(tag="v2.0.0"), "a/b", "1.99.99"), (release(tag="v2.0.0", url=url.replace("1.2.0", "2.0.0")), "a/b", "1.99.99")):
        out.append([r, repo, now, update.newer(r, repo, now)])
    zips = []
    good = {"requirements.txt": "libraries", "overlay.py": "print(1)\n" * 40, "data/a b/ö.txt": "x", "data/": ""}
    for files, method, old in ((good, zipfile.ZIP_DEFLATED, "libraries"), (good, zipfile.ZIP_STORED, "libraries"), (good, zipfile.ZIP_DEFLATED, "other libraries"),
                               *((good | {bad: "x"}, zipfile.ZIP_STORED, "libraries") for bad in ("../evil.py", "C:/evil.py", "/evil.py"))):
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w", method) as z:
            for name, text in files.items():
                z.writestr(name, text)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "runtime").mkdir()
            (root / "runtime" / "requirements.txt").write_text(old)
            try:
                said = update.unpack(b.getvalue(), hashlib.sha256(b.getvalue()).hexdigest(), root)
            except RuntimeError as e:
                said = str(e)
            left = {p.relative_to(root / "app.new").as_posix(): p.read_bytes().decode() for p in (root / "app.new").rglob("*") if p.is_file()}
        zips.append([b.getvalue().hex(), old, said, left])
    write("update.json", {"newer": out, "zips": zips})


# ---------- the player's list ----------
def shelf():
    """Looks and stars at given times. The file that is left has to be the same."""
    start, steps, moved = 1798590000250, [], []                # in ms, never a whole second
    with tempfile.TemporaryDirectory() as d:
        s, now = market.Shelf(Path(d) / "items.json"), start
        ring = ASKER.check(itemtext.parse(PLAIN, FACTS), PLAIN, lambda n: False)
        for n in range(110):
            now += dice.choice((60_000, 1_799_500, 5_000_000, 40_000_000))
            what = dice.choice(("star", "note", "note", "note", "ring"))
            name = f"Item {dice.randrange(45)}" if dice.random() < .9 else "Mjölner “x”"
            price = None if dice.random() < .3 else round(dice.uniform(0, 400), 5)
            with mock.patch.object(market.time, "time", return_value=float(now * 10**6) / 1e9):          # as time.time() rounds it
                s.star(name) if what == "star" else s.note(ring if what == "ring" else market.Check("exchange", name), price)
            steps.append([now, what, name, price])
        kept = json.loads((Path(d) / "items.json").read_text(encoding="utf-8"))
        shown, now = [r["key"] for r in s.shown()], float(now * 10**6) / 1e9
        for log in ([[now - 9 * 86400, 1], [now - 3 * 86400, 10], [now, 15]], [[now, 15]], [[now - 5, 0], [now, 15]], []):
            with mock.patch.object(market.time, "time", return_value=now):
                moved.append([log, market.change(log)])
    write("shelf.json", {"steps": steps, "kept": kept, "shown": shown, "now": now, "change": moved, "ring": ring.key})


if __name__ == "__main__":
    for part in (gear, site, ninja, vault, updates, shelf):
        part()
    print({p.name: p.stat().st_size for p in OUT.glob("*.json")}, sum(p.stat().st_size for p in OUT.glob("*.json")))
