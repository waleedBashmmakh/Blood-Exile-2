"""Direction from the game's own files: where you are, what the game says can be done there, how to walk
anywhere else, and the Ritual chain with the Head of the King.

Nothing here looks at the screen or into the game's memory. Where the player is comes from the log the game
writes (logs/Client.txt); everything else is in data/direction.json.gz, which tools/update_guide.mjs makes from
the game's own tables. The log writes no quest flags, so "what comes next" is a guess from where you went and
whom you killed, and says so wherever it is used.
"""
import gzip
import json
import re
import sys
from collections import deque
from pathlib import Path

DATA = Path(__file__).parent / "data"
AREA = re.compile(rb'Generating level (\d+) area "([^"]+)"(?: with seed (\d+))?')
SCENE = re.compile(rb"\[SCENE\] Set Source \[([^\]]*)\]\s*$")
FOCUS = re.compile(rb"\[WINDOW\] (Lost|Gained) focus\s*$")
SLAIN = re.compile(rb"\] : (.+?) has been slain\.\s*$")
NOTHING = ("", "(null)", "(unknown)")


class Place:
    """What the log says about the player: the area, the scene drawn over it, the focus, and the bosses killed."""

    def __init__(self, path=None, tail=4_000_000):
        self.path, self.tail, self.at = path, tail, 0
        self.code, self.level, self.seed = None, 0, 0
        self.scene, self.focus = None, True
        self.slain, self.seen = set(), []

    def read(self):
        """Takes what is new in the log. True when the area, the scene, the focus or the list of kills changed."""
        if not self.path:
            return False
        try:
            size = self.path.stat().st_size
            if size < self.at:                       # the file was emptied: another session began
                self.at, self.code, self.scene, self.focus, self.slain, self.seen = 0, None, None, True, set(), []
            if not self.at:
                self.at = max(0, size - self.tail)   # only this much of the past is worth reading
            with open(self.path, "rb") as f:
                f.seek(self.at)
                got = f.read()
        except OSError:
            return False
        got = got[:got.rfind(b"\n") + 1]            # a line still being written stays for the next time
        if not got:
            return False
        self.at += len(got)
        was = self.code, self.scene, self.focus, len(self.slain)
        for line in got.split(b"\n"):
            if m := AREA.search(line):
                self.level, self.code, self.seed = int(m[1]), m[2].decode("ascii", "replace"), int(m[3] or 0)
                if not self.seen or self.seen[-1] != self.code:
                    self.seen.append(self.code)
            elif m := SCENE.search(line):
                self.scene = m[1].decode("utf-8", "replace").strip()
            elif m := FOCUS.search(line):
                self.focus = m[1] == b"Gained"
            elif m := SLAIN.search(line):
                self.slain.add(m[1].decode("utf-8", "replace"))
        if self.scene in NOTHING:
            self.scene = None
        return was != (self.code, self.scene, self.focus, len(self.slain))


