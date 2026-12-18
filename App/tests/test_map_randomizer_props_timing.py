"""The FE9 PC Port map randomizer's reinforcement timing table and chest/ballista layouts."""
import os
import unittest
from pathlib import Path

from fe_modding.map_randomizer import props as P
from fe_modding.map_randomizer import timing as T

SAMPLE = '''# Decompiled from C99.cmb


# function 0 - Before a phase starts
@before_phase(turn_from=4, turn_to=4, phase="player")
def func_0():
    Dispos("bmap99_z01_n")

# function 1 - Before a phase starts
@before_phase(turn_from=5, turn_to=5, phase="player")
def func_1():
    Dispos("bmap99_z02_n")
    TalkEvent("MS_99_EV")

# function 2 - Before a phase starts
@before_phase(turn_from=1, turn_to=1, phase="enemy")
def func_2():
    Dispos("bmap99_z03_n")

# function 3 - Before a phase starts
@before_phase(turn_from=6, turn_to=6, phase="player")
def func_3():
    Dispos("bmap99_ev_n")

# function 4 - Before a phase starts
@on_phase(turn_from=7, turn_to=8, phase="enemy")
def func_4():
    Dispos("bmap99_zoen_n")

# function 5 - Before a phase starts
@on_phase(turn_from=7, turn_to=8, phase="enemy")
def func_5():
    Dispos("bmap99_z04_n")
'''


class TimingTest(unittest.TestCase):
    def test_only_plain_reinforcement_waves_from_turn_two_and_unique_windows(self):
        rows = T.reinforcement_triggers(SAMPLE, "C99")
        self.assertEqual(rows, [T.TurnTrigger("C99", 3, 4, 4, 0)])

    def test_cpp_rows(self):
        self.assertEqual(T.cpp_rows([T.TurnTrigger("C99", 3, 4, 4, 0)]), '    {"C99", 3, 4, 4, 0},\n')


AREA_SAMPLE = '''# Decompiled from C99.cmb


# function 0 - Unit enters area
@on_area(x1=2, y1=3, x2=9, y2=12, side="player", name="area_a")
def func_0():
    Dispos("bmap99_z01_n")

# function 1 - Unit enters area
@on_area(x1=4, y1=4, x2=6, y2=6, side="player", name="area_b")
def func_1():
    set("wave_b")

# function 2 - Before a phase starts
@before_phase(turn_from=1, turn_to=99, phase="enemy")
def func_2():
    if get("wave_b"):
        Dispos("bmap99_z02_n")

# function 3 - Unit enters area
@on_area(x1=1, y1=1, x2=5, y2=5, side="player", name="area_c")
def func_3():
    Dispos("bmap99_z03_n")
    TalkEvent("MS_99_EV")

# function 4 - Unit enters area
@on_area(x1=0, y1=0, x2=-3, y2=8, side="player", name="area_d")
def func_4():
    Dispos("bmap99_z04_n")
'''


class AreaTest(unittest.TestCase):
    def test_waves_and_wave_flags_but_not_story_or_far_edge_zones(self):
        rows = T.area_triggers(AREA_SAMPLE, "C99")
        self.assertEqual(rows, [T.AreaTrigger("C99", 2, 3, 9, 12, 0), T.AreaTrigger("C99", 4, 4, 6, 6, 0)])

    def test_area_cpp_rows(self):
        self.assertEqual(T.area_cpp_rows([T.AreaTrigger("C99", 2, 3, 9, 12, 0)]), '    {"C99", 2, 3, 9, 12, 0},\n')


class PropsTest(unittest.TestCase):
    def test_script_squares(self):
        source = ('@on_location(x=3, y=4, action="chest", name="a")\ndef f():\n    pass\n'
                  '@on_location(x=5, y=6, action="visit", name="b")\ndef g():\n    SetShooter(7, 8, 2, "IID_LONGARCH")\n')
        chests, shooters, events = P._script_squares(source)
        self.assertEqual(chests, {(3, 4)})
        self.assertEqual(shooters, {(7, 8)})
        self.assertEqual(events, {(3, 4), (5, 6)})


@unittest.skipUnless(os.environ.get("FE9_EXTRACTED_FILES"), "set FE9_EXTRACTED_FILES to an extracted files/ directory")
class PropsDiscTest(unittest.TestCase):
    def test_chapter_17_layout_moves_chests_whole(self):
        from fe_modding.formats import fe8data, lz10, map_file, pak
        from fe_modding.formats.cmb import decompile, read_cmb
        files_dir = Path(os.environ["FE9_EXTRACTED_FILES"])
        types = {t.name: t for t in fe8data.read_terrain_types((files_dir / "FE8Data.bin").read_bytes())}
        raw = lz10.decompress((files_dir / "zmap" / "bmap17" / "map.cmp").read_bytes())
        files = {e.name: pak.read_pak_file_content(raw, e) for e in pak.read_pak_entries(raw)}
        source, _ = decompile(read_cmb((files_dir / "Scripts" / "C17.cmb").read_bytes()))
        units = P._unit_squares((files_dir / "zmap" / "bmap17" / "dispos.cmp").read_bytes())
        files, moves = P.layout(files, types, source, units, "bmap17/1")
        self.assertTrue(moves)
        grid = map_file.terrain_grid(files["map.bin"])
        data = map_file.read_map_bytes(files["map.bin"])
        names = [d.filename for d in data.build_desc]
        chests = {(i.x, i.y) for i in data.build_inst if names[i.desc_index].startswith("treasure")}
        for x, y, nx, ny in moves:
            self.assertEqual(grid[nx][ny], "宝箱")
            self.assertIn((nx, ny), chests)
            self.assertNotIn((nx, ny), units)
            self.assertLessEqual(abs(nx - x) + abs(ny - y), P.RADIUS)
            if (x, y) not in {(nx2, ny2) for _x, _y, nx2, ny2 in moves}:
                self.assertNotEqual(grid[x][y], "宝箱")


if __name__ == "__main__":
    unittest.main()
