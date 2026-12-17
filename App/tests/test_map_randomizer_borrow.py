"""The FE9 PC Port map randomizer's borrowed battles (fe_modding/map_randomizer/borrow.py)."""
import os
import unittest
from pathlib import Path

from fe_modding.formats.cmb import compile_source
from fe_modding.map_randomizer import borrow as B
from fe_modding.map_randomizer import goals as G

ON_DEATH = '''# function 0
@on_death(pid="PID_BOSS")
def func_0():
    TalkEvent("MS_99_DIE")
    if get("x"):
        return 0
    set("gf_complete")
'''


class BorrowTest(unittest.TestCase):
    def test_size_pools(self):
        self.assertEqual([B.size_pool(a) for a in (160, 300, 301, 470, 471, 620, 621, 961)], [0, 0, 1, 1, 2, 2, 3, 3])

    def test_por_name(self):
        self.assertEqual(B.por_name("bmap05"), "pb05")

    def test_every_pool_map_is_in_one_pool(self):
        maps = [m for scripts, rd in B.POOLS for m in scripts + rd]
        self.assertEqual(len(maps), len(set(maps)))
        self.assertNotIn("C18", maps)  # (Chapter 17: its parts hand over to each other)
        self.assertIn("C17", maps)     # (Chapter 16)

    def test_tiny_pool_has_the_prologue_and_the_duel(self):
        scripts, rd = B.POOLS[B.TINY]
        self.assertEqual(set(scripts), {"C01", "C29"})
        self.assertTrue(rd)
        self.assertIn("C31", B.POOLS[3][0])

    def test_own_goal_slots_get_no_goal_kinds(self):
        self.assertEqual(set(B.OWN_GOAL), {"C01", "C29", "C31"})

    def test_the_prologue_moves_whole(self):
        # (its scenes walk its people on set squares: it moves onto a borrowed map by one offset, prologue.py)
        self.assertNotIn("C01", B.OWN_MAP)
        self.assertIn("C01", B.POOLS[B.TINY][0])
        self.assertIn("after_action", B.OWN_GOAL["C31"])  # (Ashnard's second form on Hard)

    def test_goal_bits(self):
        bits = G.GOAL_BITS
        self.assertEqual(B.goal_bits(None, None), bits["rout"] | bits["defend"] | bits["arrive"] | bits["escape"])
        self.assertEqual(B.goal_bits("PID_X", (3, 4)), sum(bits.values()))
        self.assertFalse(B.goal_bits("PID_X", None) & bits["seize"])

    def test_boss_death_ends_the_battle_when_switched_on(self):
        out = B._boss_on_death(G.switch_off_goal(ON_DEATH), "PID_BOSS")
        self.assertNotIn('set("gf_complete")\n    if', out)
        self.assertEqual(out.count(f'if get("{B.BOSS_FLAG}"):'), 2)  # before the early return and at the end
        self.assertIn(G.OFF, out)

    def test_boss_death_added_when_the_slot_has_none(self):
        out = B._boss_on_death("# nothing\n", "PID_BOSS")
        self.assertIn('@on_death(pid="PID_BOSS")', out)

    def test_goal_block_has_every_goal_off_the_map(self):
        block = B.goal_block()
        for square in (B.SEIZE_SQUARE, G.ARRIVE_SQUARE, G.ESCAPE_SQUARE):
            self.assertIn(f"x={square[0]}, y={square[1]}", block)
        self.assertIn(f"turn_from={G.DEFEND_TURN}", block)
        self.assertIn(f'get("{B.ROUT_FLAG}")', block)


