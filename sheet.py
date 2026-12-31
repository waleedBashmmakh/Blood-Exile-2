"""The cheat sheet: its facts, its pages and the search over all of them. No windows here.

The facts (data/sheet.json.gz) are read from the game's own files by tools/update_sheet.mjs, so they
belong to one version of the game. The advice (data/guide.txt) is written by hand. A page has one or more
parts, and a part is a list of rows, of pictures (Pics) and of chips (Chips); prices are filled in when it is
shown, so they are always the latest. now() puts together what fits the place the player is in.
"""
import gzip
import json
import re
from collections import defaultdict
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path

DATA = Path(__file__).parent / "data"
ITEM = re.compile(r"\{([^{}]+)\}")          # {Divine Orb} in a text: the item and its price
TABS = ("Now", "Endgame", "Mechanics", "Trials", "Craft", "Character")
GROUPS = ("Items", "Bosses", "Modifiers", "Mechanics", "Gems and terms")        # of what the search finds
MARKS = ("good", "fine", "careful", "deadly")
# how the modifiers of a waystone feel to most characters; a click on the sheet changes one
DANGER = {
    "MapPlayerMaximumResists": "deadly", "MapMonstersElementalPenetration": "deadly", "MapMonsterCritIncrease": "deadly",
    "MapMonsterDamageAsChaos": "careful", "MapMonsterSpeedIncrease": "careful", "MapPlayerRecoveryRate": "careful",
    "MapMonsterDamageAsFire": "careful", "MapMonsterDamageAsCold": "careful", "MapMonsterDamageAsLightning": "careful",
    "MapMonsterDamageIncrease": "careful", "MapMonsterElementAilmentChance": "careful", "MapPlayerCooldownRecovery": "careful"}
WHY = {
    "MapPlayerMaximumResists": "every elemental hit hurts far more", "MapMonstersElementalPenetration": "hits ignore part of your resistance",
    "MapMonsterCritIncrease": "sudden big hits", "MapMonsterDamageAsChaos": "bad with low chaos resistance; chaos removes twice as much energy shield",
    "MapMonsterSpeedIncrease": "less time to react", "MapPlayerRecoveryRate": "leech, regeneration and recharge suffer",
    "MapMonsterElementAilmentChance": "more freezes, shocks and ignites", "MapPlayerCooldownRecovery": "bad if you rely on a cooldown",
    "MapPlayerFlaskChargeGain": "bad if you live on flasks", "MapMonstersCurseEffectOnSelf": "bad for curse builds",
    "MapMonstersBaseSelfCriticalMultiplier": "bad for critical hit builds", "MapMonsterElementalResistances": "bad for elemental builds",
    "MapMonsterStunAilmentThreshold": "bad if you freeze or stun to stay safe", "MapMonsterAccuracy": "bad for evasion",
    "MapMonsterArmourBreak": "bad for armour"}
BRIEFLY = {
    "MapPlayerMaximumResists": "Lower maximum resistances", "MapMonstersElementalPenetration": "Penetration", "MapMonsterCritIncrease": "Critical hits",
    "MapMonsterDamageAsChaos": "Extra chaos", "MapMonsterSpeedIncrease": "Fast monsters", "MapPlayerRecoveryRate": "Less recovery",
    "MapMonsterDamageAsFire": "Extra fire", "MapMonsterDamageAsCold": "Extra cold", "MapMonsterDamageAsLightning": "Extra lightning",
    "MapMonsterDamageIncrease": "More damage", "MapMonsterLifeIncrease": "More life", "MapMonsterElementalResistances": "Resistant monsters",
    "MapMonsterPoisoning": "Poison", "MapMonsterBleeding": "Bleeding", "MapMonsterStunAilmentThreshold": "Hard to stun or freeze",
    "MapMonsterArmourBreak": "Armour break", "MapMonsterAccuracy": "Accuracy", "MapMonsterStunBuildup": "Stuns",
    "MapMonsterElementAilmentChance": "Ailments", "MapSpreadBurningGround": "Burning ground", "MapSpreadChilledGround": "Chilled ground",
    "MapSpreadShockedGround": "Shocked ground", "MapPlayerFlaskChargeGain": "Fewer flask charges", "MapPlayerCooldownRecovery": "Slower cooldowns",
    "MapMonstersBaseSelfCriticalMultiplier": "Your crits are weaker", "MapMonstersCurseEffectOnSelf": "Weaker curses"}


# still traded, but the 1.0.0 patch notes say they can't be found any more
GONE = {"Omen of Chaotic Rarity", "Omen of Chaotic Quantity", "Omen of Chaotic Monsters", "Omen of Chaotic Effectiveness"}


