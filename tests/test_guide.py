"""Direction from the game's files: the areas, the objectives, the route and the Ritual chain.

Run:  python -m unittest discover tests
"""
import ast
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent))
import guide

GUIDE = guide.Guide()

LOG = """2027/01/02 09:38:31 2448323687 2caa061b [DEBUG Client 154468] Generating level 65 area "HideoutDivine" with seed 1
2027/01/02 09:38:31 2448323781 775ae813 [INFO Client 154468] [SCENE] Set Source [Apex of Divinity Hideout]
2027/01/02 09:38:35 2448337171 775ae813 [INFO Client 154468] [SCENE] Set Source [Atlas]
2027/01/02 09:38:45 2448337812 52885197 [INFO Client 154468] [WINDOW] Lost focus
2027/01/02 09:39:13 2448365578 3ef23181 [INFO Client 154468] #Somebody: The Bodach has been slain.
2027/01/02 09:40:14 2448426718 3ef23181 [INFO Client 154468] : 5 Items identified
2027/01/02 09:41:00 2448470890 3ef23181 [INFO Client 154468] : Our Hero has been slain.
2027/01/02 09:41:01 2448470891 3ef23181 [INFO Client 154468] : The Bodach has been slain.
"""


class Data(unittest.TestCase):
    def test_the_files_gave_enough(self):
        self.assertRegex(GUIDE.all["patch"], r"^\d+\.\d+\.\d+")
        self.assertGreater(len(GUIDE.areas), 400)
        self.assertGreater(len(GUIDE.quests), 50)
        self.assertGreater(sum(len(q["states"]) for q in GUIDE.quests.values()), 1500)

    def test_nothing_unfinished_is_kept(self):
        for q in GUIDE.quests.values():
            self.assertNotRegex(q["name"], r"DNT|UNUSED|FILL ME IN")
            for s in q["states"]:
                self.assertNotRegex(s["text"], r"DNT|UNUSED|FILL ME IN|\[DNT")

    def test_it_looks_at_no_picture(self):
        tree = ast.parse((HERE.parent / "guide.py").read_text(encoding="utf-8"))
        top = set()
        for node in tree.body:
            if isinstance(node, ast.Import):
                top |= {a.name.split(".")[0] for a in node.names}
            elif isinstance(node, ast.ImportFrom):
                top.add(node.module.split(".")[0])
        self.assertLessEqual(top, {"gzip", "json", "re", "sys", "collections", "pathlib"})


class Areas(unittest.TestCase):
    def test_the_campaign_joins_up(self):
        self.assertEqual(GUIDE.areas["G1_1"]["to"], ["G1_town"])
        self.assertEqual(GUIDE.name("G1_1"), "The Riverbank")
        self.assertEqual(GUIDE.route("G1_1", "G2_town"), ["G1_1", "G1_town", "G2_1", "G2_town"])

    def test_a_route_is_the_shortest(self):
        way = GUIDE.route("G1_1", "G1_12")
        self.assertEqual((way[0], way[-1]), ("G1_1", "G1_12"))
        self.assertEqual(len(way), GUIDE.steps("G1_1")["G1_12"] + 1)
        for a, b in zip(way, way[1:]):
            self.assertIn(b, GUIDE.links[a])

    def test_where_there_is_no_way(self):
        self.assertEqual(GUIDE.route("HideoutDivine", "G1_1"), [])
        self.assertEqual(GUIDE.route("G1_1", "nowhere"), [])
        self.assertEqual(GUIDE.route("G1_1", "G1_1"), ["G1_1"])

    def test_one_piece_of_advice_is_said_once(self):
        said = [(o["quest"], o["text"]) for o in GUIDE.objectives("G1_11")]
        self.assertTrue(said)
        self.assertEqual(len(said), len(set(said)))


