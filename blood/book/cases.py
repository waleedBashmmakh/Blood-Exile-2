"""Asks the Python versions and stores their answers for the tests of this package.

    python cases.py

Writes cases/sheet.json, cases/history.json and cases/tracker.json, and ../app/cases/sheet.json with every word the
Python window shows. A row is stored as a checksum of all its fields, so that every page fits in a small file.
"""
import calendar
import hashlib
import json
import random
import re
import sys
import tempfile
import time
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent))
import history
import prices
import reader
import sheet
import tracker
from mapreader import table

ACTS = [{**b, "act": int(act)} for act, rows in table()["acts"].items() for b in rows]


def short(got):
    """Without the fields that hold what the test takes for granted: 0, "", false, null and empty lists."""
    return {k: v for k, v in got.items() if v or k == "do"}


def store(name, got):
    (HERE / "cases").mkdir(exist_ok=True)
    text = json.dumps(got, ensure_ascii=False, separators=(",", ":"))
    (HERE / "cases" / name).write_text(text, encoding="utf-8", newline="\n")
    print(name, len(text.encode()))


# ---------- the sheet ----------
def record(r):
    out = [r.title, r.text, r.item, str(r.times), r.value, r.tag, "1" if r.head else "0", r.go, r.copy, r.mark, r.page, r.under, r.kind, r.sign, r.pic, "|".join(r.pics), r.short, r.areas,
           "/".join("+".join(f"{n} {i}" for n, i in way) for way in r.need), "|".join(r.warn), "1" if r.priced else "0", str(r.few)]
    if isinstance(r, sheet.Boss):
        out += [record(x) for x in r.rows]
    return "\x1f".join(out)


def flat(blocks):
    """Blocks as rows, each with the kind of its block in front."""
    out = []
    for b in blocks:
        kind = type(b).__name__
        if kind in ("Row", "Boss", "Card"):
            out.append(("Card" if kind == "Card" else "Row") + "\x1f" + record(b.boss if kind == "Card" else b))
        else:
            out.append(f"{kind}\x1f{len(b.rows)}")
            out += [record(r) for r in b.rows]
    return out


def rows(got, most=None):
    """What a list of rows is stored as: how many, one checksum of all, and four letters of one for each (or
    for the first ones), to tell which row is wrong."""
    all_ = [(r if isinstance(r, str) else record(r)).encode() for r in got]
    return {"count": len(all_), "sums": "".join(f"{zlib.crc32(r) & 0xffff:04x}" for r in all_[:most]), "sha": hashlib.sha256(b"\x1e".join(all_)).hexdigest()[:16]}


SEARCHES = ["divine orb", "whittling", "culling strike", "breachlord sac", "fire resistance maximum", "qqzzxx", "  ", "aberration", "mageblood", "chaos", "CHAOS Orb", "orb", "exalted", "omen of",
            "omen light", "sinistral", "critical hit chance", "+#%", "(level", "- ", "-", "%", "40%", "1.0", "10", "t1", "a", "e", "the", "of the", "breach", "ritual tablet", "item level 82",
            "movement speed", '"', "'", "uhtred's", "una's lute", "rune of", "greater rune", "×", "3×", "1× ", "–", "+30 spirit", "to all", "stun", "stun build", "volatile", "poison", "jewel",
            "sekhema", "trial", "key drops", "logbook", "abyss", "delirium instil", "liquid", "amulet only", "ÉTÉ", "[", "\\d", ".*", "penalty", "area level 65", "mirror", "king mists",
            "kabala clan", "{divine orb}", "omen\tof  light", "omen\u00a0of light"]


def searches(s):
    known = s.facts["items"]["Divine Orb"][1]
    extra = [sheet.Row("Mageblood", "Utility Belt. Legacy of Ruby", item="Mageblood", kind="Items"), sheet.Row("Divine Orb", known, item="twice", kind="Items"),
             sheet.Row("Chaos Ölberg", "ÉTÉ {braces} chaos", value="3", kind="Bosses"), sheet.Row("divine orbiter", "", tag="orb")]
    asked = [(w, [], 80) for w in SEARCHES] + [(w, extra, 80) for w in ("mageblood", "divine orb", "chaos", "été", "ölberg", "braces", "orb", "twice")]
    asked += [("orb", [], 3), ("orb", extra, 5000), ("e", [], 100000)]
    for w, more, limit in asked:
        groups = s.groups(w, more)
        yield {"words": w, "extra": [[r.title, r.text, r.item, r.value, r.tag, r.kind] for r in more], "limit": limit, **rows(s.search(w, more, limit), 8),
               "groups": [f"{name}|{len(got)}|{rows(got[:200], 0)['sha']}" for name, got in groups]}


