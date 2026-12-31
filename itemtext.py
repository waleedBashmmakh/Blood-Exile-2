"""Reads items for the crafting adviser: from the text the game copies, from a picture, and from a wish in plain words.

Knows which modifiers a base can have (Pool), what stands on an item (Item) and what the player wants (Goal).
No windows here, and nothing is sent anywhere.
"""
import difflib
import re
from collections import defaultdict
from dataclasses import dataclass, field

START = re.compile(r"\s*Item Class: ")
NUMBER = re.compile(r"[+-]?\d+(?:\.\d+)?(?:\((-?[\d.]+)[-–](-?[\d.]+)\))?")
KIND = re.compile(r"\s*\((implicit|enchant|rune|crafted|fractured|desecrated|augmented|mutated|bonded|unscalable value)\)\s*$", re.I)
SIDE = re.compile(r"\b(Prefix|Suffix|Implicit|Enhancement|Enchant|Rune|Augment|Bonded)\b", re.I)        # in the game's line about a modifier:
TIER = re.compile(r"\((?:Tier|Rank): (\d+)")                                 # { Prefix Modifier "Virile" (Tier: 2) — Life }
ABOUT = re.compile(r"(Can (only )?be |Place |Right.click|Shift.click|Used |Take this|Travel |Give |This item|Note: |Bring |Attach |Socket |A stack of|Stack )")
ELEMENTS = ("Fire", "Cold", "Lightning")
# what players want most, in this order
POPULAR = ("+# to maximum Life", "#% increased Movement Speed", "+#% to Fire Resistance", "+#% to Cold Resistance", "+#% to Lightning Resistance", "+#% to Chaos Resistance", "+# to Spirit",
           "#% increased Physical Damage", "Adds # to # Physical Damage", "#% increased Attack Speed", "#% increased Critical Hit Chance", "+#% to Critical Damage Bonus", "#% increased Spell Damage", "#% more Spell Damage",
           "+# to Level of all Spell Skills", "+# to Level of all Minion Skills", "+# to Level of all Melee Skills", "+# to Level of all Projectile Skills", "#% increased Cast Speed", "+# to maximum Energy Shield",
           "#% increased Energy Shield", "#% increased Evasion Rating", "#% increased Armour", "#% increased Rarity of Items found", "+#% to all Elemental Resistances", "+# to maximum Mana", "+# to Strength", "+# to Dexterity", "+# to Intelligence")
RES = "+#% to {} Resistance"


def key(line):
    """A line without its numbers, so it can be looked up: '+45 to maximum Life' -> '# to maximum life'."""
    return re.sub(r"\s+", " ", NUMBER.sub("#", line.replace("−", "-")).replace("+#", "#")).strip().lower()


def numbers(line):
    return [float(re.match(r"[+-]?\d+(?:\.\d+)?", m[0])[0]) for m in NUMBER.finditer(line.replace("−", "-"))]


def shown(line):
    """The line as a player reads it, without the ranges the game adds."""
    return re.sub(r"(\d)\(-?[\d.]+[-–]-?[\d.]+\)", r"\1", line)


# ---------- what a base can have ----------
@dataclass(eq=False)
class Mod:
    id: int
    name: str
    side: str
    level: int
    family: frozenset
    parts: list                 # [[sentence with #, [[low, high], …]], …]
    source: str = "roll"        # roll, essence, abyss, blood
    weight: float = 0
    lord: int = -1
    tier: int = 0               # 1 is the best; 0 for those that never roll
    vial: str = ""

    @property
    def top(self):
        """The middle of the highest numbers, to compare strengths."""
        r = [x for _, ranges in self.parts for x in ranges]
        return sum(max(abs(a), abs(b)) for a, b in r) / len(r) if r else 0

    def holds(self, values):
        """Whether these numbers can be on this modifier."""
        r = [x for _, ranges in self.parts for x in ranges]
        return len(values) == len(r) and all(min(abs(a), abs(b)) - .51 <= abs(v) <= max(abs(a), abs(b)) + .51 for v, (a, b) in zip(values, r))


@dataclass(eq=False)
class Ladder:
    """One modifier in all its strengths."""
    key: str
    side: str
    texts: tuple
    mods: list = field(default_factory=list)            # those that can roll, the best first
    special: list = field(default_factory=list)         # from Essences, bones and Bloodvials

    @property
    def text(self):
        return " / ".join(self.texts)

    def best(self, ilvl):
        return next((m for m in self.mods if m.level <= ilvl), None)