class Ritual(unittest.TestCase):
    def test_the_chain_runs_first_step_first(self):
        steps = GUIDE.ritual_steps()
        self.assertGreater(len(steps), 40)
        self.assertEqual([s["order"] for s in steps], sorted((s["order"] for s in steps), reverse=True))
        self.assertIn("Quest Complete", steps[-1]["text"])
        said = " ".join(s["text"] for s in steps)
        for word in ("Tribute", "Head of the King", "Rite of the Nameless", "Bodach"):
            self.assertIn(word, said)

    def test_the_head_of_the_king(self):
        h = GUIDE.head_of_the_king()
        self.assertEqual(h["name"], "Head of the King")
        self.assertIn("Aoife", h["says"])
        self.assertEqual(GUIDE.name(h["picked_up_in"]), "Crux of Nothingness")
        self.assertEqual(GUIDE.name(h["placed_in"]), "Caer Tarth")
        self.assertEqual(h["door"], "Incomplete Effigy")
        self.assertEqual(h["door_says"], "Attach the Head of the King")

    def test_the_effigy_wants_five(self):
        says = [i["says"] for i in GUIDE.ritual["items"].values() if i["name"] == "Call of the Shadows"]
        self.assertEqual(len(says), 1)
        self.assertIn("five", says[0])


