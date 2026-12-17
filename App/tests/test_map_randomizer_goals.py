"""The FE9 PC Port map randomizer's battle-goal variants (fe_modding.map_randomizer.goals)."""
import os
import re
import unittest
from pathlib import Path

from fe_modding.map_randomizer import goals as G

SAMPLE = '''# Decompiled from C99.cmb


# function 0 - A unit acts at a map location
@on_location(x=8, y=5, action="seize", name=None)
def func_0():
    set("gf_complete")

# function 1 - A unit dies in battle
@on_death(pid="PID_BOSS")
def func_1():
    DisableSkip()
    TalkEvent("MS_99_DIE")
    EnableSkip()

# function 2 - Checked after every action
@after_action
def func_2():
    if get("x"):
        set("gf_complete")
'''

CHAPTER = G.ChapterGoals("C99", "seize", "PID_BOSS", (3, 4), ("rout", "boss", "defend", "arrive", "escape"))


class GoalSourceTest(unittest.TestCase):
    def test_switch_off_removes_goal_only_functions_and_disarms_others(self):
        out = G.switch_off_goal(SAMPLE)
        self.assertNotIn('action="seize"', out)
        self.assertNotIn(G.COMPLETE, out)
        self.assertIn(G.OFF, out)
        self.assertIn('TalkEvent("MS_99_DIE")', out)

    def test_boss_goal_ends_the_boss_death_event(self):
        out = G.variant_source(SAMPLE, CHAPTER, "boss")
        self.assertRegex(out, r'TalkEvent\("MS_99_DIE"\)\n    EnableSkip\(\)\n    set\("gf_complete"\)')
        self.assertEqual(out.count(G.COMPLETE), 1)

    def test_seize_defend_arrive_escape_goals(self):
        seize = G.variant_source(SAMPLE, G.ChapterGoals("C99", "rout", "PID_BOSS", (3, 4), ("seize",)), "seize")
        self.assertIn('@on_location(x=3, y=4, action="seize", name="")', seize)
        defend = G.variant_source(SAMPLE, CHAPTER, "defend")
        self.assertIn('@on_area(x1=60, y1=60, x2=60, y2=60, side="enemy", name=None)', defend)
        self.assertIn('set("gf_gameover")', defend)
        self.assertIn('@before_phase(turn_from=99, turn_to=99, phase="ally")', defend)
        self.assertEqual(len(set(re.findall(r"def (rnd_goal\d*)\(\):", defend))), 2)
        self.assertIn('@on_location(x=61, y=61, action="arrive", name="")', G.variant_source(SAMPLE, CHAPTER, "arrive"))
        self.assertIn('@on_location(x=62, y=62, action="escape", name="")', G.variant_source(SAMPLE, CHAPTER, "escape"))

    def test_old_goal_flag_is_hidden(self):
        chapter = G.ChapterGoals("C99", "seize", "PID_BOSS", (3, 4), ("rout", "seize"), (3, 4))
        shown = SAMPLE + "\n@export\ndef func_3():\n    BuildInstShow(3, 4)\n"
        rout = G.variant_source(shown, chapter, "rout")
        self.assertNotIn("BuildInstShow(3, 4)", rout)
        self.assertIn('@before_phase(turn_from=1, turn_to=1, phase="ally")\ndef rnd_marker():\n    BuildInstHide(3, 4)', rout)
        # a seize goal on the flag's own square keeps it
        self.assertIn("BuildInstShow(3, 4)", G.variant_source(shown, chapter, "seize"))

    def test_unknown_goal_is_refused(self):
        with self.assertRaises(G.GoalError):
            G.variant_source(SAMPLE, G.ChapterGoals("C99", "seize", "PID_BOSS", None, ("rout",)), "seize")

    def test_table_goals_are_known_and_not_vanilla(self):
        for chapter in G.GOALS.values():
            for goal in chapter.goals:
                self.assertIn(goal, G.GOAL_BITS)
                self.assertNotEqual(goal, chapter.vanilla)
                if goal == "seize":
                    self.assertIsNotNone(chapter.seize)