class Pool:
    def __init__(self, facts, base):
        a, c = facts["affixes"], facts["craft"]
        self.base = base
        self.group = a["bases"][base][0]
        self.cls, self.tags, ids = a["groups"][self.group]
        g = c["groups"][self.group]
        self.sure = g["sure"]                           # how many of the odds are measured, in percent
        self.most = 2 if self.cls == "Jewels" else 3    # prefixes, and as many suffixes, on a rare
        self.ladders, self.mods = {}, {}

        def add(i, source, weight=0.0, **more):
            name, side, level, family, parts = a["mods"][i]
            if i in self.mods and self.mods[i].source == "roll":
                return self.mods[i]
            m = Mod(i, name, side, level, frozenset(family.split(".")), parts, source, weight, **more)
            self.mods[i] = m
            texts = tuple(p[0] for p in parts)
            k = f"{side[0]}|" + "|".join(key(t) for t in texts)
            lad = self.ladders.setdefault(k, Ladder(k, side, texts))
            (lad.mods if source == "roll" else lad.special).append(m)
            return m
        for i, w in zip(ids, g["w"]):
            add(i, "roll", w)
        self.essences = [(name, bool(swap), [(add(i, "essence"), p) for i, p in out]) for name, swap, out in g["ess"]]
        self.abyss = [add(i, "abyss", lord=l) for i, l in g["des"]]
        self.blood = [add(i, "blood", vial=v) for i, v in g["blood"]]
        for lad in self.ladders.values():
            lad.mods.sort(key=lambda m: (-m.level, -m.top))
            for n, m in enumerate(lad.mods, 1):
                m.tier = n
        self.lines = defaultdict(list)                  # a sentence -> the modifiers it can belong to
        for lad in self.ladders.values():
            for m in lad.mods + lad.special:
                for part in m.parts:
                    self.lines[key(part[0])].append((m, lad))

    def ladder(self, mod):
        return self.ladders[f"{mod.side[0]}|" + "|".join(key(p[0]) for p in mod.parts)]

    def resistance(self, element):
        return self.ladders.get("s|" + key(RES.format(element)))


# ---------- an item ----------
@dataclass(eq=False)
class Affix:
    """A prefix or suffix that stands on the item."""
    text: str
    side: str
    mod: Mod = None             # None: not known to us
    values: list = field(default_factory=list)
    kind: str = ""              # crafted, fractured, desecrated, unrevealed, forgemark
    crafted: bool = False


@dataclass(eq=False)
class Item:
    cls: str
    rarity: str
    name: str
    base: str
    level: int = 0
    affixes: list = field(default_factory=list)
    others: list = field(default_factory=list)          # implicits, runes
    locked: str = ""            # Corrupted, Mirrored, Sanctified: nothing can be changed any more
    unidentified: bool = False
    quality: int = 0
    guess: bool = False         # read without the game's own tiers

    def same_as(self, later):
        """Whether the other can be this very item after one more step: something on it is still there."""
        mine, its = ({a.text for a in i.affixes} for i in (self, later))
        return bool(mine & its) if mine and its else not mine or self.rarity == later.rarity


def base_of(names, bases):
    if names[-1] in bases:
        return names[-1]
    return max((b for b in bases if b in names[-1]), key=len, default=names[-1])