class Place(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.log = Path(self.dir.name, "Client.txt")
        self.log.write_text(LOG, encoding="utf-8")
        self.addCleanup(self.dir.cleanup)

    def test_it_reads_the_log(self):
        p = guide.Place(self.log)
        self.assertTrue(p.read())
        self.assertEqual((p.code, p.level, p.seed), ("HideoutDivine", 65, 1))
        self.assertEqual(p.scene, "Atlas")
        self.assertFalse(p.focus)
        self.assertEqual(p.seen, ["HideoutDivine"])
        self.assertFalse(p.read())                      # nothing new since

    def test_chat_is_not_a_kill(self):
        p = guide.Place(self.log)
        p.read()
        self.assertEqual(p.slain, {"Our Hero", "The Bodach"})

    def test_a_line_being_written_waits(self):
        whole = self.log.stat().st_size
        with open(self.log, "a", encoding="utf-8") as f:
            f.write("2027/01/02 09:42:00 1 1 [INFO Client 1] : Nobody has been slain")
        p = guide.Place(self.log)
        p.read()
        self.assertEqual(p.at, whole)
        self.assertNotIn("Nobody", p.slain)
        with open(self.log, "a", encoding="utf-8") as f:
            f.write(".\n")
        self.assertTrue(p.read())
        self.assertIn("Nobody", p.slain)

    def test_a_new_session_begins_again(self):
        p = guide.Place(self.log)
        p.read()
        self.log.write_text('2027/01/02 10:00:00 1 1 [DEBUG Client 2] Generating level 1 area "G1_1" with seed 7\n', encoding="utf-8")
        self.assertTrue(p.read())
        self.assertEqual((p.code, p.level, p.seed), ("G1_1", 1, 7))
        self.assertEqual((p.slain, p.seen), (set(), ["G1_1"]))

    def test_direction(self):
        p = guide.Place(self.log)
        p.read()
        d = guide.direction(GUIDE, p)
        self.assertEqual(d["name"], "Apex of Divinity Hideout")
        self.assertEqual((d["scene"], d["focus"], d["ways"], d["ahead"]), ("Atlas", False, [], []))

    def test_nothing_is_guessed_without_the_log(self):
        p = guide.Place(self.log)
        p.code = "G1_11"
        d = guide.direction(GUIDE, p)
        self.assertEqual(d["ahead"], [])
        self.assertTrue(d["objectives"])


class Atlas(unittest.TestCase):
    def test_the_tables_gave_the_structure(self):
        a = GUIDE.atlas
        self.assertGreater(len(a["nodes"]), 300)
        self.assertEqual(len(a["towers"]), 8)
        self.assertEqual(len(a["objectives"]), 20)
        self.assertEqual(len(a["biomes"]), 16)
        self.assertGreater(len(a["maps"]), 200)

    def test_every_node_points_at_something_that_is_there(self):
        a, names = GUIDE.atlas, {b["name"] for b in GUIDE.atlas["biomes"].values()}
        for node in a["nodes"].values():
            self.assertTrue(not node["objective"] or node["objective"] in a["objectives"])
            for name in node["biomes"]:
                self.assertIn(name, names)
            for code in node["maps"]:
                self.assertIn(code, GUIDE.areas)

    def test_a_node_does_not_repeat_a_biome(self):
        for node in GUIDE.atlas["nodes"]:
            got = GUIDE.atlas_node(node)
            self.assertEqual(len(got["biomes"]), len(set(got["biomes"])))

    def test_the_towers_name_their_nodes(self):
        covered = {n for t in GUIDE.atlas["towers"] for n in t["nodes"]}
        self.assertEqual(len(covered), 278)
        node = next(iter(covered))
        self.assertIs(GUIDE.atlas_tower(node), next(t for t in GUIDE.atlas["towers"] if node in t["nodes"]))

    def test_a_word_finds_what_holds_it(self):
        found = GUIDE.atlas_find("ritual")
        self.assertGreater(len(found), 40)
        for r in found:
            hay = " ".join([r["objective"], r["objective_text"], *r["biomes"], *r["maps"], r["flavour"], *r["content"]]).lower()
            self.assertIn("ritual", hay)
        self.assertEqual(GUIDE.atlas_find("no such word here"), [])

    def test_the_ritual_reveal_names_its_places(self):
        king = next(r for r in GUIDE.atlas["reveals"] if r["id"] == "ForestKing")
        self.assertEqual(sorted(GUIDE.name(c) for c in king["areas"]), ["Caer Tarth", "Crux of Nothingness"])


class AtlasMaps(unittest.TestCase):
    def test_every_map_of_the_atlas_is_there(self):
        maps = GUIDE.atlas_maps()
        self.assertGreater(len(maps), 200)
        self.assertEqual([m["name"] for m in maps], sorted(m["name"] for m in maps))
        for m in maps:
            self.assertIn(m["code"], GUIDE.areas)

    def test_a_map_knows_its_biomes_and_its_neighbours(self):
        with_next = [m for m in GUIDE.atlas_maps() if m["next"]]
        self.assertTrue(with_next)
        for m in with_next:
            self.assertTrue(m["biomes"], m["name"])

    def test_a_word_narrows_the_maps(self):
        found = GUIDE.atlas_maps("forest")
        self.assertTrue(found)
        self.assertLess(len(found), len(GUIDE.atlas_maps()))
        for m in found:
            hay = " ".join([m["name"], m["flavour"], *m["content"], *m["biomes"], *m["next"], m["objective"]]).lower()
            self.assertIn("forest", hay)
        self.assertEqual(GUIDE.atlas_maps("no such word anywhere"), [])

    def test_the_crux_is_a_map_of_the_atlas(self):
        self.assertEqual(GUIDE.atlas_map("RitualLeagueBoss")["name"], "Crux of Nothingness")


class Find(unittest.TestCase):
    def test_it_finds_a_thing_of_the_chain(self):
        got = GUIDE.find("head of the king")
        self.assertTrue(got)
        self.assertEqual((got[0]["kind"], got[0]["title"]), ("Ritual item", "Head of the King"))

    def test_it_finds_a_boss_and_says_where_it_is(self):
        got = [r["where"] for r in GUIDE.find("bodach") if r["kind"] == "Boss"]
        self.assertTrue(got)
        self.assertTrue(any("Caer Tarth" in w for w in got), got)

    def test_the_surest_match_stands_first(self):
        got = GUIDE.find("ritual")
        self.assertEqual(got[0]["rank"], min(r["rank"] for r in got))
        self.assertIn("Ritual", [r["title"] for r in got])

    def test_every_word_must_be_there(self):
        self.assertTrue(GUIDE.find("bodach caer"))
        self.assertEqual(GUIDE.find("bodach zzz"), [])
        self.assertEqual(GUIDE.find("no such thing anywhere"), [])
        self.assertEqual(GUIDE.find("   "), [])

    def test_it_counts_from_where_the_player_is(self):
        near = next(r for r in GUIDE.find("clearfell encampment", here="G1_1") if r["kind"] == "Area")
        self.assertEqual(near["steps"], 1)
        far = next(r for r in GUIDE.find("clearfell encampment", here="HideoutDivine") if r["kind"] == "Area")
        self.assertIsNone(far["steps"])

    def test_how_a_place_reads(self):
        self.assertEqual(GUIDE.where("HideoutDivine"), "hideout · area level 65")
        self.assertEqual(GUIDE.where("G1_1"), "act 1 · area level 1")
        self.assertEqual(GUIDE.where("nowhere"), "")
