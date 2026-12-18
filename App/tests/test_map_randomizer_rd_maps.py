"""The FE9 PC Port map randomizer's Radiant Dawn maps (fe_modding.map_randomizer.rd_maps)."""
import os
import struct
import unittest
from pathlib import Path

from fe_modding.formats import dispo, lz10, map_file, pak
from fe_modding.map_randomizer import rd_maps as R
from fe_modding.map_randomizer import shuffle as S

F = dispo.FIELD


class TerrainTest(unittest.TestCase):
    def test_every_name_maps_to_a_por_terrain(self):
        for rd, por in R.RD_TERRAIN.items():
            self.assertIn(por, R.POR_TERRAIN, rd)
        self.assertEqual(R.por_terrain("平地"), "平地")
        with self.assertRaises(R.RdMapError):
            R.por_terrain("no such terrain")


class ArmyGroundTest(unittest.TestCase):
    def _ground(self, rows):
        g = R.Ground.__new__(R.Ground)
        g.grid = [[rows[y][x] for y in range(len(rows))] for x in range(len(rows[0]))]
        g.w, g.h = len(rows[0]), len(rows)
        g.box = (0, g.w, 0, g.h)
        g.data = type("D", (), {"classes": {}, "terrain": {}})()
        g.reach = None
        g.walks = lambda jid, x, y: g.grid[x][y] == "."
        return g

    def test_radiant_dawn_river_is_waded(self):
        self.assertEqual(R.por_terrain("川"), "沼")

    def test_army_ground_stops_at_walls_and_goes_through_doors(self):
        g = self._ground(["..#..",
                          "..D..",
                          "..#.."])
        g.grid[2][1] = "扉"
        reach = R.army_ground(g, [(0, 0)])
        self.assertIn((4, 2), reach)
        g.grid[2][1] = "#"
        reach = R.army_ground(g, [(0, 0)])
        self.assertNotIn((3, 0), reach)
        g.reach = reach
        self.assertTrue(g.joins("JID_SOLDIER", 2, 1))  # (beside the army's ground: fought from there)
        self.assertFalse(g.joins("JID_SOLDIER", 4, 1))


class SeqTest(unittest.TestCase):
    def test_tiers(self):
        self.assertEqual(R.rd_tier("JID_SOLDIER"), 1)
        self.assertEqual(R.rd_tier("JID_HALBERDIER"), 2)
        self.assertEqual(R.rd_tier("JID_HALBERDIER_SP"), 3)
        self.assertEqual(R.rd_tier("JID_GLORYDUX"), 3)


class FlagsTest(unittest.TestCase):
    def test_radiant_dawn_fog_value_is_cleared(self):
        self.assertEqual(R.por_map_flags(0x30040096), 0x30000096)  # rd0108: Radiant Dawn's own
        self.assertEqual(R.por_map_flags(0x20c800a6), 0x20c800a6)  # rd0307: Path of Radiance's fog, kept
        self.assertEqual(R.por_map_flags(0x30bc0036), 0x30bc0036)  # bmap15
        self.assertEqual(R.por_map_flags(0x30e00096), 0x30000096)  # weather 14 (indoor, no battle sky): clear


class ContainerTest(unittest.TestCase):
    def test_built_map_reads_back(self):
        grid = [[0, 1], [1, 0]]
        strings = R._Pool(map_file.TERRAIN_ENCODING)
        plain, fort = strings.offset("平地"), strings.offset("砦")
        sections = [
            ("mapcapacity", struct.pack(">HHHHf", 2, 2, 0, 0, 2000.0), []),
            ("panelindex", R._grid_bytes(grid, 2, 2), []),
            ("uniquepanel", struct.pack(">hhhhI", 0, 0, 0, 0, 0) * 2, [(8, plain), (20, fort)]),
        ]
        pool = bytes(strings.blob)
        data = R.build_map_container(sections, pool)
        m = map_file.read_map_bytes(data)
        self.assertEqual(m.layout.game, "fe9")
        self.assertEqual((m.capacity.x_size, m.capacity.y_size), (2, 2))
        self.assertEqual(map_file.terrain_grid(data), [["平地", "砦"], ["砦", "平地"]])