def around(s, rng, code):
    """A moment as a player might have it."""
    tabs = {lay["tab"]: [x["name"] for x in lay["slots"] if x.get("name")] for lay in reader.LAYOUTS}
    keys = [i for b in s.bosses for way in b.need for _, i in way]
    panel = rng.choice([None] * 6 + ["temple", "Idols", "Unknown", *tabs]) if sheet.safe(code) else None
    boss = (s.facts["areas"].get(code) or [0, 0, 0, []])[3]
    return {"level": rng.choice((0, 0, 1, 20, 45, 64, 65, 72, 80, 81)), "panel": panel, "me": rng.choice((None, 1, 70)), "held": {k: rng.randrange(0, 7) for k in rng.sample(keys, rng.randrange(0, 9))},
            "bonuses": [list(x) for x in rng.sample([("open", "The Crowbell", "2 passive points"), ("done", "X", "y"), ("", "Z", "w")] + [("open", b, "2 passive points") for b in boss], rng.randrange(0, 3))],
            "missing": rng.choice((0, 0, 1, 5, 9)), "dear": rng.sample(["Divine Orb", "Omen of Light", "Mirror of Kalandra"], rng.randrange(0, 4))}


def places(s, codes):
    out = {}
    for c in codes:
        if s.page_for(c):
            out.setdefault(s.page_for(c), []).append(c)
    return out


def show_here(here):
    parts = [here.title, here.about, here.page.id if here.page else "", *flat(here.blocks), "below", *flat(here.below)]
    return hashlib.sha256("\x1e".join(parts).encode()).hexdigest()[:12]


def now_of(s, code, a, tabs):
    me = None if a["me"] is None else type("Me", (), {"level": a["me"]})
    missing = [sheet.Row(f"Bonus {k}", "Act 1", value="2 passive points", sign="plus") for k in range(a["missing"])]
    return show_here(s.now(code, a["level"], a["panel"], tabs.get(a["panel"], ()), me, [tuple(b) for b in a["bonuses"]], missing, a["held"], a["dear"]))