def parse(text, facts):
    """The item in a copied text, or None if it is not one."""
    text = text.replace("\r", "")
    if not START.match(text):
        return None
    parts = [[l.strip() for l in p.strip("\n").split("\n") if l.strip()] for p in re.split(r"\n-{5,}\n?", text)]
    parts = [p for p in parts if p]
    head, names = {}, []
    for l in parts[0]:
        k, sep, v = l.partition(": ")
        if sep and k in ("Item Class", "Rarity"):
            head[k] = v
        elif not l.startswith("You cannot use this item"):
            names.append(re.sub(r"^Superior ", "", l))
    if not names:
        return None
    it = Item(head.get("Item Class", ""), head.get("Rarity", ""), names[0], base_of(names, facts["affixes"]["bases"]))
    level = re.search(r"^Item Level: (\d+)", text, re.M)
    it.level = int(level[1]) if level else 0
    q = re.search(r"^Quality[^:]*: \+?(\d+)%", text, re.M)
    it.quality = int(q[1]) if q else 0
    found, seen = [], not level
    for part in parts[1:]:
        now = None
        for l in part:
            if l in ("Corrupted", "Twice Corrupted", "Mirrored", "Sanctified"):
                it.locked = "Corrupted" if "Corrupted" in l else l
            elif l == "Unidentified":
                it.unidentified = True
            elif l.startswith("Item Level:"):
                seen = True
            elif l.startswith("{"):
                side, tier, name = SIDE.search(l), TIER.search(l), re.search(r'"([^"]+)"', l)
                now = {"side": side[1].lower() if side else "", "tier": int(tier[1]) if tier else 0, "name": name[1] if name else "", "lines": [],
                       "kind": next((w for w in ("fractured", "desecrated", "crafted") if re.search(w, l, re.I)), ""), "crafted": bool(re.search("crafted", l, re.I)), "said": True}
                found.append(now)
            elif m := re.fullmatch(r"(?:Unrevealed )?Desecrated (Prefix|Suffix)(?: Modifier)?", l, re.I):
                if now and not now["lines"]:            # the line above only announced it
                    found.remove(now)
                found.append({"side": m[1].lower(), "tier": 0, "name": "", "lines": [l], "kind": "unrevealed", "crafted": False, "said": True})
            elif re.fullmatch(r"(Greater |Perfect )?Forgemark.*|Bloodmark.*", l):
                if now and now["said"] and not now["lines"]:
                    now["lines"].append(l)
                    now["kind"] = "forgemark"
                else:
                    found.append({"side": "", "tier": 0, "name": "", "lines": [l], "kind": "forgemark", "crafted": False, "said": False})
            elif now is not None:
                if not re.match(r"\(.*\)$", l) and not ABOUT.match(l):      # reminders stand in brackets
                    now["lines"].append(KIND.sub("", l))
            elif seen and not ABOUT.match(l) and not re.match(r"[A-Z][\w' ]{2,40}: ", l) and l != "Fractured Item":
                words, l = [], l
                while kind := KIND.search(l):           # there can be several: "(implicit) (unscalable value)"
                    words.append(kind[1].lower())
                    l = KIND.sub("", l)
                word = next((w for w in words if w not in ("augmented", "unscalable value")), "")
                found.append({"side": "implicit" if word in ("implicit", "enchant", "rune", "bonded") else "", "tier": 0, "name": "", "lines": [KIND.sub("", l)],
                              "kind": word, "crafted": word == "crafted", "said": False})
    if it.base not in facts["affixes"]["bases"]:
        it.others = [shown(l) for f in found for l in f["lines"]]
        return it
    pool = Pool(facts, it.base)
    loose = []
    for f in found:
        if f["side"] and f["side"] not in ("prefix", "suffix"):
            it.others += [shown(l) for l in f["lines"]]
        elif f["said"] or f["kind"] == "forgemark":
            it.affixes.append(_named(pool, f))
        else:
            loose.append(f)
    if loose:
        it.guess = True
        it.affixes += _loose(pool, loose, it)
    return it


def _named(pool, f):
    """A modifier the game itself described with its side, name and tier."""
    lines = [shown(l) for l in f["lines"]]
    values = [v for l in f["lines"] for v in numbers(l)]
    a = Affix("\n".join(lines), f["side"], None, values, f["kind"], f["crafted"])
    if not lines or f["kind"] in ("unrevealed", "forgemark"):
        return a
    keys = {key(l) for l in f["lines"]}
    fits = [m for m, _ in pool.lines.get(key(f["lines"][0]), ()) if (not f["side"] or m.side == f["side"]) and {key(p[0]) for p in m.parts} <= keys]
    named = [m for m in fits if m.name == f["name"]] or [m for m in fits if f["tier"] and m.tier == f["tier"]] or [m for m in fits if m.holds(values)] or fits
    if named:
        a.mod = min(named, key=lambda m: (not m.holds(values), -len(m.parts), m.source != "roll"))
        a.side = a.side or a.mod.side
        a.kind = a.kind or ("desecrated" if a.mod.source == "abyss" else "")
    return a


def _loose(pool, found, it):
    """Lines without a description: find modifiers whose sentences and ranges fit, those with two sentences first."""
    left, out = list(found), []

    def take(m, lines):
        for l in lines:
            left.remove(l)
        kinds = {l["kind"] for l in lines}
        out.append(Affix("\n".join(shown(l["lines"][0]) for l in lines), m.side, m, [v for l in lines for v in numbers(l["lines"][0])],
                         next((k for k in kinds if k), "desecrated" if m.source == "abyss" else ""), "crafted" in kinds))
    many = {m.id: m for f in found for m, _ in pool.lines.get(key(f["lines"][0]), ()) if len(m.parts) > 1}
    for m in sorted(many.values(), key=lambda m: -len(m.parts)):
        rows = []
        for p in m.parts:
            rows.append(next((f for f in left if key(f["lines"][0]) == key(p[0]) and f not in rows
                              and Mod(0, "", "", 0, frozenset(), [p]).holds(numbers(f["lines"][0]))), None))
        if all(rows) and m.level <= (it.level or 100):
            alone = [any(len(o.parts) == 1 and o.level <= (it.level or 100) and o.holds(numbers(r["lines"][0])) for o, _ in pool.lines[key(r["lines"][0])]) for r in rows]
            if not all(alone) or len(found) > 6:
                take(m, rows)
    for f in list(left):
        fits = [m for m, _ in pool.lines.get(key(f["lines"][0]), ()) if len(m.parts) == 1 and m.holds(numbers(f["lines"][0]))]
        used = {s: sum(a.side == s for a in out) for s in ("prefix", "suffix")}
        fits.sort(key=lambda m: (m.source != "roll", used[m.side] >= pool.most, m.level > (it.level or 100), m.tier))
        if fits:
            take(fits[0], [f])
    for f in left:                                              # two modifiers added together, or one we do not know
        near = pool.lines.get(key(f["lines"][0]))
        out.append(Affix(shown(f["lines"][0]), near[0][0].side if near else "", None, numbers(f["lines"][0]), f["kind"], f["crafted"]))
    return out


