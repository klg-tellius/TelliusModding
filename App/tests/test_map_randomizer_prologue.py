"""The FE9 PC Port map randomizer's Prologue on a borrowed map (fe_modding/map_randomizer/prologue.py)."""
import os
import unittest
from pathlib import Path

from fe_modding.map_randomizer import prologue as P

FILES = os.environ.get("FE9_EXTRACTED_FILES")


class _Ground:
    """A map every square of which is open, but for the squares in ``walls``."""

    def __init__(self, w, h, box, walls=()):
        self.w, self.h, self.box, self.walls = w, h, box, set(walls)

    def inside(self, x, y):
        x0, x1, y0, y1 = self.box
        return x0 <= x < x1 and y0 <= y < y1

    def walks(self, jid, x, y):
        return 0 <= x < self.w and 0 <= y < self.h and (x, y) not in self.walls

    def stands(self, jid, x, y):
        return self.inside(x, y) and self.walks(jid, x, y)


class PrologueTest(unittest.TestCase):
    def test_its_own_map_stays(self):
        self.assertEqual(P.offset(_Ground(16, 14, (3, 13, 3, 11))), (0, 0))

    def test_the_layout_goes_to_the_middle_of_a_bigger_map(self):
        dx, dy = P.offset(_Ground(40, 40, (5, 35, 5, 35)))
        self.assertLessEqual(abs(dx - 13), 1)
        self.assertLessEqual(abs(dy - 14), 1)

    def test_a_wall_on_a_path_moves_it(self):
        # (Boyd walks down column 9: a wall at (9 + 13, 4 + 14) on the bigger map's best offset)
        free = P.offset(_Ground(40, 40, (5, 35, 5, 35)))
        walled = P.offset(_Ground(40, 40, (5, 35, 5, 35), walls={(9 + free[0], 4 + free[1])}))
        self.assertNotEqual(free, walled)

    def test_a_map_too_small_is_squeezed(self):
        ground = _Ground(11, 10, (1, 10, 1, 9))
        self.assertIsNone(P.offset(ground))
        to = P.layout(ground)
        self.assertFalse(to.exact)
        placed = [to(*sq) for sq in P._PLACED]
        self.assertEqual(len(set(placed)), len(placed))  # (its people start apart)
        self.assertTrue(all(ground.stands(P.FOOT, *to(x, y)) for x, y in P.SQUARES
                            if (x, y) != P._PARKED and (x, y) not in P._ASIDE))

    def test_people_out_of_the_way_stay_past_the_grid(self):
        # (Greil, once he joins, attacks every unit he can reach: Mist and beaten Boyd stand where none can walk)
        ground = _Ground(11, 10, (1, 10, 1, 9))
        to = P.layout(ground)
        aside = [to(*sq) for sq in P._ASIDE]
        self.assertEqual(len(set(aside)), len(aside))
        self.assertTrue(all(ground.walks(P.FOOT, *q) and not ground.inside(*q) for q in aside))
        self.assertEqual(to(1, 5)[0], 0)  # (Boyd's spot, left of the grid as on his own map)

    def test_a_squeezed_layout_stays_on_ground_it_can_walk_over(self):
        # (a wall across the map at column 4: the bigger side, right of it, takes everyone)
        ground = _Ground(11, 10, (1, 10, 1, 9), walls={(4, y) for y in range(10)})
        to = P.layout(ground)
        self.assertTrue(all(to(x, y)[0] > 4 for x, y in P.SQUARES if (x, y) != P._PARKED))  # (past the grid too)

    def test_boyd_walks_in_straight(self):
        # (a wall right above his battle square: he starts on it)
        free = P.layout(_Ground(11, 10, (1, 10, 1, 9)))
        bx, by = free(9, 7)
        sx, sy = free(9, 0)
        self.assertEqual(sx, bx)
        self.assertLess(sy, by)
        walled = P.layout(_Ground(11, 10, (1, 10, 1, 9), walls={(bx, by - 1)}))
        self.assertEqual(walled(9, 0), walled(9, 7))

    def test_a_squeezed_layout_parks_boyd_out_of_sight(self):
        self.assertEqual(P.layout(_Ground(11, 10, (1, 10, 1, 9)))(15, 13), (10, 9))

    def test_a_squeezed_layout_walks_to_the_ends(self):
        to = P.layout(_Ground(11, 10, (1, 10, 1, 9)))
        source = ('    MapLoad("bmap01")\n    UnitMoveDirByPID("PID_MIST", "6666")\n' + '    Focus(1, 1)\n' * 9 +
                  '        if v2 < 7 and v3 > 7:\n')
        out = P.moved_source(source, to, "rd0110")
        x, y = to(4, 7)
        self.assertIn(f'UnitMovePosByPID("PID_MIST", {x}, {y})', out)
        self.assertNotIn("UnitMoveDirByPID", out)

    def test_an_exact_layout_keeps_its_walks(self):
        to = P.layout(_Ground(40, 40, (5, 35, 5, 35)))
        source = ('    MapLoad("bmap01")\n    UnitMoveDirByPID("PID_MIST", "6666")\n' + '    Focus(1, 1)\n' * 9 +
                  '        if v2 < 7 and v3 > 7:\n')
        self.assertIn('UnitMoveDirByPID("PID_MIST", "6666")', P.moved_source(source, to, "rd0101"))

    def test_moved_source(self):
        source = ('    MapLoad("bmap01")\n    UnitSetPosDirByPID("PID_BOLE_MAP1", 15, 13, 4)\n'
                  '    InstantFocus(4, 7)\n    Focus(5, 6)\n    InstantFocus(5, 8)\n    Focus(6, 8)\n'
                  '    UnitSetPosDirByPID("PID_BOLE_MAP1", 9, 0, 4)\n    UnitMovePosByPID("PID_MIST", 5, 2)\n'
                  '    UnitMovePosByPID("PID_BOLE_MAP1", 1, 5)\n    UnitMovePosByPID("PID_GREIL_MAP1", 3, 6)\n'
                  '        if v2 < 7 and v3 > 7:\n    InstantSetMapCamera(-55, 55, 18)\n')
        out = P.moved_source(source, P.Layout(lambda x, y: (x + 2, y - 1), exact=True), "pb29")
        self.assertIn('MapLoad("pb29")', out)
        self.assertIn('UnitSetPosDirByPID("PID_BOLE_MAP1", 17, 12, 4)', out)
        self.assertIn("InstantFocus(6, 6)", out)
        self.assertIn('UnitMovePosByPID("PID_GREIL_MAP1", 5, 5)', out)
        self.assertIn("if v2 < 9 and v3 > 6:", out)
        self.assertIn("InstantSetMapCamera(-55, 55, 18)", out)  # (a camera angle, not a square)

    def test_another_script_is_refused(self):
        with self.assertRaises(P.PrologueError):
            P.moved_source('    MapLoad("bmap01")\n    Focus(1, 2)\n', P.Layout(lambda x, y: (x, y), exact=True), "pb29")

    @unittest.skipUnless(FILES, "needs FE9_EXTRACTED_FILES")
    def test_the_disc_script_moves(self):
        from fe_modding.formats.cmb import compile_source
        from fe_modding.map_randomizer import shuffle
        raw, source = shuffle._source(Path(FILES), "C01")
        out = P.moved_source(source, P.Layout(lambda x, y: (x + 3, y + 3), exact=True), "pb29")
        self.assertIn('UnitMovePosByPID("PID_GREIL_MAP1", 6, 9)', out)
        compile_source(out, base=raw)

    @unittest.skipUnless(FILES, "needs FE9_EXTRACTED_FILES")
    def test_the_groups_move(self):
        from fe_modding.formats import dispo, lz10, pak
        files = Path(FILES)
        base = (files / "zmap" / "bmap29" / "dispos.cmp").read_bytes()
        out = P.with_groups(files, base, "pb29", P.Layout(lambda x, y: (x + 3, y + 3), exact=True))
        raw = lz10.decompress(out)
        names = {}
        for e in pak.read_pak_entries(raw):
            for s in dispo.parse_dispo(pak.read_pak_file_content(raw, e)).sections:
                names[s.name] = s
        greil = names["bmap01_first_g_n"].units[0]
        self.assertEqual((greil[dispo.FIELD["pos_x"]], greil[dispo.FIELD["pos_y"]]), (13, 8))
        self.assertIn("bmap29_first_n", names)  # (the map's own groups stay)


if __name__ == "__main__":
    unittest.main()


@unittest.skipUnless(FILES, "needs FE9_EXTRACTED_FILES")
class DiscWalksTest(unittest.TestCase):
    def test_every_walk_is_known(self):
        import re
        from fe_modding.map_randomizer import shuffle
        _raw, source = shuffle._source(Path(FILES), "C01")
        walks = set(re.findall(r'UnitMoveDirByPID\("([^"]+)", "([^"]+)"\)', source))
        self.assertEqual(walks, set(P.WALKS))