class Guide:
    """The areas and the objectives of the game, as tools/update_guide.mjs read them."""

    def __init__(self, data=None):
        with gzip.open(data or DATA / "direction.json.gz", "rt", encoding="utf-8") as f:
            self.all = json.load(f)
        self.areas, self.quests, self.ritual = self.all["areas"], self.all["quests"], self.all["ritual"]
        self.atlas = self.all.get("atlas", {"objectives": {}, "biomes": {}, "nodes": {}, "towers": [], "reveals": [],
                                            "maps": {}, "locations": {}, "content": {}})
        self.links, self.todo = {}, {}
        for code, a in self.areas.items():
            for to in a["to"]:                        # a way is walked both ways
                self.links.setdefault(code, set()).add(to)
                self.links.setdefault(to, set()).add(code)
        for qid, q in self.quests.items():
            for s in q["states"]:
                for code in s["areas"]:
                    self.todo.setdefault(code, []).append((qid, s))

    def name(self, code):
        a = self.areas.get(code)
        return a["n"] if a else (code or "")

    def route(self, start, goal):
        """The areas to walk through from start to goal, both included; [] when there is no way."""
        if start not in self.areas or goal not in self.areas:
            return []
        if start == goal:
            return [start]
        came, todo = {start: None}, deque([start])
        while todo:
            at = todo.popleft()
            if at == goal:
                path = []
                while at is not None:
                    path.append(at)
                    at = came[at]
                return path[::-1]
            for to in sorted(self.links.get(at, ())):
                if to not in came:
                    came[to] = at
                    todo.append(to)
        return []

    def objectives(self, code):
        """What the game's files say can be done in an area, in its own words."""
        out, said = [], set()
        for qid, s in self.todo.get(code, ()):
            if (qid, s["text"]) not in said:          # one piece of advice can wait on several flags
                said.add((qid, s["text"]))
                out.append({"quest": self.quests[qid]["name"], **s})
        return out

    def steps(self, start):
        """How many areas lie between start and each area that can be walked to from it."""
        far, todo = {start: 0}, deque([start])
        while todo:
            at = todo.popleft()
            for to in self.links.get(at, ()):
                if to not in far:
                    far[to] = far[at] + 1
                    todo.append(to)
        return far

    def ahead(self, code, seen, most=8):
        """Objectives in places the player never entered, the nearest first; only where there is a way on foot.

        A guess, not a reading: the log writes where you went and whom you killed, but no quest flags."""
        far, out, said = self.steps(code), [], set()
        for other, steps in far.items():
            if other in seen or other == code:
                continue
            for qid, s in self.todo.get(other, ()):
                if (qid, s["text"], other) not in said:    # one piece of advice can wait on several flags
                    said.add((qid, s["text"], other))
                    out.append((steps, self.quests[qid]["name"], other, -s["order"], s))
        out.sort(key=lambda r: r[:4])
        return [{"steps": r[0], "quest": r[1], "area": r[2], "text": r[4]["text"], "msg": r[4]["msg"]} for r in out[:most]]

    def ritual_steps(self):
        """The chain of the Ritual pinnacle quest, the first step first."""
        q = self.quests.get(self.ritual["quest"])
        return q["states"] if q else []

    def head_of_the_king(self):
        """What the game says about the Head of the King: what it is, where it is picked up, where it goes."""
        r = self.ritual
        key = next((i for id, i in r["items"].items() if id.endswith("RitualPinnacleKey")), {})
        steps = self.ritual_steps()
        picked = next((s for s in steps if s["msg"] == "Pick up the Head of the King"), None)
        placed = next((s for s in steps if "Head of the King" in s["msg"] and s is not picked), None)
        w = r["words"]
        return {
            "name": key.get("name", ""), "says": key.get("says", ""),
            "picked_up": picked["text"] if picked else "", "picked_up_in": r["crux"],
            "placed": placed["text"] if placed else "", "placed_in": r["caer"],
            "door": w.get("EndGamePinnacleBossRitualDoorTitle", ""), "door_says": w.get("EndGamePinnacleBossRitualDoorDescription", ""),
            "door_wants": w.get("EndGamePinnacleBossRitualErrorMissingKey", ""),
        }

    # ---------- the Atlas ----------
    def atlas_tower(self, node):
        """The tower that reveals a node of the Atlas, or None."""
        return next((t for t in self.atlas["towers"] if node in t["nodes"]), None)

    def atlas_node(self, node):
        """What a node of the Atlas carries: its fixed maps, its objective, its biomes and the tower over it."""
        n = self.atlas["nodes"].get(str(node))
        if not n:
            return None
        maps = [self.atlas["maps"].get(c, {}) for c in n["maps"]]
        tower = self.atlas_tower(int(node))
        return {
            "node": int(node),
            "maps": [self.name(c) for c in n["maps"]],
            "objective": n["objective"],
            "objective_text": self.atlas["objectives"].get(n["objective"], {}).get("text", ""),
            "biomes": list(dict.fromkeys(n["biomes"])),      # two rows can share a name
            "tower": tower["reveal"] if tower else "",
            "flavour": " ".join(m.get("flavour", "") for m in maps).strip(),
            "content": sorted({c for m in maps for c in m.get("content", [])}),
        }

    def atlas_find(self, word):
        """Nodes of the Atlas that hold a word: an objective, a biome, a map name, its flavour or its content.

        The tables say what a node carries and which tower reveals it; they do not say where a node lies on the
        screen, so this finds things in the Atlas and not on the picture of it."""
        w, out = word.lower(), []
        for node in self.atlas["nodes"]:
            got = self.atlas_node(node)
            hay = " ".join([got["objective"], got["objective_text"], *got["biomes"], *got["maps"], got["flavour"], *got["content"]]).lower()
            if w in hay:
                out.append(got)
        return sorted(out, key=lambda r: (r["maps"][0] if r["maps"] else "~", r["node"]))

    def atlas_map(self, code):
        """What the Atlas knows about one map: flavour, content, the biomes it lies in and those next to it,
        and the objective and tower of the node that carries it. None of it depends on where the player is."""
        m = self.atlas["maps"].get(code)
        if not m:
            return None
        loc = self.atlas["locations"].get(code, {})
        nodes = [self.atlas_node(n) for n in self.atlas["nodes"] if code in self.atlas["nodes"][n]["maps"]]
        return {
            "code": code, "name": self.name(code), "flavour": m.get("flavour", ""), "content": m.get("content", []),
            "biomes": list(dict.fromkeys(loc.get("biomes", []))), "next": list(dict.fromkeys(loc.get("next", []))),
            "objective": next((n["objective_text"] for n in nodes if n["objective"]), ""),
            "tower": next((n["tower"] for n in nodes if n["tower"]), ""),
        }

    def atlas_maps(self, word=""):
        """Every map of the Atlas, or those that hold a word: its name, flavour, content, biome or objective."""
        w, out = word.lower(), []
        for code in self.atlas["maps"]:
            got = self.atlas_map(code)
            hay = " ".join([got["name"], got["flavour"], *got["content"], *got["biomes"], *got["next"], got["objective"]]).lower()
            if not w or w in hay:
                out.append(got)
        return sorted(out, key=lambda r: r["name"])

    # ---------- finding things ----------
    def where(self, code):
        """How an area reads in one line: its act, what kind of place it is and its level."""
        a = self.areas.get(code)
        if not a:
            return ""
        kinds = [k for k, on in (("town", a["town"]), ("hideout", a["hideout"]), ("map", a["map"]), ("unique map", a["unique"])) if on]
        act = "" if a["hideout"] else f"act {a['act']}" if 1 <= a["act"] <= 6 else "endgame" if a["act"] == 10 else ""
        return " · ".join(x for x in [act, *kinds, f"area level {a['level']}" if a["level"] else ""] if x)

    def find(self, words, most=40, here=None):
        """Everything the game's files hold under these words, the surest match first.

        Looks through the areas and their bosses, the game's own objectives, the Atlas with its objectives,
        biomes, towers and maps, and the things of the Ritual chain. here: where the player is, to say how
        many areas away each place lies."""
        parts = words.lower().split()
        if not parts:
            return []
        whole, far, out = " ".join(parts), self.steps(here) if here else {}, []

        def add(kind, title, text, where, code=None):
            hay = " ".join(x for x in (title, text, where) if x).lower()
            if not all(p in hay for p in parts):
                return
            low = title.lower()
            rank = 0 if low == whole else 1 if low.startswith(whole) else 2 if f" {whole} " in f" {low} " else 3 if all(p in low for p in parts) else 4
            out.append({"rank": rank, "kind": kind, "title": title, "text": text, "where": where,
                        "code": code, "steps": far.get(code) if code else None})

        for code, a in self.areas.items():
            add("Area", a["n"], a["about"], self.where(code), code)
            for b in a["boss"]:
                add("Boss", b, "", f"in {a['n']}, {self.where(code)}", code)
        for q in self.quests.values():
            for s in q["states"]:
                code = s["areas"][0] if s["areas"] else None
                where = q["name"] + (f", in {', '.join(self.name(c) for c in s['areas'])}" if s["areas"] else "")
                add("Objective", s["msg"] or s["text"], s["text"], where, code)
        for node in self.atlas["nodes"]:
            got = self.atlas_node(node)
            where = " · ".join(x for x in [", ".join(got["biomes"]), f"tower {got['tower']}" if got["tower"] else "",
                                            "" if got["maps"] else "no fixed map"] if x)
            text = " ".join(x for x in (got["objective_text"], got["flavour"], *got["content"]) if x)
            add("Atlas", ", ".join(got["maps"]) or f"node {got['node']}", text, where)
        for oid, o in self.atlas["objectives"].items():
            add("Atlas objective", oid, o["text"], "what a map asks of you")
        for b in self.atlas["biomes"].values():
            add("Biome", b["name"], "", f"its area is {self.name(b['area'])}" if b["area"] else "")
        for r in self.atlas["reveals"]:
            add("Reveal", r["id"], "", "in " + ", ".join(self.name(c) for c in r["areas"]) if r["areas"] else "")
        for id, i in self.ritual["items"].items():
            add("Ritual item", i["name"] or id.rsplit("/", 1)[-1], i["says"], "the Ritual chain")

        out.sort(key=lambda r: (r["rank"], len(r["title"]), r["kind"]))
        return out[:most]