class BattleSourceTest(unittest.TestCase):
    def test_reinforcements_and_rout(self):
        waves = [(3, "enemy", "rd9999_z01_c05"), (5, "player", "rd9999_z02_c05")]
        src = R.battle_source("rd9999", "rd9999_first_c05", waves, prep=True)
        self.assertIn('InstantDisposSetMode("rd9999_first_c05_n", "rd9999_first_c05_h", "rd9999_first_c05_m")', src)
        self.assertIn('@before_phase(turn_from=5, turn_to=5, phase="player")', src)
        self.assertIn('DisposSetMode("rd9999_z02_c05_n", "rd9999_z02_c05_h", "rd9999_z02_c05_m")', src)
        self.assertIn('MapLoad("rd9999")', src)
        self.assertIn("def Opening2():", src)
        self.assertIn('set("gf_complete")', src)

    def test_rank_groups(self):
        lines = ['    DisposSetMode("m_a_n", "m_a_h", "m_a_m")', '    DisposRank("m_b")', '    Dispos("m_c_h")',
                 '    Dispos("m_d")', '    Dispos("m_ev1")', '    Dispos("m_mikata_c")']
        g = R._rank_groups(lines)
        self.assertEqual(g["n"], ["m_a_n", "m_b_n", "m_d"])
        self.assertEqual(g["h"], ["m_a_h", "m_b_h", "m_c_h", "m_d"])

    def test_reinforcements_read_from_rd_script(self):
        rd = '''@before_phase(turn_from=4, turn_to=4, phase="player")
def func_1():
    DisposSetMode("bmap9999_z01", 0, 1, 1)

@before_phase(turn_from=0, turn_to=0, phase="player")
def func_2():
    Dispos("bmap9999_z09_n")

@on_area(x1=1, y1=1, x2=2, y2=2, side="player", name="x")
def func_3():
    DisposRank("bmap9999_z02")
'''
        out = R.reinforcements(rd, "bmap9999", {"first", "z01", "z02", "z09"})
        self.assertEqual(out[0], (4, "player", ["z01"]))
        # z02 (an area) and z09 (turn 0) come on a schedule after the last one
        self.assertEqual([g for _t, _p, gs in out for g in gs], ["z01", "z02", "z09"])
        self.assertTrue(all(t >= 2 for t, _p, _g in out))


@unittest.skipUnless(os.environ.get("FE10_EXTRACTED_FILES"), "needs the extracted Radiant Dawn files")
class SheetTest(unittest.TestCase):
    def test_sandstorm_hidden(self):
        # 1-5's sandstorm (smok04) is a solid sheet without its animation: hidden, the ruins kept
        rd = Path(os.environ["FE10_EXTRACTED_FILES"]) / "zmap/bmap0106/map.cmp"
        raw = lz10.decompress(R.convert_map(rd.read_bytes(), "bmap0106", "rd0106"))
        files = {e.name: pak.read_pak_file_content(raw, e) for e in pak.read_pak_entries(raw)}
        from fe_modding.formats import gs_file
        smoke = gs_file.read_gs(files["smok04.gs"])
        self.assertTrue(all(c.flags & R.SHAPE_HIDDEN for cl in smoke.chunk_lists for c in cl))
        ruin = gs_file.read_gs(files["ruin_sand01.gs"])
        self.assertFalse(any(c.flags & R.SHAPE_HIDDEN for cl in ruin.chunk_lists for c in cl))


@unittest.skipUnless(os.environ.get("FE9_EXTRACTED_FILES") and os.environ.get("FE10_EXTRACTED_FILES"),
                     "set FE9_EXTRACTED_FILES and FE10_EXTRACTED_FILES to extracted files/ directories")