@dataclass
class Row:
    title: str
    text: str = ""
    item: str = ""              # its price stands on the right,
    times: int = 1              # for this many
    value: str = ""             # or this does
    tag: str = ""               # a small coloured word: deadly, careful, good, new …
    head: bool = False          # a heading
    go: str = ""                # leads to this page
    copy: str = ""              # a click copies this
    mark: str = ""              # a click on the tag changes it for this modifier
    page: str = ""              # filled in for the search,
    under: str = ""             # with the heading above the row
    kind: str = "Mechanics"     # the group it stands in when the search finds it
    sign: str = ""              # a drawn sign, for what has no picture
    pic: str = ""               # the picture of another item than its own
    pics: tuple = ()            # more items, as small pictures on the right
    short: str = ""             # what it says on a chip
    areas: str = ""             # a boss: where it is fought; its key: where that drops
    need: tuple = ()            # what one try takes: ways to pay, each ((how many, item), …)
    warn: tuple = ()            # what to look out for, in a word or two
    priced: bool = False        # stands with others in the order of their prices
    few: int = 0                # a heading: only so many rows are seen until the player wants more

    @cached_property
    def low(self):
        return self.title.lower(), f"{self.title} {self.text} {self.value} {self.tag} {self.under}".lower().replace("{", "").replace("}", "")


@dataclass
class Pics:
    """Items where the look says more than the name: pictures with prices, the dearest first."""
    rows: list
    few: int = 0


@dataclass
class Chips:
    rows: list


@dataclass
class Topics:
    """Pages to go to, as large chips with pictures."""
    rows: list


@dataclass
class Card:
    """All about one boss."""
    boss: object


@dataclass
class Boss(Row):
    """A boss with its key and its drops, together one row."""
    rows: list = field(default_factory=list)        # what the guide says: Key, Harder version, Fight, Drops

    def part(self, title):
        return next((r for r in self.rows if r.title == title), None)

    @property
    def drops(self):
        return ITEM.findall(self.part("Drops").text)

    @cached_property
    def low(self):
        told = " ".join(r.low[1] for r in self.rows)
        return self.title.lower(), f"{self.title} {self.text} {self.under} {told}".lower()


@dataclass
class Part:
    title: str = ""
    about: str = ""
    areas: str = ""
    blocks: list = field(default_factory=list)      # rows, Pics and Chips


@dataclass
class Page:
    id: str
    group: str                  # its tab; "-": it has no chip, only links and the search lead to it
    title: str
    about: str = ""
    pic: str = ""               # the picture on its chip
    areas: str = ""             # opens by itself in areas that fit
    parts: list = field(default_factory=list)

    @property
    def rows(self):
        return [r for part in self.parts for b in part.blocks for r in (b.rows if isinstance(b, (Pics, Chips)) else [b])]


@dataclass
class Here:
    """What the first page shows right now."""
    title: str
    about: str = ""
    blocks: list = field(default_factory=list)
    page: object = None         # its parts can be chosen as well,
    below: list = field(default_factory=list)       # and this comes after them


def plain(text):
    """A text of poe.ninja without the game's markup: [Key|shown]."""
    return re.sub(r"\[(?:[^\]|]*\|)?([^\]]*)\]", r"\1", text).replace("\n", ", ")


def facts():
    with gzip.open(DATA / "sheet.json.gz", "rt", encoding="utf-8") as f:
        return json.load(f)


SHORTER = [(re.compile(a, re.S), b) for a, b in (
    (r"^No longer drops since 1\.0\. (While .+)", lambda m: "Drops no more. " + brief(m[1])),
    (r"^While this item is active in your inventory (?:your|the) next (.+?) will (.*)", r"Next \1: \2"),
    (r"^While this item is active in your inventory (.)", lambda m: m[1].upper()),
    (r"^(Next [^:]+: )(?:not destroy)", r"\1does not destroy"), (r"^(Next [^:]+: )have ", r"\1has "), (r"^(Next [^:]+: )be ", r"\1is "),
    (r"^(Next [^:]+: )(always|only) (result|reroll)", r"\1\2 \3s"), (r"^(Next [^:]+: )(add|remove|replace|consume|upgrade|guarantee|grant|summon)\b", r"\1\2s"),
    (r"^Upgrades a Magic item to a Rare item, adding a guaranteed modifier\n", "Makes it rare. "),
    (r"^Removes a random modifi?er and augments a Rare item with a new guaranteed modifier\n", "Swaps one. "),
    (r"^Removes a random modifi?er and Augments a Rare (.+?) with a new guaranteed Crafted modifier", r"\1: swaps one"),
    (r"^Adds quality that enhances (.+?) modifiers on (.+?)\nReplaces other quality types", r"\1 modifiers on \2"),
    (r" in place of a (suffix )?modifier of your choice on", r" for one \1modifier on"), (r"  +|\n+", " · "))]


def brief(text):
    """A text of the game in few words, for one line: without what all of its kind say."""
    for a, b in SHORTER:
        text = a.sub(b, text)
    return ITEM.sub(r"\1", text)


def spoken(parts):
    """Modifier parts [[sentence with #, [[low, high], …]], …] as text with their ranges."""
    out = []
    for text, ranges in parts:
        left = iter(ranges)

        def fill(_):
            r = next(left, None)
            if r is None or r[0] == r[1]:
                return "#" if r is None else f"{r[0]:g}"
            return f"-({-r[1]:g}–{-r[0]:g})" if r[1] < 0 else f"({r[0]:g}–{r[1]:g})"
        out.append(re.sub("#", fill, text))
    return "\n".join(out)