# ---------- what the player wants ----------
@dataclass(eq=False)
class Goal:
    keys: tuple                 # one modifier, or several when any of them will do
    tier: int = 1               # this one or a better one
    least: float = 0            # and at least this number, 0: any
    text: str = ""              # as the player said it

    def save(self):
        return [list(self.keys), self.tier, self.least, self.text]

    def ladders(self, pool):
        return [pool.ladders[k] for k in self.keys if k in pool.ladders]

    def side(self, pool):
        return self.ladders(pool)[0].side

    def label(self, pool):
        """(the sentence with its numbers, the tier as a word)"""
        lads = self.ladders(pool)
        if len(lads) > 1:
            m = lads[0].mods[min(self.tier, len(lads[0].mods)) - 1] if lads[0].mods else None
            low = f"{min(m.parts[0][1][0]):g}% or more " if m else ""
            return low + "to any elemental resistance", f"T{self.tier}"
        lad = lads[0]
        if not lad.mods:
            m = max(lad.special, key=lambda m: m.level)
            return ranged(m.parts), {"essence": "Essence", "abyss": "Abyss", "blood": "Bloodvial"}[m.source]
        return ranged(lad.mods[min(self.tier, len(lad.mods)) - 1].parts), f"T{self.tier}"

    def met_by(self, mod, pool, values=()):
        """Whether this modifier on an item is what the player wants."""
        lad = pool.ladder(mod)
        if lad.key not in self.keys:
            return False
        if mod.source == "roll":
            return mod.tier <= self.tier
        if not lad.mods:
            return True
        want = lad.mods[min(self.tier, len(lad.mods)) - 1]
        return mod.top >= want.top - .01


def ranged(parts):
    """Modifier parts as one text with their ranges."""
    out = []
    for text, ranges in parts:
        left = iter(ranges)

        def fill(_):
            r = next(left, None)
            return "#" if r is None else f"{r[0]:g}" if r[0] == r[1] else f"{r[0]:g}–{r[1]:g}" if r[1] >= 0 else f"-{-r[1]:g}–{-r[0]:g}"
        out.append(re.sub("#", fill, text))
    return " and ".join(out)


SHORT = {   # how players write it -> the game's words
    "ms": "movement speed", "movespeed": "movement speed", "movement": "movement speed", "move": "movement", "res": "resistance", "resist": "resistance", "resists": "resistance",
    "resistances": "resistance", "reses": "resistance", "ele": "elemental", "es": "energy shield", "ev": "evasion", "eva": "evasion", "ar": "armour", "armor": "armour", "armours": "armour",
    "hp": "life", "health": "life", "lifes": "life", "max": "maximum", "dmg": "damage", "phys": "physical", "crit": "critical", "crits": "critical", "multi": "damage bonus", "multiplier": "damage bonus",
    "ias": "attack speed", "aps": "attack speed", "ics": "cast speed", "str": "strength", "dex": "dexterity", "int": "intelligence", "mf": "rarity items found", "iir": "rarity items found",
    "rarity": "rarity items found", "regen": "regeneration", "acc": "accuracy", "lvl": "level", "lvls": "level", "levels": "level", "proj": "projectile", "projectiles": "projectile", "minions": "minion",
    "spells": "spell", "skills": "skill", "flat": "adds", "inc": "increased", "incr": "increased", "attributes": "attributes", "attribute": "attributes", "atts": "attributes", "stats": "attributes", "light": "lightning", "fires": "fire",
    "rez": "resistance", "leach": "leech", "leeches": "leech", "attacks": "attack", "speeds": "speed"}
FILLER = set("a an the to of and or with on in at for want i my me please it be should have has like some good high nice big best top as plus also item least more better ideally maybe than from by "
             "tier rolls roll mod mods stat give make ring rings amulet belt gloves boots helmet weapon".split())
LIGHT = set("to of and all your you with # #% % increased maximum rating per second from by the a in on is for non reduced chance total global".split())
ALL_RES = re.compile(r"\b(?:any |some |random |triple |double |tri |dual )?(?:ele(?:mental)? )?res(?:ist(?:ance)?s?|es)?\b", re.I)


def _tokens(text):
    words = re.findall(r"#%|%|#|[a-z']+", text.lower())
    out = []
    for w in words:
        out += SHORT.get(w, w).split()
    return out