@unittest.skipUnless(os.environ.get("FE9_EXTRACTED_FILES"), "set FE9_EXTRACTED_FILES to an extracted files/ directory")
class BorrowDiscTest(unittest.TestCase):
    def test_furniture_of_a_village_and_ballista_chapter(self):
        from fe_modding.map_randomizer import shuffle
        files = Path(os.environ["FE9_EXTRACTED_FILES"])
        _raw, source = shuffle._source(files, "C25")
        script = shuffle._Script.of("C25", source)
        setup, extra = B.furniture(script, "bmap25")
        self.assertTrue(any(ln.startswith("SetShooter(") for ln in setup))
        self.assertIn('action="visit"', extra)
        self.assertNotIn('action="arrive"', extra)
        self.assertIn("BuildInstHide(13, 10)", setup)

    def test_por_sites_put_ike_first(self):
        from fe_modding.map_randomizer import rd_maps, shuffle
        files = Path(os.environ["FE9_EXTRACTED_FILES"])
        _raw, source = shuffle._source(files, "C05")
        enemies, squares, _waves = B.por_sites(files, rd_maps.PorData(files), shuffle._Script.of("C05", source), "bmap05")
        self.assertGreaterEqual(len(enemies), rd_maps.MIN_ENEMIES)
        self.assertTrue(squares)

    def test_defend_turns_by_field_size(self):
        from fe_modding.map_randomizer import rd_maps
        files = Path(os.environ["FE9_EXTRACTED_FILES"])
        small = B.defend_turns(rd_maps._map_bin((files / "zmap" / "bmap05" / "map.cmp").read_bytes()))
        large = B.defend_turns(rd_maps._map_bin((files / "zmap" / "bmap27" / "map.cmp").read_bytes()))
        self.assertEqual(small, 6)
        self.assertTrue(6 <= small < large <= 12)

    def test_set_mode_first_placements_count(self):
        # Boyd (the Prologue) and Chapter 2's boss come by InstantDisposFirstSetMode: a borrowed map brings them
        from fe_modding.map_randomizer import rd_maps, shuffle
        files = Path(os.environ["FE9_EXTRACTED_FILES"])
        for script, battle_map, pid in (("C01", "bmap01", "PID_BOLE_MAP1"), ("C03", "bmap03", None)):
            parsed = shuffle._Script.of(script, shuffle._source(files, script)[1])
            army = rd_maps.slot_army(files, parsed, battle_map)
            setup = "\n".join(shuffle._battle_setup(parsed, battle_map))
            self.assertIn("InstantDisposFirstSetMode(", setup)
            if pid is not None:
                from fe_modding.formats import dispo
                self.assertIn(pid, [u[dispo.FIELD["pid"]] for u in army.start["h"]])

    def test_goal_block_compiles(self):
        compile_source("@export\ndef Startup():\n    pass\n" + B.goal_block())

    def test_slot_allies_come_over(self):
        # Titania's turn-3 arrival (Chapter 2), Greil's party (Chapter 7: the fort area's flag becomes turn 3), and
        # Mist and Rolf from Chapter 9's scene after the preparations (not its _EV stand-ins)
        from fe_modding.map_randomizer import rd_maps, shuffle
        files = Path(os.environ["FE9_EXTRACTED_FILES"])

        def allies(script, battle_map):
            parsed = shuffle._Script.of(script, shuffle._source(files, script)[1])
            return rd_maps.slot_allies(files, parsed, battle_map)

        c03 = {a.group: a for a in allies("C03", "bmap03")}
        self.assertIn('turn_from=3', c03["bmap03_m01_c"].when)
        c08 = {a.group: a for a in allies("C08", "bmap08")}
        greil = c08["bmap08_m01_c"]
        self.assertIn('turn_from=3, turn_to=3', greil.when)
        trigger = "\n".join(rd_maps.ally_trigger(greil, {"bmap08_m01_c": "pb05_a02_c08_c"}, "rnd_ally2"))
        self.assertIn('InstantDispos("pb05_a02_c08_c")', trigger)
        self.assertNotIn("UnitGetByPos", trigger)
        self.assertNotIn("bmap08_", trigger)
        compile_source("@export\ndef Startup():\n    pass\n\n" + trigger)
        c10 = {a.group: a for a in allies("C10", "bmap10")}
        self.assertEqual(c10["bmap10_m02_c"].when, "prep")
        pids = [u[0] for a in c10.values() for u in a.units]
        self.assertIn("PID_MIST", pids)
        self.assertIn("PID_LOFA", pids)
        self.assertFalse(any(p.endswith("_EV") for a in c10.values() if a.when == "prep" for p in [u[0] for u in a.units]))


if __name__ == "__main__":
    unittest.main()