def ladders(facts, group):
    """The modifiers of one kind of base, each as its tiers, the best first."""
    a, steps = facts["affixes"], defaultdict(list)
    for i in a["groups"][group][2]:
        m = a["mods"][i]
        steps[(m[1], m[3], tuple(p[0] for p in m[4]))].append(m)
    return [sorted(s, key=lambda m: -m[2]) for s in steps.values()]


class Sheet:
    KINDS = {"items": "Items", "bones": "Items", "waystone": "Modifiers", "tablets": "Modifiers", "chaos": "Modifiers", "sekhemas": "Modifiers", "pool": "Modifiers",
             "words": "Gems and terms", "gems": "Gems and terms", "keystones": "Gems and terms", "atlas": "Gems and terms", "instil": "Gems and terms"}
    SIGNS = {"waystone": "warn", "words": "book", "gems": "gem", "keystones": "node", "atlas": "node", "instil": "node", "troops": "person", "bonuses": "plus", "penalty": "shield"}

    def __init__(self, marks=None):
        self.facts = facts()
        self.marks = marks if marks is not None else {}     # modifier -> what the player thinks of it
        self.pages, self.order, self.bosses = {}, [], []
        self.texts = [Row(name, about, short=short, kind="Mechanics", sign="find") for name, short, _, about in SEARCHES]
        self._write_texts()
        self._read((DATA / "guide.txt").read_text(encoding="utf-8"))

    # ---------- the pages ----------
    def _read(self, text):
        page = part = last = None       # last: what a line with ! belongs to
        for n, line in enumerate(text.splitlines(), 1):
            line = line.rstrip()
            if not line or line.startswith("//"):
                continue
            sign, rest = line[0], line[1:].strip()
            if line.startswith("## "):
                last = Row(line[3:], head=True)
                part.blocks.append(last)
            elif sign == "#":
                last = page = Page(*[p.strip() for p in rest.split("|")][:5])
                part = Part()
                page.parts.append(part)
                self.pages[page.id] = page
                self.order.append(page.id)
            elif sign == "*":
                last = Part(*[p.strip() for p in rest.split("|")][:2])
                page.parts = [p for p in page.parts if p.title] + [last]
                part = last
            elif sign == "!":
                last.areas = rest
            elif sign in "=+~":
                name, _, arg = rest.partition(" ")
                rows = getattr(self, "_" + name)(arg)
                for r in rows:
                    r.kind, r.sign = self.KINDS.get(name, r.kind), r.sign or self.SIGNS.get(name, "")
                part.blocks += self._kinds(rows) if name == "pool" else rows if sign == "=" else [Pics(rows) if sign == "+" else Chips(rows)]
            elif sign == "-":
                parts = [p.strip() for p in rest.split("|")]
                title, text, right = (parts + ["", ""])[:3]
                last = row = Row(title, text.replace("\\n", "\n"))
                for word in right.split(";"):
                    key, _, val = word.strip().partition("=")
                    if key in ("go", "copy", "tag", "item"):
                        setattr(row, key, val)
                    elif key == "warn":
                        row.warn = tuple(w.strip() for w in val.split(","))
                    elif key == "need":
                        row.need = tuple(tuple((int(n or 1), item) for n, item in (re.match(r"\s*(\d*)\s*(.+?)\s*$", x).groups() for x in way.split("+"))) for way in val.split("/"))
                    elif word.strip():
                        row.value = word.strip()
                only = ITEM.fullmatch(title)
                if only:
                    row.title = row.item = only[1]
                part.blocks.append(row)
            else:
                part.blocks.append(Row("", line))
        self._bosses(self.pages["bosses"].parts[0])
        for p in self.pages.values():
            for k, part in enumerate(p.parts):
                under = ""
                for b in part.blocks:
                    for r in b.rows if isinstance(b, (Pics, Chips)) else [b]:
                        under = r.title if r.head else under
                        r.page, r.under = p.id if not k else f"{p.id}/{part.title}", "" if r.head else under or part.title

    @staticmethod
    def _kinds(rows):
        """The kinds of base as chips: those that come in several versions under the name they share."""
        by = defaultdict(list)
        for r in rows:
            by[r.title.partition(" · ")[0]].append(r)
        few = [r for name, group in by.items() if len(group) < 3 for r in group]
        for r in few:
            name, _, kind = r.title.partition(" · ")
            r.short = name if len(by[name]) == 1 else kind or name
        out = [Chips(few)]
        for name, group in by.items():
            if len(group) > 2:
                out += [Row(name, head=True), Chips(group)]
        return out

    def _bosses(self, part):
        """Each heading "name · where" with its rows becomes one boss; so does each row after the other headings."""
        out, boss = [], None
        for r in part.blocks:
            if r.head:
                name, dot, where = r.title.partition(" · ")
                boss = Boss(name, where, kind="Bosses", sign="skull", areas=r.areas) if dot else None
                out.append(boss or r)
            elif boss:
                boss.rows.append(r)
                boss.warn = boss.warn or r.warn
            else:
                place = next((a[0] for c, a in self.facts["areas"].items() if r.areas and re.search(r.areas, c)), "")
                out.append(Boss(r.title, place, kind="Bosses", sign="skull", areas=r.areas,
                                rows=[Row("Key", "", need=r.need)] * bool(r.need) + [Row("Drops", r.text)]))
        self.bosses = [b for b in out if isinstance(b, Boss)]
        for b in self.bosses:
            key = b.part("Key")
            b.need = key.need if key else ()
            b.pic = b.need[0][0][1] if b.need else ""
        part.blocks = out

    def _items(self, arg):
        """= items Ritual /Omen/ : tradeable items of one kind, dearest first when shown."""
        kind, _, rest = arg.partition("/")
        fit = re.compile(rest.rstrip("/")) if rest else None
        return [self.item(n) for n, (k, _) in self.facts["items"].items() if k == kind.strip() and (not fit or fit.search(n))]

    def item(self, n):
        text = self.facts["items"].get(n, ("", ""))[1]
        return Row(n, ("No longer drops since 1.0. " if n in GONE else "") + text, item=n, kind="Items", priced=True)

    def _waystone(self, _):
        rows = []
        for mod, name, kind, text, gives, _ in self.facts["waystone"]:
            why = WHY.get(mod, "")
            gives = ", ".join(self.short(g) for g in gives)
            rows.append(Row(text.replace("\n", ", "), f"{gives}" + (f". {why.capitalize()}." if why else ""), tag=self.mark(mod), mark=mod, short=BRIEFLY.get(mod, name)))
        return sorted(rows, key=lambda r: -MARKS.index(r.tag))

    @staticmethod
    def short(gives):
        """A reward of a waystone modifier in few words."""
        for a, b in (("more Waystones found in Area", "waystones"), ("more Rarity of Items found in this Area", "item rarity"),
                     ("more Pack size", "pack size"), ("more Effectiveness", "effectiveness"), ("more Magic and Rare Monsters", "magic and rare monsters"),
                     ("more chance of Monster Modifiers", "monster modifiers")):
            gives = gives.replace(a, b)
        n = re.search(r"[\d.]+%", gives)
        return f"+{n[0]} {re.sub(r'^.*?% ', '', gives)}" if n else gives

    def mark(self, mod):
        return self.marks.get(mod) or DANGER.get(mod, "fine")

    def next_mark(self, mod):
        now = MARKS[(MARKS.index(self.mark(mod)) + 1) % len(MARKS)]
        self.marks[mod] = now
        for p in self.pages.values():
            for r in p.rows:
                if r.mark == mod:
                    r.tag = now
                    r.__dict__.pop("low", None)
        self._write_texts()
        return now

    def _write_texts(self):
        """The search texts for the stash, after the player's marks."""
        for r, (_, _, make, about) in zip(self.texts, SEARCHES):
            r.copy = make if isinstance(make, str) else stash_search(self, make)
            r.text = f"{r.copy}\n{about}".strip() if r.copy else "No modifier is marked like that."
            r.__dict__.pop("low", None)

    def _tablets(self, _):
        rows, last = [], None
        for group, name, kind, text in sorted(self.facts["tablets"], key=lambda r: r[0]):
            if group != last:
                rows.append(Row(group if group.startswith("Any") else f"{group} Tablet", head=True))
                last = group
            rows.append(Row(text.replace("\n", ", "), "", value=kind))
        return rows

    def _chaos(self, _):
        bad = {"Reduced Recovery": "deadly", "Escalating Damage Taken": "deadly", "Volatile Fiends": "deadly", "Stalking Shade": "deadly",
               "Petrification Statues": "careful", "Enraged Bosses": "careful", "Impending Doom": "careful", "Reduced Resistances": "careful",
               "Monster Speed": "careful", "Wager of Ruin": "deadly", "Shielding Monsters": "good", "Burning Turrets": "good",
               "Shocking Turrets": "good", "Lethal Rare Monsters": "fine"}
        rows = []
        for name, steps in self.facts["chaos"]:
            text = steps[0] if len(set(steps)) == 1 else f"{steps[0]}\nAt its worst: {steps[-1]}"
            rows.append(Row(name, text.replace("  ", " "), tag=bad.get(name, "fine")))
        return sorted(rows, key=lambda r: -MARKS.index(r.tag))

    def _sekhemas(self, arg):
        return [Row(n, t.replace("\n", ". "), sign="warn" if "Aff" in arg else "plus") for n, k, t in sorted(self.facts["sekhemas"]) if k == arg]

    def _rooms(self, _):
        return [Row(n, t) for n, t in self.facts["rooms"]]

    def _content(self, _):
        return [Row(n, t.replace("\\n", ". ").replace("\n", ". ")) for n, t in sorted(self.facts["content"])]

    def _atlas(self, arg):
        rows, last = [], None
        for tree, name, text in sorted(self.facts["atlas"], key=lambda r: (r[0] != "Core tree", r[0], r[1])):
            if arg and tree != arg:
                continue
            if tree != last and not arg:
                rows.append(Row(tree, head=True))
                last = tree
            rows.append(Row(name, text.replace("\n", ". ")))
        return rows

    def _instil(self, _):
        names = self.facts["emotions"]
        rows = []
        for name, text, how, only in self.facts["instil"]:
            parts = ", ".join("{" + names[i] + "}" for i in how)
            rows.append(Row(name, f"{text.replace(chr(10), '. ')}\n{parts}", tag="amulet only" if only else "", pics=tuple(names[i] for i in how)))
        return rows

    def _keystones(self, _):
        return [Row(n, t.replace("\n", ". ")) for n, t in self.facts["keystones"]]

    def _shapes(self, _):
        names, rows = self.facts["runes"], []
        for runes, what, count, level, low, high in self.facts["shapes"]:
            title = (f"{count}× " if count > 1 else "") + what + (f" (Level {level})" if level else "")
            text = " + ".join(names[i] for i in runes) if len(set(runes)) > 1 else f"{len(runes)}× {names[runes[0]]}"
            if high < 100:
                text += f"   (area level {low}–{high})"
            rows.append(Row(title, text, item=what, times=count, priced=True))
        return rows

    def _rune_effects(self, _):
        words = dict(self.facts["words"])
        out = []
        for n in self.facts["runes"]:
            text = words.get(f"{n} Rune", "")
            if text:
                out.append(Row(n, ", ".join(t for t in text.split("\n")[1:] if t and not t.endswith("gain:") and not t.endswith("gains:"))))
        return out

    def _troops(self, arg):
        traits = self.facts["traits"]
        rows = []
        for name, side, tags, props, res, about in self.facts["troops"]:
            if side != arg:
                continue
            weak = [r.replace(" vulnerable", "") for r in res if "vulnerable" in r]
            hard = [r.replace(" resistant", "") for r in res if "resistant" in r]
            told = []
            for p in props:
                if p.startswith("Effective against"):
                    told.append(f"Double damage to {p.removeprefix('Effective against ').lower()}")
                elif p.endswith(" Damage"):         # the rules on top say what an element does
                    told.append(f"Deals {p.lower()}")
                elif p != "Grounded":               # it only repeats a resistance
                    told.append(f"{p}: {traits[p][0].lower()}{traits[p][1:]}" if p in traits else p)
            text = ". ".join(told) or about
            more = ". ".join(x for x in (f"Weak to {' and '.join(weak)}" if weak else "", f"Resists {' and '.join(hard)}" if hard and "esist" not in text else "") if x)
            rows.append(Row(name, text.rstrip(".") + (f". {more}." if more else "."), value=", ".join(tags)))
        return rows

    def _tiers(self, _):
        got = {}
        for name, level in self.facts["tiers"]:
            got.setdefault(re.sub("^(Greater|Perfect) ", "", name), {})[name.split()[0]] = level
        return [Row(base, f"Greater: only modifiers of level {t['Greater']} or higher.  Perfect: level {t['Perfect']} or higher.") for base, t in got.items()]

    def _bones(self, _):
        return [Row(n, self.facts["items"].get(n, ["", ""])[1], item=n, value=f"modifiers of level {low}+" if low else f"items up to level {high}" if high else "")
                for n, low, high in self.facts["bones"]]

    def _reforge(self, _):
        return [Row(f"3× {a}", f"makes 1× {b}", item=b, pic=a, pics=(b,)) for a, b in self.facts["reforge"]]

    def _penalty(self, _):
        steps = self.facts["penalty"]
        return [Row(f"Area level {lv}" + (f" to {steps[i + 1][0] - 1}" if i + 1 < len(steps) else " and above"), "to all elemental resistances", value=f"{p}%" if p else "0%")
                for i, (lv, p) in enumerate(steps)]

    def _words(self, _):
        return [Row(term, text) for term, text in self.facts["words"]]

    def _gems(self, arg):
        return [Row(n, t.replace("\n", " "), item=n, priced=True) for n, (k, t) in self.facts["gems"].items() if k == arg]

    def _bonuses(self, _):
        from mapreader import table
        rows = []
        for act, found in table()["acts"].items():
            rows.append(Row(f"Act {act}", head=True))
            rows += [Row(b["name"], b["area"], value=b["reward"]) for b in found]
        return rows

    def _search(self, arg):
        """Texts for the stash's own search field: those for waystones, or all."""
        return [r for r in self.texts if "aystones" in r.title or not arg]

    def _pool(self, _):
        """One click per kind of base: its page of modifiers is made when it is opened."""
        rows, seen = [], set()
        for i, (cls, tags, mods) in enumerate(self.facts["affixes"]["groups"]):
            name = self.pool_name(i)
            if name not in seen:
                seen.add(name)
                short = name.partition(" · ")[2] or name
                rows.append(Row(name, f"{len({self.facts['affixes']['mods'][m][3] for m in mods})} kinds of modifiers", go=f"pool:{i}",
                                short="All three" if short.count(" and ") > 1 else short.replace(" and ", " + ")))
        return sorted(rows, key=lambda r: r.title)

    def pool_name(self, i):
        cls, tags, _ = self.facts["affixes"]["groups"][i]
        kinds = {"str": "Armour", "dex": "Evasion", "int": "Energy Shield"}
        tag = next((t for t in tags if t.endswith("_armour")), "")
        jewel = {"strjewel": "Ruby", "dexjewel": "Emerald", "intjewel": "Sapphire"}
        base = [n for n, (g, _) in self.facts["affixes"]["bases"].items() if g == i]
        if tag:
            return f"{cls} · {' and '.join(kinds[p] for p in tag.split('_')[:-1])}"
        if cls == "Jewels":
            return f"Jewels · {jewel[tags[0]] if len(tags) == 1 else base[0]}"
        same = sum(g[0] == cls for g in self.facts["affixes"]["groups"])
        return cls if same == 1 or len(base) > 5 else f"{cls} · {base[0]}" + (f" and {len(base) - 1} more" if len(base) > 1 else "")

    def pool(self, i):
        """What can be on one kind of base: the best tier of each modifier and the item level it needs."""
        rows = {"prefix": [], "suffix": []}
        for ladder in ladders(self.facts, i):
            best = ladder[0]
            rows[best[1]].append(Row(spoken(best[4]).replace("\n", ", "),
                                     "Item level " + ", ".join(f"T{n}: {m[2]}" for n, m in enumerate(ladder[:6], 1)) + (" …" if len(ladder) > 6 else ""),
                                     value=f"{len(ladder)} tier{'s' if len(ladder) > 1 else ''}", sign="none"))
        page = Page(f"pool:{i}", "-", self.pool_name(i), "The best tier of every modifier, and the item level each tier needs.")
        page.parts = [Part(blocks=[Row("Prefixes", head=True), *rows["prefix"], Row("Suffixes", head=True), *rows["suffix"]])]
        return page

    def page(self, name):
        """The page of this name, or None. "league/Troops" is the page league too: see part()."""
        return self.pool(int(name[5:])) if name.startswith("pool:") else self.pages.get(name.partition("/")[0])

    def part(self, name):
        """The number of the part that is meant by "league/Troops"."""
        page, _, want = name.partition("/")
        return next((k for k, p in enumerate(self.pages[page].parts) if want and p.title == want), 0) if page in self.pages else 0

    def topics(self, tab):
        return [p for p in self.pages.values() if p.group == tab]

    # ---------- the search ----------
    @cached_property
    def index(self):
        """Everything that can be found: the topics, what is on them, and all items."""
        out, items = [], {}
        for p in self.pages.values():
            for k, part in enumerate(p.parts):
                title = f"{p.title}: {part.title}" if part.title else p.title
                if p.group != "-" or p.id in ("worth", "craft", "keys", "supplies", "keystones", "words"):
                    out.append(Row(title if k or not part.title else p.title, " ".join(x for x in (p.about if not k else "", part.about) if x),
                                   go=f"{p.id}/{part.title}" if k else p.id, sign="topic", pic=p.pic))
            for r in p.rows:
                if r.head or not (r.title or len(r.text) > 20):
                    continue
                if r.kind == "Items":
                    items.setdefault(r.title, r)
                else:
                    out.append(r)
        return [*items.values(), *(self.item(n) for n in self.facts["items"] if n not in items), *out]

    def search(self, words, extra=(), limit=80):
        """Rows that hold every word, the best first. extra: rows that are not on a page, such as uniques."""
        return [r for *_, r in self._ranked(words, extra)[:limit]]

    def _ranked(self, words, extra=()):
        parts = words.lower().split()
        if not parts:
            return []
        whole = " ".join(parts)
        word = re.compile(rf"\b{re.escape(whole)}")
        found, seen = [], set()
        for r in [*self.index, *extra]:
            title, text = r.low
            if all(p in text for p in parts) and (title, r.text) not in seen:
                seen.add((title, r.text))
                rank = 0 if title == whole else 1 if title.startswith(whole) else 2 if word.search(title) else 3 if all(p in title for p in parts) else 4 if whole in text else 5
                found.append((rank, len(title), r))
        found.sort(key=lambda x: x[:2])
        return found

    def groups(self, words, extra=()):
        """[(group, its rows)] for what was typed; the group with the best row stands first."""
        got = {}
        for rank, _, r in self._ranked(words, extra):
            got.setdefault(r.kind, (min(rank, 3), []))[1].append(r)
        return [(k, got[k][1]) for k in sorted(got, key=lambda k: (got[k][0], GROUPS.index(k)))]

    # ---------- where the player is ----------
    def area(self, code):
        """(name, level, act, bosses) of an area by the name the log uses, or None."""
        a = self.facts["areas"].get(code)
        return tuple(a) if a else None

    def page_for(self, code, panel=None):
        """The page that helps right here, "" for none. panel: what is open in the game, such as "temple" or a stash tab."""
        for name in (f"panel:{panel}" if panel else None, code if not safe(code) else None):
            if name:
                for p in self.pages.values():
                    if p.areas and re.search(p.areas, name):
                        return p.id
                    for part in p.parts:
                        if part.areas and re.search(part.areas, name):
                            return f"{p.id}/{part.title}"
        return ""

    def boss_at(self, code):
        """The boss that is fought here, if the guide knows it."""
        return next((b for b in self.bosses if b.areas and code and re.search(b.areas, code)), None)

    def key_from(self, code):
        """The boss whose key drops here."""
        return next((b for b in self.bosses if (k := b.part("Key")) and k.areas and code and re.search(k.areas, code)), None)

    def now(self, code, level=0, panel=None, items=(), me=None, bonuses=(), missing=(), held=None, dear=()):
        """What fits the place the player is in. code, level: from the game's log; panel: a stash tab or "temple";
        items: what that tab can hold; me: the character, or None; bonuses: [(state, name, reward)] of this area;
        missing: rows of the campaign's bonuses; held: {item: how many are in the stash}; dear: some items worth a lot."""
        area, held = self.area(code) if code else None, held or {}
        if panel == "temple":
            p = self.pages["temple"]
            return Here("Temple console", page=p)
        if panel:
            return Here(f"Stash: {panel}", "", self._tab(panel, items, held))
        if not area and not (code or "").startswith("Map") or safe(code):
            return Here(area[0] if area else "Now", "", self._home(missing, held))
        name, own, act, fought = area or ("A new map", level, 10, [])
        level = level or own
        says = [f"level {level}"] + ([f"Tier {level - 64}"] if re.match(r"Map(?!Uber|Unique)", code) and 65 <= level <= 80 else [])
        took = self.penalty(level)
        says += ([f"you are {me.level}"] if me and act < 7 else []) + ([f"resistances {took}%"] if took else [])
        boss, page = self.boss_at(code), self.pages.get(self.page_for(code).partition("/")[0])
        here = Here(name, " · ".join(says))
        if boss and boss.part("Fight"):
            here.blocks = [Card(boss)]
            return here
        rows = here.below if page and page.group == "Trials" else here.blocks
        if rows is here.below and (boss or fought):
            rows.append(Row("Who waits here", head=True))
        if boss:
            rows.append(boss)
        elif fought := [f for f in fought if f not in [b[1] for b in bonuses]]:
            rows.append(Row(" and ".join(fought), "Map boss" if act == 10 and not page else "Boss", sign="skull"))
        rows += [Row(bonus, reward, tag={"done": "have it", "open": "take it"}.get(state, ""), sign="skull" if area and bonus in area[3] else "plus") for state, bonus, reward in bonuses]
        extra = next((r for r in self.pages["supplies"].rows if r.title.lower().removeprefix("the ") == name.lower().removeprefix("the ")), None)
        if extra and act < 7:
            rows.append(Row("Supplies", f"The first chest also gives: {extra.text}", pic=extra.text, sign="plus"))
        drops = self.key_from(code)
        if drops:
            rows += [Row("A key drops here", head=True), drops]
        if page:
            here.page = page
        elif act < 7:
            rows += [Row("What you may meet", head=True), self._mechanics()]
        else:
            bad = [r for r in self.pages["waystones"].rows if r.mark and r.tag == "deadly"]
            rows += [Row("Waystone dangers", "What kills you, and texts to find the safe ones", go="waystones", sign="warn", tag="deadly")] + ([Chips(bad)] if bad else [])
            rows += [Row("Worth picking up", "Everything that stacks, by today's price", go="worth", sign="coin", pics=tuple(dear))]
            rows += [Row("What you may meet", head=True), self._mechanics()]
        return here

    def _mechanics(self):
        return Topics([Row(p.title, p.about, go=p.id, pic=p.pic) for p in self.topics("Mechanics")])

    def _home(self, missing, held):
        """In a hideout or a town: what can be fought, what can be found, what is still missing."""
        can = [(tries(b.need, held), b) for b in self.bosses if b.need]
        ready = sorted(((n, have / all, b) for (n, have, all), b in can if have), key=lambda x: (-min(x[0], 1), -x[1]))
        out = []
        if ready:
            out += [Row("Your boss keys", head=True, few=5)] + [b for *_, b in ready]
        out += [Row("Find in your stash: click to copy", head=True), Chips(self.texts)]
        if missing:
            out += [Row("Still missing in the campaign", head=True, few=4, value=str(len(missing))), *missing]
        if not ready:
            out += [Row("Look up", head=True), self._mechanics()]
        return out

    def _tab(self, panel, items, held):
        page = self.page_for(None, panel)
        p = self.pages.get(page.partition("/")[0])
        part = p and p.parts[self.part(page)]
        link = [Row(f"{p.title}: {part.title}" if "/" in page else p.title, "/" in page and part.about or p.about, go=page, pic=p.pic, sign="topic")] if p else []
        if page.startswith("waystones"):
            return list(p.parts[0].blocks)
        rows = [self.item(n) for n in items if n in self.facts["items"] or n in GONE or n in held]
        if panel == "Fragments":
            keys = [b for b in self.bosses if b.need and tries(b.need, held)[1]]
            keys.sort(key=lambda b: (-min(tries(b.need, held)[0], 1), -tries(b.need, held)[1] / tries(b.need, held)[2]))
            return ([Row("Your boss keys", head=True), *keys] if keys else []) + [Row("All keys", head=True), Pics(rows)]
        return link + (rows if panel in ("Ritual", "Abyss") else [Pics(rows)])

    def penalty(self, level):
        return next((p for lv, p in reversed(self.facts["penalty"]) if level >= lv), 0)