class DiscTest(unittest.TestCase):
    por = Path(os.environ.get("FE9_EXTRACTED_FILES", "."))
    rd = Path(os.environ.get("FE10_EXTRACTED_FILES", "."))

    def test_map_two_battles_share_brings_one_half(self):
        # Radiant Dawn's chapter 1-6: groups a_teki / b_teki on one map; the half with more enemies comes over
        d = self.rd / "zmap" / "bmap0107"
        self.assertEqual(R._half(d, "bmap0107"), "b")
        self.assertIsNone(R._half(self.rd / "zmap" / "bmap0302", "bmap0302"))
        enemies, squares = R._rd_units(d, "bmap0107")
        self.assertEqual(len([e for e in enemies if e.group == "first" and e.rank == "n"]), 21)
        self.assertTrue(all(y <= 22 for _x, y in squares))
        # each half a map of its own (borrow.SPLIT_MAPS): the bottom half's battle
        from fe_modding.map_randomizer import borrow
        self.assertEqual(borrow.disc_map_of("bmap0107a"), ("bmap0107", "a"))
        enemies, squares = R._rd_units(d, "bmap0107", "a")
        self.assertEqual(len([e for e in enemies if e.group == "first" and e.rank == "n"]), 13)
        self.assertTrue(all(y >= 26 for _x, y in squares))

    def test_doors_and_walls(self):
        from fe_modding.formats import map_file
        from fe_modding.formats.cmb import compile_source

        def bin_of(name):
            return R._map_bin((self.rd / "zmap" / name / "map.cmp").read_bytes())
        self.assertEqual(R.rd_doors(bin_of("bmap0105")), [(11, 9, "wall", True), (14, 9, "wall", True)])
        # a two-square gate: its model on one square, the other opens with it
        self.assertIn((21, 32, "door", False), R.rd_doors(bin_of("bmap0302")))
        flags, text = R.door_script(bin_of("bmap0205"))
        self.assertEqual(flags, ["rnd_dr_30_30"])  # (the wall at 26,23 is only broken)
        self.assertIn("SetFragile(26, 23, 30)", text)
        self.assertIn('@on_location(x=30, y=30, action="door", name="rnd_dr_30_30")', text)
        compile_source("@export\ndef Startup():\n    pass\n" + text)
        # converted: the door square is open ground under the roof layer's door, its object has the door bit
        out = R._map_bin(R.convert_map((self.rd / "zmap" / "bmap0105" / "map.cmp").read_bytes(), "bmap0105", "rd0105"))
        m = map_file.read_map_bytes(out)
        self.assertTrue(any((b.x, b.y) == (11, 9) and m.build_desc[b.desc_index].flag_bits_c & R.DOOR_C
                            for b in m.build_inst))
        self.assertEqual(map_file.pointer_string(out, m.unique_panel_roof[m.panel_index_roof[11][9]].terrain_type_ptr), "扉")
        self.assertNotEqual(map_file.pointer_string(out, m.unique_panel[m.panel_index[11][9]].terrain_type_ptr), "扉")

    def test_every_map_converts(self):
        from fe_modding.formats.cmb import compile_source, decompile, read_cmb
        data = R.PorData(self.por)
        chapters = S._chapters(self.por)
        for pool, rd_maps in zip(S.POOLS, R.RD_POOLS):
            slot = pool[0]
            raw_slot, slot_src = S._source(self.por, slot)
            slot_script = S._Script.of(slot, slot_src)
            army = R.slot_army(self.por, slot_script, chapters[slot].map_name)
            self.assertTrue(army.start["n"], slot)
            for rd_map in rd_maps:
                with self.subTest(rd_map=rd_map):
                    new = R.rd_name(rd_map)
                    map_cmp = R.convert_map((self.rd / "zmap" / rd_map / "map.cmp").read_bytes(), rd_map, new)
                    raw = lz10.decompress(map_cmp)
                    files = {e.name: pak.read_pak_file_content(raw, e) for e in pak.read_pak_entries(raw)}
                    self.assertFalse([n for n in files if n.endswith(".ga")])
                    m = map_file.read_map_bytes(files["map.bin"])
                    self.assertEqual(m.layout.game, "fe9")
                    self.assertTrue(all(o.filename + ".g" in files for o in m.build_desc))
                    names = {n for col in map_file.terrain_grid(files["map.bin"]) for n in col}
                    self.assertLessEqual(names, R.POR_TERRAIN)
                    ground = R.Ground(files["map.bin"], data)
                    src = decompile(read_cmb((self.rd / "Scripts" / f"C{rd_map[4:]}.cmb").read_bytes()), "x")[0]
                    enemies, _sq = R._rd_units(self.rd / "zmap" / rd_map, rd_map)
                    rd_waves = R.reinforcements(src, rd_map, {e.group for e in enemies})
                    dispos, battles, squares = R.convert_units(self.rd / "zmap" / rd_map, rd_map, new, ground,
                                                               {slot: army}, rd_waves)
                    self.assertGreaterEqual(len(squares), R.MIN_SQUARES)
                    first, waves, _boss = battles[slot]
                    self.assertEqual(len(waves), len(army.waves))
                    d = lz10.decompress(dispos)
                    sections = {}
                    for e in pak.read_pak_entries(d):
                        for s in dispo.parse_dispo(pak.read_pak_file_content(d, e)).sections:
                            sections[s.name] = s.units
                            if s.name.endswith("_mikata_c"):
                                # the game places a player record's own unit only for Ike (formationRecordSpawn)
                                self.assertEqual([u[F["pid"]] for u in s.units][:2], ["PID_IKE", R.NO_UNIT_PID])
                                self.assertEqual(s.units[0][F["flags"]] & dispo.FLAG_COMMANDER,
                                                 dispo.FLAG_COMMANDER)
                    for r in R.RANKS:
                        placed = sections[f"{first}_{r}"]
                        # the chapter's own enemies, as many as it has, each on a square its class can stand on
                        self.assertEqual(sorted(u[F["pid"]] for u in placed),
                                         sorted(u[F["pid"]] for u in army.start[r]))
                        for u in placed:
                            self.assertTrue(ground.stands(u[F["jid"]], u[F["pos2_x"]], u[F["pos2_y"]]), u[F["jid"]])
                    battle = S._Script.of(new, R.battle_source(new, first, waves,
                                                               slot_script.span("Opening2") is not None))
                    compile_source(S.splice(slot_script, battle, new, slot_triggers=R.SLOT_TRIGGERS),
                                   base=raw_slot)