def direction(guide, place, most=8):
    """Everything this module knows about where the player is, as plain data."""
    a = guide.areas.get(place.code)
    return {
        "code": place.code, "name": guide.name(place.code), "level": place.level,
        "scene": place.scene, "focus": place.focus, "area": a,
        "bosses": [{"name": b, "killed": b in place.slain} for b in (a or {}).get("boss", [])],
        "objectives": guide.objectives(place.code),
        "ways": sorted(guide.links.get(place.code, ())),
        "ahead": guide.ahead(place.code, set(place.seen), most) if place.seen else [],
    }


def log_path():
    """The log of the game that runs, or of the last one that did; None when there is none."""
    import history
    whole = history.log_file()
    if not whole:
        return None
    new = whole.with_name("LatestClient.txt")
    return new if new.is_file() else whole


def report(guide, place, most=8):
    """What to say about where the player is."""
    d = direction(guide, place, most)
    a = d["area"]
    print(f"Where: {d['name']}" + (f"  [{d['code']}]" if d["code"] else "") + (f"  level {d['level']}" if d["level"] else ""))
    if not a:
        print("  The game's files do not know this area.")
        return d
    kinds = [k for k, on in (("town", a["town"]), ("hideout", a["hideout"]), ("map", a["map"]), ("unique map", a["unique"])) if on]
    act = "" if a["hideout"] else f"act {a['act']}" if 1 <= a["act"] <= 6 else "endgame" if a["act"] == 10 else ""
    print("  " + " · ".join([x for x in [act] + kinds + ([f"area level {a['level']}"] if a["level"] else []) if x]))
    if a["about"]:
        print(f"  {a['about']}")
    if d["scene"] and d["scene"] != d["name"]:
        print(f"  Drawn over it: {d['scene']}")
    if not d["focus"]:
        print("  The game window is not in front.")
    if d["bosses"]:
        print("Bosses here: " + ", ".join(b["name"] + (" (killed)" if b["killed"] else "") for b in d["bosses"]))
    if d["objectives"]:
        print("What the game says to do here:")
        for o in d["objectives"]:
            print(f"  [{o['quest']}] {o['text']}")
    if d["ways"]:
        print("Ways on: " + ", ".join(f"{guide.name(c)}" for c in d["ways"]))
    if d["ahead"]:
        print("Not entered yet, the nearest first (a guess: the log has no quest flags):")
        for x in d["ahead"]:
            how = "next door" if x["steps"] == 1 else f"{x['steps'] - 1} areas on"
            print(f"  [{x['quest']}] {x['text']}  — {guide.name(x['area'])}, {how}")
    elif not d["ways"]:
        print("The files give no way on foot from here: a hideout or a map is left by the world map, not by the areas that join it.")
    return d