def _stem(w):
    return w[:-1] if len(w) > 4 and w.endswith("s") and not w.endswith("ss") else w


def score(words, lad, percent, value):
    """How well what the player wrote fits a modifier; 0: not at all."""
    want = {_stem(w) for w in words if w not in FILLER and w not in ("#", "%", "#%")}
    if not want:
        return 0
    text = {_stem(w) for w in _tokens(" ".join(lad.texts))}
    hit = sum(1 if w in text else .8 if any(len(w) > 2 and t.startswith(w) or len(t) > 3 and w.startswith(t) for t in text) else 0 for w in want)
    if hit < len(want) * .67 or hit < .8:
        return 0
    extra = sum(1 for t in text if t not in want and t not in LIGHT and t not in ("#", "%", "#%"))
    s = hit / len(want) * 10 - extra * 1.1 - (len(lad.texts) - 1) * 1.5
    isp = "#%" in " ".join(lad.texts)
    if percent is not None:
        s += .9 if isp == percent else -.9
    if value and lad.mods:
        lows = [min(abs(a), abs(b)) for m in lad.mods for _, r in m.parts for a, b in r[:1]]
        s += .8 if min(lows) <= value <= lad.mods[0].top * 1.3 else -1.5
    if "increased" in want and "increased" not in text:
        s -= .5
    if len(lad.texts) == 1 and lad.texts[0] in POPULAR:
        s += .6
    if not lad.mods:
        s -= .8                                                 # what can also roll is more likely meant
    return s


def suggestions(text, pool, ilvl=100, most=12):
    """The modifiers that fit what has been typed, the most likely first."""
    words = _tokens(re.sub(r"\bt(?:ier)?\s?\d+\+?|\d+(?:\.\d+)?", " ", text.lower()))
    value = next((float(x) for x in re.findall(r"(?<![\w.])\d+(?:\.\d+)?", re.sub(r"\bt(?:ier)?\s?\d+", " ", text.lower()))), 0)
    percent = True if "%" in text else None
    found = [(score(words, l, percent, value), l) for l in pool.ladders.values() if not l.texts[0].startswith("Bears the Mark")]
    found = [(s, l) for s, l in found if s > 3]
    found.sort(key=lambda f: (-round(f[0], 1), len(f[1].texts), -sum(m.weight for m in f[1].mods)))
    return found[:most]


def usual_tier(lad, ilvl=100):
    """What a player means who names no strength: one of the good ones that this item level allows."""
    n = len(lad.mods)
    return max(3 if n >= 6 else 2 if n >= 3 else 1, min((m.tier for m in lad.mods if m.level <= ilvl), default=1))


def same(ranges, span):
    """Whether these are the numbers a modifier can have."""
    return len(ranges) == len(span) and all(abs(min(abs(a), abs(b)) - low) < .06 and abs(max(abs(a), abs(b)) - high) < .06 for (a, b), (low, high) in zip(ranges, span))


def tier_for(lad, value):
    """The weakest tier that can reach a number, or 0 if none can."""
    for m in reversed(lad.mods):
        r = m.parts[0][1]
        if r and max(sum(abs(x[1]) for x in r) / len(r), sum(abs(x[0]) for x in r) / len(r)) >= value - .01:
            return m.tier
    return 0


def _spread(text):
    """'fire and cold res' -> 'fire res, cold res'."""
    kinds = r"(?:fire|cold|light(?:ning)?|chaos)"
    joined = re.compile(rf"\b({kinds}(?:\s*(?:,|/|&|\+|and)\s*{kinds})+)\s*(res\w*)((?:\s*(?:t\d+|\d+%?))?)", re.I)

    def each(m):
        return ", ".join(f"{k} res{m[3]}" for k in re.findall(kinds, m[1], re.I))
    return joined.sub(each, text)


def settled(goals):
    """'Any resistance' beside a named one means another one: takes the named out of the choice."""
    named = {g.keys[0] for g in goals if len(g.keys) == 1}
    out = []
    for g in goals:
        if len(g.keys) > 1:
            g.keys = tuple(k for k in g.keys if k not in named)
            if not g.keys:
                continue
        out.append(g)
    loose = [g for g in out if len(g.keys) > 1]
    if loose and len(loose) >= len(loose[0].keys):          # as many as there are: each gets its own
        for g, k in zip(loose, loose[0].keys):
            g.keys = (k,)
        out = [g for g in out if g not in loose[len({x.keys for x in loose}):]]
    for g in [g for g in out if len(g.keys) == 1]:
        if sum(o.keys == g.keys for o in out) > 1:
            out.remove(g)
    return out