if __name__ == "__main__":
    unittest.main()


class PlayerSquaresOntoGrid(unittest.TestCase):
    """Radiant Dawn's player squares can sit past the grid border (rd0407a's first group does): they move onto it."""

    class _Ground:
        box = (2, 8, 2, 8)

        def stands(self, _jid, x, y):
            return 2 <= x < 8 and 2 <= y < 8 and (x, y) != (5, 7)

    def test_squares_past_the_border_move_in_keeping_order(self):
        out = R.onto_grid([(5, 9), (3, 3), (5, 8), (3, 3)], self._Ground())
        self.assertEqual(out[1], (3, 3))
        self.assertEqual(len(out), 3)
        self.assertTrue(all(self._Ground().stands("", *q) for q in out))
        self.assertEqual(out[0], (5, 6))  # (5, 7) is a wall: the nearest free square (ties go north)
        self.assertEqual(out[2], (4, 7))


class SlotAlliesTest(unittest.TestCase):
    """Chapter 3's Marcia: its scene after the preparations places her only to send her away, and her arrival waits
    for a flag only the old map's area sets."""

    SOURCE = "\n".join([
        "@on_area(x1=8, y1=8, x2=23, y2=17, side=\"player\", name=None)",
        "def walked_in():",
        "    set(\"came\")",
        "",
        "@before_phase(turn_from=0, turn_to=0, phase=\"enemy\")",
        "def arrives():",
        "    if not get(\"done\") and get(\"came\"):",
        "        set(\"done\")",
        "        InstantDispos(\"bmap04_m01_c\")",
        ""])

    def test_area_flag_inside_a_longer_condition(self):
        script = S._Script.of("C04", self.SOURCE)
        span = next(sp for sp in script.spans if "before_phase" in script.decorators(sp))
        self.assertEqual(R._area_only_flags(script, script.flat_body(span)), ["came"])


class AlliesWhereTheArmyWalks(unittest.TestCase):
    """An ally (a flier above all) stands where the army can walk up to it, to be talked to."""

    class _Ground:
        box = (0, 6, 0, 3)
        w, h = 6, 3

        def inside(self, x, y):
            return 0 <= x < 6 and 0 <= y < 3

        def stands(self, jid, x, y):
            if not self.inside(x, y):
                return False
            return jid != R._FOOT or x != 2  # (a river down column 2: fliers only)

    def test_nearest_walkable_square_first(self):
        unit = [0] * (max(dispo.FIELD.values()) + 1)
        unit[dispo.FIELD["jid"]] = "JID_PEGASUSKNIGHT/F"
        out = R.place_allies([unit], self._Ground(), [(1, 1)], set())
        x, y = out[0][dispo.FIELD["pos2_x"]], out[0][dispo.FIELD["pos2_y"]]
        self.assertNotEqual(x, 2)
        self.assertLess(x, 2)