def ritual_report(guide):
    """The Ritual chain, in the game's own words."""
    h = guide.head_of_the_king()
    r = guide.ritual
    print(f"\n{h['name']}")
    print(f"  {h['says']}")
    if h["picked_up"]:
        print(f"  Picked up in {guide.name(h['picked_up_in'])}: {h['picked_up']}")
    if h["placed"]:
        print(f"  Used in {guide.name(h['placed_in'])}: {h['placed']}")
    if h["door"]:
        print(f"  The game calls the place “{h['door']}” and asks: “{h['door_says']}”. Without it: “{h['door_wants']}”.")
    print("The other things of the chain:")
    for id, i in r["items"].items():
        if i["name"] and i["name"] != h["name"]:
            print(f"  {i['name']}: {i['says']}")
    for key, label in (("TributeButtonPopup", "At a Ritual"), ("EndgameForestRevealNeedAudience", "On the Atlas"),
                       ("EndgameForestRevealNeedToRevealQuestFirst", "On the Atlas"), ("RitualWendigoBossFightStartButton", "At the effigy"),
                       ("RitualCollectedPointsTitle", "Ritual points"), ("AtlasPassiveEndgameRitualMemoryLineMapsChosen", "An Atlas passive")):
        if r["words"].get(key):
            print(f"  {label}: {r['words'][key]}".replace("\n", " "))
    steps = guide.ritual_steps()
    print(f"The chain, first step first ({len(steps)} steps, all from the game's files):")
    for n, s in enumerate(steps, 1):
        where = f"  [{', '.join(guide.name(c) for c in s['areas'])}]" if s["areas"] else ""
        print(f"  {n:>2}. {s['text']}{where}")