def wish(text, pool, ilvl=100):
    """Turns plain words into goals. Returns (goals, the parts that were not understood)."""
    goals, lost = [], []
    text = re.sub(r"(\d),(\d{3})\b", r"\1\2", _spread(text))
    rough = [p.strip(" .:-*•\t") for p in re.split(r"[,;\n]|\s\+\s|\s\|\s", text)]
    clauses = []
    for p in rough:
        if not p:
            continue
        halves = [h.strip() for h in re.split(r"\s(?:and|&|with|plus)\s", p) if h.strip()]
        whole = suggestions(p, pool, ilvl, 1)
        if len(halves) > 1 and all(_res_count(h) or suggestions(h, pool, ilvl, 1) for h in halves) and not (whole and whole[0][0] >= 9):
            clauses += halves
        else:
            clauses.append(p)
    used = set()
    for c in clauses:
        t = re.search(r"\bt(?:ier)?\s?(\d+)\b", c, re.I)
        tier = int(t[1]) if t else 1 if re.search(r"\b(best|top|perfect|highest|max(?:imum)? roll)\b", c, re.I) else 0
        many = _res_count(c)
        if not many and re.search(r"\ball\b", c, re.I) and ALL_RES.search(c) and "chaos" not in c.lower() and not suggestions(c, pool, ilvl, 1):
            many = 3                                            # this base has no single modifier for it
        if many:
            lads = [l for l in (pool.resistance(e) for e in ELEMENTS) if l]
            if not lads:
                lost.append(c)
                continue
            nums = [float(x) for x in re.findall(r"\d+", re.sub(r"\bt(?:ier)?\s?\d+|\b[1-6]\s?x?\s+(?=(?:\w+\s+)?res)|(?<=[a-z])\s+x?\s?[1-6]\b", " ", c, flags=re.I))]
            free = [l for l in lads if l.key not in used]
            for n in range(min(many, 3)):
                want = min(tier or (tier_for(lads[0], nums[0]) if nums else 0) or usual_tier(lads[0], ilvl), len(lads[0].mods))
                if many >= 3 and n < len(free):
                    goals.append(Goal((free[n].key,), want, nums[0] if nums else 0, c))
                    used.add(free[n].key)
                elif many < 3:
                    goals.append(Goal(tuple(l.key for l in lads), want, nums[0] if nums else 0, c))
            continue
        found = [(s, l) for s, l in suggestions(c, pool, ilvl) if l.key not in used]
        # a word in a long sentence is no wish, and one that fits many modifiers alike is a question
        if found and (found[0][0] < 5.6 or sum(round(s, 1) == round(found[0][0], 1) for s, _ in found) > 2):
            lost.append(c)
            continue
        if not found:
            if set(_tokens(c)) - FILLER - {"#", "%"}:
                lost.append(c)
            continue
        lad = found[0][1]
        used.add(lad.key)
        goals.append(goal_from_words(lad, c, tier, ilvl))
    return settled(goals), lost


def _res_count(c):
    """How many elemental resistances are meant without saying which: '2 res' -> 2, 'fire res' -> 0."""
    if re.search(r"\b(fire|cold|light\w*|chaos|all|max\w*|pen\w*|minion\w*)\b", c, re.I) or not ALL_RES.search(c):
        return 0
    if len(set(_tokens(re.sub(r"\d+", "", c))) - FILLER - {"resistance", "elemental", "any", "random", "triple", "double", "tri", "dual", "x", "t", "%", "+", "each"}) > 0:
        return 0
    if re.search(r"\b(triple|tri)\b", c, re.I):
        return 3
    if re.search(r"\b(double|dual)\b", c, re.I):
        return 2
    m = re.search(r"\b([1-6])\s?x?\s+(?:\w+\s+)?res|\bres\w*\s+x?\s?([1-6])\b", c, re.I)
    return min(3, int(m[1] or m[2])) if m else 1


def goal_from_words(lad, text, tier=0, ilvl=100):
    """One modifier with the strength the words name: 'life 120', 'life t2'."""
    plain = re.sub(r"\bt(?:ier)?\s?\d+\+?", " ", text, flags=re.I)
    value = next((float(x) for x in re.findall(r"(?<![\w.])\d+(?:\.\d+)?", plain)), 0)
    pair = re.search(r"(\d+(?:\.\d+)?)\s*(?:to|-|–)\s*(\d+(?:\.\d+)?)", plain)
    if pair and lad.mods and len(lad.mods[0].parts[0][1]) == 2:
        value = (float(pair[1]) + float(pair[2])) / 2
    by = tier_for(lad, value) if value else 0
    if not tier:
        tier = by or (1 if value else usual_tier(lad, ilvl))
    return Goal((lad.key,), max(1, min(tier, len(lad.mods) or 1)), value if by and not pair else 0, text)