def safe(code):
    """Hideouts and towns."""
    return bool(code) and bool(re.match(r"\w*Hideout|CurrentTown", code) or re.search(r"_[Tt]own", code))


def tries(need, held):
    """(how often the keys in the stash are enough, how many parts of one key are there, how many it has), for the best way to pay."""
    best = (0, 0, 1)
    for way in need:
        n = min(held.get(item, 0) // many for many, item in way)
        best = max(best, (n, sum(min(held.get(item, 0), many) for many, item in way), sum(many for many, _ in way)), key=lambda b: (b[0], b[1] / b[2]))
    return best


def worth_rows(sheet, book):
    """Everything with a price, the dearest first."""
    items, gems = sheet.facts["items"], sheet.facts["gems"]

    def told(n):
        return "No longer drops" if n in GONE else brief(items[n][1]) if n in items else "Lineage Support" if n in gems else "Vault key" if "Key" in n else ""
    return [Row(n, items[n][1] if n in items and n not in GONE else told(n), item=n, kind="Items", priced=True) for n, _ in sorted(book.divine.items(), key=lambda x: -x[1])]


def stash_search(sheet, marks=("deadly",), room=250):
    """Text for the game's stash search that hides waystones with modifiers marked like this."""
    words = {"MapPlayerMaximumResists": "maximum player", "MapMonstersElementalPenetration": "penetrates", "MapMonsterCritIncrease": "critical hit chance",
             "MapMonsterDamageAsChaos": "extra chaos", "MapMonsterSpeedIncrease": "cast and movement", "MapPlayerRecoveryRate": "recovery rate of",
             "MapMonsterDamageAsFire": "extra fire", "MapMonsterDamageAsCold": "extra cold", "MapMonsterDamageAsLightning": "extra lightning",
             "MapMonsterDamageIncrease": "increased monster damage", "MapMonsterLifeIncrease": "more monster life", "MapMonsterElementalResistances": "monster elemental resist",
             "MapMonsterPoisoning": "to poison", "MapMonsterBleeding": "inflict bleeding", "MapMonsterStunAilmentThreshold": "ailment threshold",
             "MapMonsterArmourBreak": "break armour", "MapMonsterAccuracy": "accuracy", "MapMonsterStunBuildup": "stun buildup",
             "MapMonsterElementAilmentChance": "ailment application", "MapSpreadBurningGround": "ignited ground", "MapSpreadChilledGround": "chilled ground",
             "MapSpreadShockedGround": "shocked ground", "MapPlayerFlaskChargeGain": "flask charges", "MapPlayerCooldownRecovery": "cooldown recovery",
             "MapMonstersBaseSelfCriticalMultiplier": "extra damage from crit", "MapMonstersCurseEffectOnSelf": "effect of curses"}
    pick, long = [], 3
    for mod, *_ in sorted(sheet.facts["waystone"], key=lambda w: -MARKS.index(sheet.mark(w[0]))):
        w = words.get(mod)
        if w and sheet.mark(mod) in marks and long + len(w) + 1 <= room:
            pick.append(w)
            long += len(w) + 1
    return f'"!{"|".join(pick)}"' if pick else ""


SEARCHES = (        # texts for the stash's own search: (name, on a chip, the text or the marks it leaves out, what it is good for)
    ("Waystones without deadly modifiers", "Waystones: none deadly", ("deadly",), "Those you marked deadly are left dark."),
    ("Waystones without deadly or careful ones", "Waystones: only easy", ("deadly", "careful"), "Only the easy ones light up."),
    ("Waystones you can still add to", "Waystones to finish", '"rarity: (normal|magic)" "waystone"', "Normal and Magic."),
    ("Tier 14 to 16 Waystones", "Tier 14 to 16", '"tier 1[4-6]"', ""),
    ("Tablets", "Tablets", '"class: tablet"', ""),
    ("Items with an open desecrated modifier", "To reveal at the Well", '"desecrated (prefix|suffix)"', "Take them to the Well of Souls."),
    ("Gear of item level 82 and up", "Item level 82+", '"item level: 8[2-9]"', "Good to craft on: every tier can come."),
    ("Movement speed boots", "Fast boots", '"[23]\\d% increased movement"', "20% or more."),
    ("Any chaos resistance", "Chaos resistance", '"to chaos res"', ""),
    ("Fractured items", "Fractured", '"fractured"', ""))