@unittest.skipUnless(os.environ.get("FE9_EXTRACTED_FILES"), "set FE9_EXTRACTED_FILES to an extracted files/ directory")
class GoalDiscTest(unittest.TestCase):
    def test_every_variant_builds_and_has_one_win_condition(self):
        from fe_modding.formats.cmb import decompile, read_cmb
        files = Path(os.environ["FE9_EXTRACTED_FILES"])
        for chapter in G.GOALS.values():
            original = (files / "Scripts" / f"{chapter.script}.cmb").read_bytes()
            for goal in chapter.goals:
                with self.subTest(chapter=chapter.script, goal=goal):
                    source, _ = decompile(read_cmb(G.build_variant(original, chapter, goal)))
                    setters = source.count(G.COMPLETE)
                    self.assertEqual(setters, 1)
                    if goal == "boss":
                        self.assertRegex(source, rf'@on_death\(pid="{chapter.boss}"\)')
                    if chapter.vanilla in ("seize", "arrive") and goal not in ("seize", "arrive"):
                        self.assertNotRegex(source, r'action="(seize|arrive)"')
                    if chapter.marker is not None and not (goal == "seize" and chapter.seize == chapter.marker):
                        for x, y in chapter.markers:
                            self.assertNotIn(f"BuildInstShow({x}, {y})", source)
                            self.assertIn(f"BuildInstHide({x}, {y})", source)

    def test_markers_are_the_maps_goal_flags(self):
        from fe_modding.map_randomizer import markers as M
        files = Path(os.environ["FE9_EXTRACTED_FILES"])
        for chapter in G.GOALS.values():
            _e, data = M._read(files / "zmap" / f"bmap{chapter.script[1:]}" / "map.cmp")
            with self.subTest(chapter=chapter.script):
                for square in chapter.markers:
                    self.assertTrue(M.flags_at(data, square))


@unittest.skipUnless(os.environ.get("FE9_EXTRACTED_FILES"), "set FE9_EXTRACTED_FILES to an extracted files/ directory")
class SeizeFlagDiscTest(unittest.TestCase):
    def test_seize_flag_is_added_or_turned(self):
        from fe_modding.formats import map_file
        from fe_modding.map_randomizer import markers as M
        files = Path(os.environ["FE9_EXTRACTED_FILES"])
        _e, donor = M._read(files / "zmap" / M.DONOR_MAP / "map.cmp")
        for name, square in (("bmap05", (5, 6)), ("bmap21", (24, 7))):
            with self.subTest(map=name):
                entries, data = M._read(files / "zmap" / name / "map.cmp")
                count = len(map_file.read_map_bytes(data["map.bin"]).build_inst)
                M.add_seize_flag(entries, data, donor, square)
                m = map_file.read_map_bytes(data["map.bin"])
                flags = [m.build_desc[m.build_inst[k].desc_index].filename for k in M.flags_at(data, square)]
                self.assertEqual(flags, [M.SEIZE_FLAG])
                self.assertEqual(len(m.build_inst), count + (1 if name == "bmap05" else 0))
                self.assertIn(f"{M.SEIZE_FLAG}.gs", data)


if __name__ == "__main__":
    unittest.main()


@unittest.skipUnless(os.environ.get("FE9_EXTRACTED_FILES"), "set FE9_EXTRACTED_FILES to an extracted files/ directory")
class ParkedFlagDiscTest(unittest.TestCase):
    def test_goal_flags_are_parked(self):
        from fe_modding.formats import map_file
        from fe_modding.map_randomizer import markers as M, rd_maps as R
        files = Path(os.environ["FE9_EXTRACTED_FILES"])
        out = M.with_goal_flags((files / "zmap" / "bmap05" / "map.cmp").read_bytes(), M.por_donors(files))
        m = map_file.read_map_bytes(R._map_bin(out))
        parked = sorted(m.build_desc[i.desc_index].filename for i in m.build_inst if (i.x, i.y) == M.PARK)
        self.assertEqual(parked, sorted(flag for _map, flag in M.FLAG_OF.values()))