def goals_from_item(item, pool):
    """The modifiers of another item as the wish for this one. Returns (goals, what this base cannot have)."""
    goals, lost = [], []
    for a in item.affixes:
        if not a.mod:
            if a.kind not in ("unrevealed", "forgemark"):
                lost.append(a.text.replace("\n", " / "))
            continue
        lad = pool.ladders.get(f"{a.mod.side[0]}|" + "|".join(key(p[0]) for p in a.mod.parts))
        if not lad:
            lost.append(a.text.replace("\n", " / "))
        elif lad.mods:
            same = next((m for m in lad.mods if m.id == a.mod.id), None) or next((m for m in reversed(lad.mods) if m.top >= a.mod.top - .01), lad.mods[0])
            goals.append(Goal((lad.key,), same.tier, 0, a.text))
        else:
            goals.append(Goal((lad.key,), 1, 0, a.text))
    return goals, lost


TAGGED = re.compile(r"^\s*(?:[PST]\s?\d{1,2}\b[\s:.\-]*|\[[^\]]*\]\s*|[•·*]\s*)+")


def clean(line):
    """A line read from a picture, with the usual misreadings put right."""
    line = TAGGED.sub("", line.replace("—", "-").replace("–", "-").replace("’", "'"))
    line = re.sub(r"\s+(?:\[?[PST]\s?\d{1,2}\]?|\[[^\]]*\])\s*$", "", line)                # a tier written on the right
    line = re.sub(r"(\d%?)\s*[(\[]\s*[\d.]+\s*-\s*[\d.]+\s*[)\]]", r"\1", line)             # the range beside a number
    line = re.sub(r"(?<=\d)[Oo](?=[\d%])|(?<=\d)[Oo]\b", "0", line)
    line = re.sub(r"(?<![A-Za-z])[lI|](?=\d)|(?<=\d)[lI|](?=[\d%])", "1", line)
    line = re.sub(r"(\d)\s+%", r"\1%", line)
    line = re.sub(r"\[?\(?\d+(?:\.\d+)?\s*[-–]\s*\d+(?:\.\d+)?\)?\]?\s*$", "", line) if re.search(r"[a-z]{3}.*\s[\[(]", line) else line
    return line.strip()


SPAN = re.compile(r"(?<![\d%.])(?<!\d )([+-]?)[(\[]\s*(\d+(?:\.\d+)?)\s*-\s*(\d+(?:\.\d+)?)\s*[)\]](?=%|\s*[A-Za-z])")


def unspan(line):
    """Item databases and crafting simulators show what a modifier can be, "(110-154)% increased", instead of a number.
    Returns (the line with the middle of each, [(low, high) of every number in it] or None when it has no such range)."""
    line, spans = line.replace("—", "-").replace("–", "-").replace("−", "-"), []

    def middle(m):
        low, high = float(m[2]), float(m[3])
        spans.append((low, high))
        return f"{m[1]}{(low + high) / 2:g}"
    plain = SPAN.sub(middle, line)
    if not spans:
        return line, None
    every, left = [], spans[:]
    for v in map(abs, numbers(plain)):
        every.append(left.pop(0) if left and abs(v - sum(left[0]) / 2) < 1e-6 else (v, v))
    return plain, every