def atlas_report(guide, word="", most=30):
    """What the Atlas holds, or what it holds under a word."""
    a = guide.atlas
    if not word:
        print("\nThe Atlas, as the game's tables have it")
        print(f"  {len(a['nodes'])} nodes carry something, {len(a['towers'])} towers reveal them, {len(a['maps'])} maps exist.")
        print("  Objectives: " + ", ".join(sorted(a["objectives"])))
        print("  Biomes: " + ", ".join(sorted({b["name"] for b in a["biomes"].values() if b["name"]})))
        print("  Towers: " + ", ".join(f"{t['reveal']} ({len(t['nodes'])} nodes)" for t in a["towers"]))
        said = [f"{r['id']} in {', '.join(guide.name(c) for c in r['areas'])}" for r in a["reveals"] if r["areas"]]
        if said:
            print("  What gates a reveal, and where it happens: " + "; ".join(said))
        covered = {n for t in a["towers"] for n in t["nodes"]}
        print(f"  The {len(a['towers'])} towers name {len(covered)} nodes; the other reveals have no list of nodes in the tables.")
        print("  The tables say nothing about where a node lies on the screen: AtlasNode and AtlasRegions are empty in this game.")
        return
    found = guide.atlas_find(word)
    groups = {}
    for r in found:                             # nodes that carry the very same thing are said once
        key = (tuple(r["maps"]), tuple(r["biomes"]), r["objective"], r["tower"], tuple(r["content"]), r["flavour"])
        groups.setdefault(key, []).append(r)
    print(f"\nThe Atlas holds \u201c{word}\u201d in {len(found)} node(s), {len(groups)} kind(s) of them:")
    for same in list(groups.values())[:most]:
        r = same[0]
        print(f"  {len(same)} node(s) \u00b7 {', '.join(r['maps']) or 'no fixed map'} \u00b7 {', '.join(r['biomes']) or 'no biome'} \u00b7 tower {r['tower'] or 'none'}")
        if r["objective"]:
            print(f"    objective: {r['objective_text'] or r['objective']}")
        if r["content"]:
            print(f"    content: {', '.join(r['content'])}")
        if r["flavour"]:
            print(f"    {r['flavour']}")
    if not found:
        print("  nothing under that word")


def find_report(guide, words, place=None, most=40):
    """What the game's files hold under these words, and how far away each place is."""
    here = place.code if place else None
    found = guide.find(words, most, here)
    print(f"\n\u201c{words}\u201d in the game's files" + (f", counted from {guide.name(here)}" if here else "") + f": {len(found)}" + (" (the surest first, more exist)" if len(found) == most else ""))
    if here and len(guide.steps(here)) <= 1:
        print(f"  {guide.name(here)} joins no other area on foot, so no distances are shown; the list is the whole game, not your surroundings.")
    for r in found:
        far = ""
        if here and r["code"] and r["steps"]:
            far = " \u00b7 " + ("next door" if r["steps"] == 1 else f"{r['steps'] - 1} areas on")
        print(f"  [{r['kind']}] {r['title']} \u2014 {r['where']}{far}")
        if r["text"] and r["text"] != r["title"]:
            print(f"      {r['text'][:220]}")
    if not found:
        print("  nothing under those words")


def maps_report(guide, word="", most=300):
    """Every map of the Atlas, whatever the player is doing."""
    found = guide.atlas_maps(word)
    print(f"\n{len(found)} map(s) of the Atlas" + (f" under \u201c{word}\u201d" if word else "") + ":")
    for r in found[:most]:
        bits = [r["name"]]
        if r["biomes"]:
            bits.append("in " + ", ".join(r["biomes"]))
        if r["next"]:
            bits.append("next to " + ", ".join(r["next"]))
        if r["objective"]:
            bits.append(r["objective"])
        if r["tower"]:
            bits.append("tower " + r["tower"])
        print("  " + " \u00b7 ".join(bits))
        if r["content"]:
            print("    content: " + ", ".join(r["content"]))
        if r["flavour"]:
            print("    " + r["flavour"])


def main(argv):
    guide = Guide()
    if argv and argv[0] == "atlas":
        atlas_report(guide, argv[1] if len(argv) > 1 else "")
        return 0
    if argv and argv[0] == "maps":
        maps_report(guide, " ".join(argv[1:]))
        return 0
    if argv and argv[0] == "find":
        place = Place(log_path())
        place.read()
        find_report(guide, " ".join(argv[1:]), place if place.code else None)
        return 0
    if len(argv) >= 2:
        way = guide.route(argv[0], argv[1])
        if not way:
            print(f"There is no way from {guide.name(argv[0])} to {guide.name(argv[1])}.")
            return 1
        print(" → ".join(f"{guide.name(c)} [{c}]" for c in way))
        return 0
    place = Place(log_path())
    if argv:
        place.code = argv[0]
    else:
        place.read()
        if not place.code:
            print("The log says nothing about an area: is the game running, and was a character picked?")
            return 1
    report(guide, place)
    ritual_report(guide)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