def sheet_cases():
    s = sheet.Sheet()
    tabs = {lay["tab"]: [x["name"] for x in lay["slots"] if x.get("name")] for lay in reader.LAYOUTS}
    codes = list(s.facts["areas"]) + ["Unheard_Of", "", "Sanctum_2_Foyer_1", "ExpeditionLogBook_Reef", "IncursionHubEndgame", "Hideout_x", "MapHideoutX", "X_town", "G1_Town", "MapNew", "MapUberNew", "CurrentTownX", "a-Hideout", "x_Hideout"]
    panels = ["Ritual", "temple", "Currency", "Essences", "Runes", "Soul Cores", "Abyss", "Breach", "Delirium", "Expedition", "Fragments", "none", "Augment", "Socketables", *tabs]
    rng = random.Random(5)
    every = [m[0] for m in s.facts["waystone"]]
    marks = [{}, {m: "fine" for m in every}, {m: "deadly" for m in every}, {every[0]: "", every[1]: "deadly"}]
    marks += [{m: rng.choice(sheet.MARKS) for m in every if rng.random() < .5} for _ in range(4)]
    stash = []
    for m in marks:
        x = sheet.Sheet(dict(m))
        stash.append({"marks": m, "asked": [{"which": list(w), "room": room, "text": sheet.stash_search(x, w, room)} for w, room in ((("deadly",), 250), (("deadly", "careful"), 250), (("good",), 60), ((), 250), (sheet.MARKS, 120))],
                      "rows": rows(x.texts, 3), "waystones": rows(x.pages["waystones"].rows, 3)})
    x, turned = sheet.Sheet({}), []
    for m in ["MapMonsterCritIncrease"] * 5 + [rng.choice(every) for _ in range(25)] + ["Unheard"]:
        turned.append({"mod": m, "now": x.next_mark(m), "sha": rows(x.pages["waystones"].rows)["sha"], "found": rows(x.search("critical deadly"))["sha"], "texts": rows(x.texts)["sha"]})
    names = list(s.facts["items"])[::9] + list(s.facts["gems"])[::40] + ["Vault Key", "Unheard Of", "Origin Core"] + sorted(sheet.GONE)
    divine = {n: rng.choice((1.0, .5, .01, 250.0, round(rng.random() * 9, 6))) for n in dict.fromkeys(names)}
    book = prices.Book("Test", 0.0, divine, {"divine": 1.0, "exalted": 60.0, "chaos": 100.0})
    gives = sorted({g for w in s.facts["waystone"] for g in w[4]}) + ["", "12% to thing", "no number", "5% 6% two"]
    texts = ["[Chaos]", "[Key|shown] and [Other]", "a\nb", "[|x]", "[a|b|c]", "[[x]]", "[open", "]", "[]", "[a]b]", "[a\nb|c\nd]", "plain"]
    mixed = ["{Divine Orb}", "a {b} c {d e}", "{}", "{a", "{{x}}", "}{", "{a}{b}", "x {Ö ü} y"]
    pools = [s.page(f"pool:{i}") for i in range(len(s.facts["affixes"]["groups"]))]
    asked = [r.text for p in s.pages.values() for r in p.rows] + [t for _, t in s.facts["items"].values()] + [t for _, t in s.facts["gems"].values()]
    asked += ["Next X: addx", "Next X: add", "Next : be a", "Next a: b: have c", "While this item is active in your inventory ", "While this item is active in your inventory éa", "While this item is active in your inventory the next A will", "  a   b\n\n c \nd", "{a}  {b}"]
    held = []
    for _ in range(60):
        parts = "abcd"
        need = [[(rng.randrange(1, 6), i) for i in rng.sample(parts, rng.randrange(1, 4))] for _ in range(rng.randrange(0, 4))]
        have = {i: rng.randrange(0, 12) for i in rng.sample(parts, rng.randrange(0, 5))}
        held.append({"need": [[f"{n} {i}" for n, i in way] for way in need], "held": have, "got": list(sheet.tries(need, have))})
    moments = []
    homes = [c for c in codes if sheet.safe(c)]
    special = [c for c in codes if s.page_for(c) or s.boss_at(c) or s.key_from(c)]
    for c in [None, *codes[len(s.facts["areas"]):], *rng.sample(homes, 12), *rng.sample(special, min(48, len(special))), *rng.sample(codes, 44)] + ["HideoutDivine"] * 36 + ["G1_town"] * 6:
        a = around(s, rng, c or "")
        moments.append({"code": c, **{k: v for k, v in a.items() if v}, "sha": now_of(s, c, a, tabs)})
    store("sheet.json", {
        "order": s.order,
        "pages": [{"id": p.id, "group": p.group, "title": p.title, "about": p.about, "pic": p.pic, "areas": p.areas, "parts": [{"title": q.title, "about": q.about, "areas": q.areas, **rows(flat(q.blocks), 40)} for q in p.parts]} for p in s.pages.values()],
        "pools": [{"id": p.id, "title": p.title, **rows(flat(p.parts[0].blocks), 0)} for p in pools],
        "full": [{"page": p.id, "at": i, "row": record(p.rows[i])} for p in [*s.pages.values(), *pools[::20]] if p.rows for i in (len(p.rows) // 2,)],
        "topics": {t: [p.id for p in s.topics(t)] for t in sheet.TABS},
        "parts": {n: s.part(n) for n in ("league/Troops", "league", "league/None", "none", "none/x", "sekhemas/Rooms", "waystones/Search texts")},
        "searches": list(searches(s)),
        "places": places(s, codes),               # page -> areas; every other area: ""
        "strange": codes[len(s.facts["areas"]):],
        "safe": rows([c for c in codes if sheet.safe(c)], 0),
        "fights": {c: s.boss_at(c).title for c in codes if s.boss_at(c)}, "keys": {c: s.key_from(c).title for c in codes if s.key_from(c)},
        "panels": [{"panel": p, "code": c, "page": s.page_for(c, p)} for p in dict.fromkeys(panels) for c in (None, "HideoutDivine", "Abyss_Depths1")],
        "moments": moments, "tries": held,
        "penalties": [s.penalty(lv) for lv in range(-1, 101)],
        "stash": stash, "turned": turned,
        "divine": divine, "worth": rows(sheet.worth_rows(s, book), 8),
        "brief": rows([sheet.brief(t) for t in asked[-9:]], 9), "briefs": rows([sheet.brief(t) for t in asked[:-9]], 0), "strange_texts": asked[-9:],
        "short": {g: sheet.Sheet.short(g) for g in gives},
        "plain": {t: sheet.plain(t) for t in texts},
        "items": {t: sheet.ITEM.findall(t) for t in mixed},
    })


# ---------- the window ----------
UNIT, RATES_NOW = "divine", {"divine": 1.0, "exalted": 342.0, "chaos": 13.0}


def made_price(name):
    """A price made of the name's letters; every eleventh thing has none."""
    c = zlib.crc32(name.encode())
    return None if c % 11 == 0 else ((c % 997) ** 2 + 1) / 60000


def made_trend(name):
    c = zlib.crc32(name.encode())
    return None if c % 5 == 0 else (c % 61) - 30.0


def window(s):
    """The Python window with made-up prices that writes down every word it draws."""
    import sheet_view
    files = json.loads(sheet_view.zipfile.ZipFile(HERE.parent.parent / "data" / "uniques.zip").read("names.json"))
    divine = {n: made_price(n) for n in s.facts["items"] if made_price(n)}
    book = prices.Book("Test", 0.0, divine, RATES_NOW)
    uniques = {n: made_price(n) for n in files if made_price(n)}
    said = []

    def cost(n, raw=False, times=1):
        w = divine.get(n, uniques.get(n))
        if w is None or raw:
            return w and w * times
        value, unit = prices.readable(w * times, UNIT, RATES_NOW)
        return f"{prices.show(value)} { {'divine': 'div', 'exalted': 'ex', 'chaos': 'c'}[unit]}"

    def quote(n):
        if n == "Divine Orb":
            return 1.0, (100 / (100 + made_trend("Exalted Orb")) - 1) * 100
        return (1.0, made_trend(n)) if n in divine or n in uniques else (None, None)

    class Told(sheet_view.SheetWindow):
        def _text(self, p, box, text, *more, **others):
            said.append(text)

        def _picture(self, *_):
            pass

        def _sign(self, *_):
            pass

        def _number(self, p, box, text):
            said.append(text)

        def _size(self, draw, *what):           # only to measure: nobody sees that
            n = len(said)
            tall = super()._size(draw, *what)
            del said[n:]
            return tall
    flow = sheet_view.flow
    sheet_view.flow = lambda text, *more, **others: (said.append(text), flow(text, *more, **others))[1]
    w = Told(s)
    w.said, w.price, w.quote = said, cost, quote
    w.live = lambda page: sheet.worth_rows(s, book) if page.id == "worth" else None
    rows_ = [sheet.Row(n, "Heavy Belt. +(40–60) to Strength. (20–30)% increased Stun Buildup", item=n, kind="Items") for n in files]
    w.extra = lambda: rows_
    w.style(1.0, (0, 0, 1920, 1080))
    return w


def told(w):
    """[the words of each line]: what is above the contents, and then line by line. The words are in the order of the
    alphabet, for the two versions draw the parts of a line in another order; chips are one line, for how many fit in a
    row depends on the letters. Without the small signs that a row can be opened, which does so as well."""
    from PySide6.QtGui import QPainter, QPixmap
    pm = QPixmap(1, 1)
    p = QPainter(pm)
    out, inside = [], False

    def words():
        got = sorted(x for text in w.said for x in text.split() if x not in "▾▴")
        w.said.clear()
        return got
    w.said.clear()
    w.clip = None
    w._above(p)
    out.append(words())
    for y, tall, draw, what in w.laid:
        if draw.__name__ == "_nothing":
            inside = not inside
            if inside:
                out.append([])
            continue
        draw(p, 0, tall, *what)
        if inside:
            out[-1] = sorted(out[-1] + words())
        else:
            out.append(words())
    p.end()
    return [" ".join(x) for x in out]


def some_open(w):
    """[[block, row]]: the first of each kind of thing that can be opened."""
    seen, out = set(), []
    for k, b in enumerate(w.blocks):
        kind = type(b).__name__
        for i, r in enumerate(b.rows if kind in ("Pics", "Chips") else [] if kind in ("Card", "Topics") else [b]):
            what = kind + ("/item" if r.item else "") + ("/mark" if r.mark else "") + ("/many" if "\n" in r.text else "") + ("/{" if "{" in r.text else "")
            if r.title and not r.copy and not (kind == "Chips" and r.go) and not r.head and not (r.go and (not r.text or r.sign == "topic" or not r.page)) and what not in seen:
                seen.add(what)
                out.append([k, i])
    return out[:9]


def window_cases():
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
    from PySide6.QtWidgets import QApplication
    keep = QApplication.instance() or QApplication([])
    s = sheet.Sheet()
    w = window(s)
    tabs = {lay["tab"]: [x["name"] for x in lay["slots"] if x.get("name")] for lay in reader.LAYOUTS}
    rng, out = random.Random(11), []

    def note(do, open_=True, **more):
        case = {"do": do, **more, "open": [], "title": w.title, "about": w.about}
        if open_:
            case["open"] = some_open(w)
            for k, i in case["open"]:
                b = w.blocks[k]
                w._do("open:" + w._key(b.rows[i] if type(b).__name__ in ("Pics", "Chips") else b))
        lines = told(w)
        faces = [w._picture_of(r) for r in w.blocks if type(r).__name__ in ("Row", "Boss") and r.title and not r.head]
        case.update(count=len(lines), sums="".join(f"{zlib.crc32(x.encode()) & 0xffff:04x}" for x in lines), faces=zlib.crc32("|".join(faces).encode()))
        out.append(case)
    for p in s.pages.values():
        for part in p.parts:
            w.open_now()
            w.show_page(f"{p.id}/{part.title}" if part.title else p.id)
            note("page", page=f"{p.id}/{part.title}" if part.title else p.id)
    for i in range(0, 74, 15):
        w.open_now()
        w.show_page(f"pool:{i}")
        note("page", page=f"pool:{i}")
    for words_ in ("breach", "whittling", "aberration", "omen of", "fire resistance maximum", "qqzzxx", "waystones", "mageblood", "kulemak", "supplies", "ritual"):
        w.open_now()
        w.field.setText(words_)
        note("find", words=words_)
    codes = [c for c in s.facts["areas"] if s.page_for(c) or s.boss_at(c) or s.key_from(c)]
    keys = [i for b in s.bosses for way in b.need for _, i in way]
    for c, panel in [(c, None) for c in rng.sample(codes, 26)] + [("MapRazedFields", None), ("G1_11", None), ("MapUberBoss_Monolith", None), ("G3_10", None), ("Sanctum_2", None), ("HideoutDivine", None), ("HideoutDivine", None)] + [("HideoutDivine", t) for t in [*tabs, "temple", "Idols"]]:
        held = {k: rng.randrange(1, 7) for k in rng.sample(keys + ["Divine Orb", "Omen of Whittling"], rng.randrange(0, 12))}
        missing = rng.choice((0, 5, 9))
        w.stock = lambda held=held: held
        w.here = lambda fresh=False: s.now(c, 0, panel, tabs.get(panel, ()), None, [("open", "The Crowbell", "2 passive points")] if c == "G1_11" else [], [sheet.Row(f"Bonus {k}", "Act 1", value="2 passive points", sign="plus") for k in range(missing)], held, ["Divine Orb"])
        w.open_now()
        note("now", code=c, held=held, missing=missing, **({"panel": panel} if panel else {}))
    (HERE.parent / "app" / "cases").mkdir(exist_ok=True)
    text = json.dumps({"views": out}, ensure_ascii=False, separators=(",", ":"))
    (HERE.parent / "app" / "cases" / "sheet.json").write_text(text, encoding="utf-8", newline="\n")
    print("app/cases/sheet.json", len(text.encode()), len(out), "views", sum(x["count"] for x in out), "lines")
    del keep


# ---------- the log ----------
def line(x):
    if isinstance(x, tuple):
        text = f'Generating level {x[1]} area "{x[0]}" with seed {x[2] if len(x) > 2 else 1}'
    elif isinstance(x, int):
        text = f"[INFO Client 1] : You have received {'2' if x == 2 else 'a'} Passive Skill Point{'s' if x == 2 else ''}."
    else:
        text = x
    return f"2026/12/12 10:00:00 1 a {text}\r\n".encode()


LEVEL = "[INFO Client 1] : {} (Titan) is now level {}"


def written():
    """The logs of the Python tests, and some that are hard to read. A step: ("+" adds, "=" writes anew, bytes)."""
    lines = lambda *x: ("+", b"".join(line(y) for y in x))
    yield [lines(("G1_1", 1), LEVEL.format("Me", 2), ("G1_11", 10), ("G1_13_1", 11), ("G1_town", 15), 2, 2, LEVEL.format("Me", 23), ("G2_town", 32), ("HideoutX", 65), ("G2_4_1", 22), 2,
                 "[INFO Client 1] : You have received 2 Weapon Set Passive Skill Points.", "[INFO Client 1] @From Friend: You have received 2 Passive Skill Points.", LEVEL.format("Friend", 40)),
           lines(("G5_4", 30), 2)]
    yield [lines(("G1_1", 1), LEVEL.format("Me", 2), ("G1_11", 10), ("G1_13_1", 11), ("G1_town", 15), 2), lines(("G1_1", 1), LEVEL.format("Alt", 2)), lines(LEVEL.format("Me", 14))]
    yield [lines(("G1_1", 1), LEVEL.format("Me", 2), ("G1_2", 4), ("G1_12", 9))]
    yield [("+", b'x [HTTP2] User agent: PoE poe2_production/tags/1.0.1 Windows x64\n1 [DEBUG Client 1] Generating level 10 area "G1_11" with seed 1\n'), ("+", b""),
           ("+", b'2 [DEBUG Client 1] Generating level 79 area "MapRazedFields" with se'), ("+", b"ed 2\n"), ("=", b'3 [DEBUG Client 1] Generating level 65 area "HideoutDivine" with seed 1\n')]
    yield [("+", b'Generating level 1 area "G1_1"\nx] : a\xffb (T) is now level 2\r\n'), ("+", b'Generating level 2 area "G1_\xff2" with seed 12345678901\n\n\n'), ("+", b"] : a\xffb (T) is now level 3 \t\n] : a\xffb (T) is now level 4 x\n"),
           ("+", b"] : ] : a\xffb (T) is now level 5\n] : You have received a Passive Skill Point.\n] : You have received 2 Passive Skill Point.  \n] : You have received 3 Passive Skill Points.\n] : You have received 2 Passive Skill Points\n"),
           ("+", b'Generating level  area "X"\nGenerating level 3 area ""\nGenerating level 3 area "Generating level 4 area "Y"\nGenerating level 5 area "open\nGenerating level 6 area "G1_4" with seed x\n'),
           ("+", b'poe2_production/tags/ poe2_production/tags/2.0.0b/ poe2_production/tags/\n] : a b (T) is now level 9\n] : (T) is now level 9\n] : c () is now level 9\n] : \xc3\x96l (T x) is now level 2\n'),
           ("+", b'Generating level 7 area "G2_1" ] : a\xffb (T) is now level 8\n] : a\xffb (T) is now level 9\nno end] : a\xffb (T) is now level 10'), ("=", b""), ("+", b"\n"), ("+", b'Generating level 1 area "G1_1"\n] : New (T) is now level 2')]
    # when a character was picked: the last line of a connection, and not one of the chat
    came = lambda when, text="] Async connecting to x.login.example:1": ("+", f"{when} 2253 2d9 [DEBUG Client 1{text}\n".encode())
    yield [("+", b"x] Async connecting to a\n"), came("2026/12/31 01:44:34"), ("+", b'2026/12/31 01:44:50 2254 2d9 [DEBUG Client 1] Generating level 65 area "HideoutDivine" with seed 1\n'),
           came("2026/12/31 02:00:00", "] #somebody: Async connecting to nothing"), came("2026/12/31 03:00:00"), came("at 2026/12/31 04:00:00"), ("+", b"2026/12/31 05:00:00 1 a [DEBUG Client 1] Async conn"),
           ("+", b"ecting to y\n2026/12/31 05:00:01 1 a [DEBUG Client 1] Async connecting to\n] Async connecting to z\n"), ("=", b"2026/06/30 23:59:59 ] Async connecting to y\n"), ("+", b"2026/07/01 00:00:00] Async connecting to y\n")]


def made(rng):
    """A log as three characters and a party might write it, cut into pieces anywhere."""
    zones = [b["zone"] for b in ACTS if b["zone"]] + ["G1_town", "G2_town", "G3_Town", "HideoutDivine", "MapRazedFields", "P1_1", "G4_1", "G2_1"]
    who, level, out = "Ada", 1, []
    for _ in range(rng.randrange(20, 60)):
        k = rng.random()
        if k < .06:
            who, level = rng.choice(("Ada", "Bo", "Cy")), 1
            out.append(line(("G1_1", 1)))
        elif k < .25:
            level += 1
            out.append(line(LEVEL.format(who, level)))
        elif k < .32:
            out.append(line(LEVEL.format(rng.choice(("Ada", "Bo", "Cy", "Friend")), rng.randrange(1, 90))))
        elif k < .5:
            out.append(line(rng.choice((2, 2, 2, 1))))
        elif k < .56:
            out.append(line(rng.choice(("[INFO Client 1] #chat: hi", '@From X: Generating level 80 area "MapX"', "] : AFK mode is now OFF."))))
        else:
            out.append(line((rng.choice(zones), rng.randrange(1, 80), rng.randrange(2 ** 32))))
    text, at = b"".join(out), 0
    while at < len(text):
        n = rng.choice((rng.randrange(1, 900), rng.randrange(1, 4000)))
        yield ("=" if at and rng.random() < .04 else "+", text[at:at + n])
        at += n


def character(c):
    return c and {"name": c.name, "level": c.level, "zones": c.zones, "points": [f"{z}|{n}" for z, n in c.points]}


def someone(c, seen):
    parts = [[f"{a}|{n}|{w}|{r}" for a, n, w, r in part] for part in history.missing(c, seen)]
    return {**character(c), "bonuses": history.points(c), "known": history.known(c), "missing": [[x.split("|")[1] for x in part] for part in parts], "sums": [zlib.crc32("\n".join(part).encode()) for part in parts]}


def follow(steps, folder, seen):
    log = Path(folder, "Client.txt")
    log.write_bytes(b"")
    h, p, out = history.History(log), history.Place(log), []
    for how, text in steps:
        with open(log, "ab" if how == "+" else "wb") as f:
            f.write(text)
        out.append(short({"new": how == "=", "text": text.decode("latin-1"), "changed": h.read(), "at": h.at, "zone": h.zone, "now": h.now and h.now.name, "mine": [c.name for c in h.mine],
                    "went": p.read(), "place": [p.code, str(p.level), p.version, str(p.seed), str(p.at), str(int(p.login and calendar.timegm(time.localtime(p.login))))]}))
    chars = [*h.mine, *([h.now] if h.now and not h.now.name else [])]
    return {"steps": out, "seen": seen, "characters": [someone(c, seen) for c in chars]}


def history_cases():
    rng = random.Random(7)
    names = [b["name"] for b in ACTS]
    with tempfile.TemporaryDirectory() as folder:
        logs = [follow(steps, folder, {"Beira": "done"}) for steps in written()]
        logs += [follow(made(rng), folder, {n: rng.choice(("open", "done")) for n in rng.sample(names, 12)}) for _ in range(7)]
    # characters nobody has: every mix of areas and points
    alone = []
    zones = [b["zone"] for b in ACTS if b["zone"]]
    for _ in range(12):
        c = history.Character()
        c.points = [(rng.choice(zones + ["G1_town", "G2_town", "G3_town", "G4_town", "HideoutX", "", "G", "Gx"]), rng.choice((2, 2, 2, 2, 1))) for _ in range(rng.randrange(0, 14))]
        c.zones = {z: rng.randrange(0, len(c.points) + 2) for z in rng.sample(zones, rng.randrange(0, len(zones) + 1))}
        alone.append(someone(c, {}))
    store("history.json", {"logs": logs, "alone": alone})


# ---------- the tracker ----------
RATES = {"divine": 1.0, "exalted": 100.0, "chaos": 10.0}


def ask(t):
    """Everything the window asks of a tracker."""
    out = []
    for league in ("L", "Other", "Nöne"):
        pts = [p[0] for p in t.league(league)["points"]]
        out.append({"league": league, "tabs": [[tab, repr(float(w)), repr(float(at))] for tab, w, at in t.tabs(league)], "total": float(t.total(league)), "gain": float(t.gain(league)),
                    "everything": [[n, str(c), "" if w is None else repr(float(w)), *tabs] for n, c, w, tabs in t.everything(league)],
                    "changes": [[n, str(c), "" if w is None else repr(float(w))] for n, c, w in t.changes(league)],
                    "lines": [{"unit": u, "since": float(since), "at": [float(p[0]) for p in got], "value": [float(p[1]) for p in got]}
                              for u in ("divine", "exalted", "chaos") for since in ((0, pts[len(pts) // 2], pts[-1] + 1) if pts else (0,)) for got in [t.line(league, u, since)]]})
    return out


def play(ops, folder):
    file = Path(folder, "tracker.json")
    file.unlink(missing_ok=True)
    t, out = tracker.Tracker(file), []
    for op in ops:
        kind, league = op["do"], op.get("league", "")
        done = False
        if kind == "book":
            t.set_book(prices.Book(league, 0, op["price"], op["rates"]))
        elif kind == "record":
            done = t.record(league, op["tab"], dict(op["items"]), op["now"])
        elif kind == "session":
            t.new_session(league, op["now"])
        elif kind == "clear":
            t.clear(league)
        elif kind == "reopen":
            t = tracker.Tracker(file)
        out.append(short({"do": kind, "league": league, "tab": op.get("tab", ""), "items": op.get("items", {}), "price": op.get("price", {}), "exalted": op.get("rates", {}).get("exalted"), "chaos": op.get("rates", {}).get("chaos"),
                    "now": op.get("now", 0.0), "done": done, "file": zlib.crc32(file.read_bytes()) if file.exists() else 0}))
    return {"ops": out, "text": file.read_text(encoding="utf-8") if file.exists() and len(ops) < 60 else "", "asked": ask(t)}


def rec(tab, items, now, league="L"):
    return {"do": "record", "league": league, "tab": tab, "items": items, "now": float(now)}


def prices_of(league="L", rates=RATES, **price):
    return {"do": "book", "league": league, "price": price, "rates": rates}


def tested():
    gap, day = tracker.SESSION_GAP, 86400
    start = prices_of(a=1.0, b=.5)
    yield [start, rec("Currency", {"a": 5, "b": 4}, 1000), rec("Currency", {"a": 7, "b": 2}, 2000), prices_of(a=3.0, b=.5)]
    yield [start, rec("Currency", {"a": 5}, 1000), rec("Essences", {"b": 10}, 2000)]
    yield [start, rec("Currency", {"a": 5, "b": 1}, 1000), rec("Runes", {"b": 3, "unpriced": 2}, 1100)]
    yield [start, rec("Currency", {"a": 5}, 1000), rec("Runes", {"b": 1}, 1100), rec("Currency", {"a": 3}, 1200), rec("Runes", {"b": 1, "a": 2}, 1300)]
    yield [start, rec("Currency", {"a": 5}, 1000), rec("Currency", {"a": 6}, 1000 + gap), rec("Currency", {"a": 9}, 2000 + 2 * gap), {"do": "session", "league": "L", "now": 3000.0 + 2 * gap}, {"do": "session", "league": "None", "now": 1.0}]
    yield [start, rec("Currency", {"a": 5}, 1000), rec("Currency", {"a": 50}, 1000, "Other"), {"do": "reopen"}, start, rec("Currency", {"a": 5}, 1001), {"do": "clear", "league": "L"}, {"do": "clear", "league": "L"}, rec("Currency", {"a": 1}, 1002)]
    yield [start, rec("Currency", {"a": 5}, 1000), prices_of(b=.5)]
    yield [start, *(rec("Currency", {"a": i + 1}, 1_000_000 + i * 120) for i in range(200)), rec("Currency", {"a": 1}, 1_000_000 + 30 * day)]


def random_run(rng):
    goods = ["a", "b", "Divine Orb", "Ölberg's Rune", 'quote "q" \\ \t', "漢字", "\U0001f480", "\x7f", "none"]
    now = 1_798_000_000.5
    for _ in range(28):
        k = rng.random()
        league = rng.choice(("L", "L", "L", "Other", "Nöne"))
        now += rng.choice((3, 30.25, 61, 1800.125, 3700, 23000, 90000, 700000)) * rng.random()
        if k < .2:
            rates = {"divine": 1.0, "exalted": rng.uniform(50, 900), "chaos": rng.uniform(5, 200)}
            yield {"do": "book", "league": league, "price": {g: rng.choice((1.0, .1, .00001234, 1e-7, 3e17, rng.random(), rng.uniform(1, 400))) for g in rng.sample(goods[:-1], 5)}, "rates": rates}
        elif k < .25:
            yield {"do": "session", "league": league, "now": now}
        elif k < .28:
            yield {"do": "clear", "league": league}
        elif k < .36:
            yield {"do": "reopen"}
        else:
            yield rec(rng.choice(("Currency", "Runes", "Tab 3")), {g: rng.randrange(1, 5000) for g in rng.sample(goods, rng.randrange(0, 5))}, now, league)


GOOD = '{"leagues":{"L":{"tabs":{"T":{"items":{"a":2},"when":5}},"base":{},"since":null,"points":[[4,{"T":0},1.5,2]],"more":[1]}},"other":3}'
FILES = [GOOD, " " + GOOD + "\n", "{broken", "", "{}", "[]", "null", '{"leagues":[]}', '{"leagues":{"L":{}}}', '{"leagues":{"L":{"tabs":{},"base":{},"since":null}}}', GOOD + "x", GOOD[:-1], "\ufeff" + GOOD, '{"leagues":{}}']


def files(folder):
    for text in FILES + ["\udcff" + GOOD]:
        for old in Path(folder).iterdir():
            old.unlink()
        file = Path(folder, "tracker.json")
        file.write_bytes(text.encode("utf-8", "surrogateescape"))
        t = tracker.Tracker(file)
        yield {"text": file.read_bytes().decode("latin-1") if file.exists() else text.encode("utf-8", "surrogateescape").decode("latin-1"), "aside": len(list(Path(folder).glob("tracker-unreadable-*.json"))), "kept": file.exists(), "leagues": list(t.leagues)}


def tracker_cases():
    rng = random.Random(3)
    held = []
    for _ in range(40):
        slots = [(rng.choice(("a", "b", "c", "d", None)), rng.choice((None, None, 0, 1, 7, 40))) for _ in range(rng.randrange(0, 9))]
        before, unseen = {n: rng.randrange(0, 30) for n in rng.sample("abcd", rng.randrange(0, 5))}, rng.random() < .1
        got = tracker.contents({"unseen": int(unseen), "items": dict(enumerate(slots))}, before)
        held.append({"unseen": int(unseen), "names": [n for n, _ in slots], "counts": [c for _, c in slots], "before": before, "got": got})
    with tempfile.TemporaryDirectory() as folder:
        runs = [play(list(ops), folder) for ops in tested()] + [play(list(random_run(rng)), folder) for _ in range(6)]
        store("tracker.json", {"runs": runs, "contents": held, "files": list(files(folder))})


if __name__ == "__main__":
    sheet_cases()
    window_cases()
    history_cases()
    tracker_cases()