def goals_from_lines(lines, pool, implicit=()):
    """Goals from the lines of a picture. implicit: what the base has by itself, which stands above the rest. Returns (goals, how many lines looked like a modifier but were not understood)."""
    plain, implicit = [unspan(l) for l in lines], set(implicit)
    spans, lines = [s for _, s in plain], [clean(l) for l, _ in plain]
    known, goals, lost, used, i = list(pool.lines), [], 0, set(), 0
    whole = {" ".join(k.split("|")[1:]): l for k, l in pool.ladders.items()}

    def look(text):
        k = key(text)
        if k in pool.lines:
            return k
        near = difflib.get_close_matches(k, known, 1, .84)
        return near[0] if near and near[0].count("#") == k.count("#") else None
    while i < len(lines):
        step, k, line = 1, None, lines[i]
        if re.search(r"[A-Za-z]{3}", line):
            if i + 1 < len(lines):                      # a long one goes on in the next line
                k = look(line + " " + lines[i + 1])
                if k:
                    step, line = 2, line + " " + lines[i + 1]
            k = k or look(line)
        if k in implicit and not goals:
            implicit.discard(k)
            i += step
            continue
        if k:
            values = numbers(line)
            fits = pool.lines[k]
            span = spans[i] if step == 1 else (spans[i] or spans[i + 1]) and [*(spans[i] or [(v, v) for v in map(abs, numbers(lines[i]))]), *(spans[i + 1] or [(v, v) for v in map(abs, numbers(lines[i + 1]))])]
            # with the whole range there is no doubt which one it is
            exact = [(m, l) for m, l in fits if span and any(key(t) == k and same(r, span) for t, r in m.parts)]
            # two sentences of one modifier under each other
            pair = [(m, l) for m, l in fits if len(m.parts) > 1 and i + step < len(lines) and look(lines[i + step]) in {key(p[0]) for p in m.parts} - {k}]
            single = [(m, l) for m, l in fits if len(m.parts) == 1]
            held = [(m, l) for m, l in single if m.holds(values)]
            mate = pair and look(lines[i + step])
            sure = [m for m, _ in pair if (m, pool.ladder(m)) in exact]
            alone = [m for m, _ in exact if len(m.parts) == 1]
            if alone and not sure:
                m = alone[0]
            elif sure:
                m = sure[0]
                step += 1
            elif pair and (not held or all(len(m.parts) > 1 for m, _ in pool.lines[mate])):         # or the second line never stands alone
                more = [m for m, l in pair if m.holds(values + numbers(lines[i + step]))]
                m = min(more or [m for m, _ in pair], key=lambda m: m.level)
                step += 1
            elif held:
                m = min((m for m, _ in held), key=lambda m: (m.source != "roll", m.level))
            elif single:
                lad = max((l for _, l in single), key=lambda l: len(l.mods))
                m = lad.mods[(tier_for(lad, abs(values[0])) or 1) - 1] if lad.mods and values else (lad.mods or lad.special)[0]
            else:
                m = None
            if m:
                lad = pool.ladder(m)
                if lad.key in used:         # the same twice: the first was the implicit of the base
                    goals = [g for g in goals if g.keys != (lad.key,)]
                used.add(lad.key)
                goals.append(Goal((lad.key,), m.tier or 1, 0, line))
        elif re.search(r"\d", line) and re.search(r"\b(to|increased|adds|reduced|gain|level|regen\w*)\b", line, re.I) and not re.search(r"(level|quality|armour|evasion|shield|requires)[^a-z]*:|item level|requires", line, re.I):
            lost += 1
        i += step
    # the first line of a tooltip is often the implicit of the base: it goes when there are too many
    for side in ("prefix", "suffix"):
        while sum(g.side(pool) == side for g in goals) > pool.most:
            goals.remove(next(g for g in goals if g.side(pool) == side))
    return goals, lost


def read_picture(rgb):
    """The lines of text in a picture (height, width, 3), read by Windows itself, offline."""
    import numpy as np
    from PIL import Image
    from uniques import Eye
    g = Image.fromarray(np.asarray(rgb, np.uint8).max(axis=2))         # coloured letters on black become bright ones
    k = min(2.0 if g.height < 900 else 1.0, 2500 / max(g.size))
    if k != 1:
        g = g.resize((max(1, round(g.width * k)), max(1, round(g.height * k))), Image.LANCZOS)
    rows = []
    for text, left, top, right, bottom in sorted(Eye().read(np.asarray(g)), key=lambda r: (r[2] + r[4]) / 2):
        middle, tall = (top + bottom) / 2, bottom - top
        # one line in two pieces; what stands further away belongs to something else
        same = next((r for r in rows if abs(r[0] - middle) < tall * .5 and max(left - r[3], r[2] - right) < tall * 1.6), None)
        if same:
            same[1].append((left, text))
            same[2], same[3] = min(same[2], left), max(same[3], right)
        else:
            rows.append([middle, [(left, text)], left, right])
    return [" ".join(t for _, t in sorted(parts)) for _, parts, *_ in rows]


def main_ones(goals, pool):
    """Splits what stands on an item into what makes it good and what is only there. Returns (main, filler)."""
    main, filler = [], []
    for g in goals:
        lad = g.ladders(pool)[0]
        n, liked = len(lad.mods), len(lad.texts) == 1 and lad.texts[0] in POPULAR
        strong = not n or g.tier <= max(1, n * (.65 if liked else .5))
        (main if strong else filler).append(g)
    return (main, filler) if main else (filler, [])


def kind_of(lines, facts):
    """A base that can have what stands in a picture, for when its name is not on it. None if nothing fits."""
    keys = {key(clean(l)) for l in lines if re.search(r"[A-Za-z]{3}", l)}
    best, most = None, 0
    for base in {g: b for b, (g, _) in facts["affixes"]["bases"].items()}.values():
        p = Pool(facts, base)
        n = sum(k in p.lines for k in keys) - len(p.ladders) / 10000        # of two that fit, the more special one
        if n > most:
            best, most = base, n
    return best


def class_in(lines, facts):
    """The base named in a picture, or None."""
    bases = {b.lower(): b for b in facts["affixes"]["bases"]}         # the game writes in capitals
    for l in lines[:10]:
        l = re.sub(r"^superior ", "", l.strip().lower())
        near = [l] if l in bases else difflib.get_close_matches(l, bases, 1, .88) if len(l) > 5 else []
        inside = [b for b in bases if len(b) > 6 and re.search(rf"\b{re.escape(b)}\b", l)]       # "Virile Sapphire Ring of Magma"
        if near or inside:
            return bases[near[0] if near else max(inside, key=len)]
    return None
