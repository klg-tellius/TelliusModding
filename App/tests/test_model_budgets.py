"""The vanilla model figures an import is compared with, by game: Path of
Radiance and Radiant Dawn map models, battle models and chapter terrains."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fe_modding import rig_tools
from fe_modding.formats import gs_stats

RD_FILES = os.environ.get("FE10_EXTRACTED_FILES")


class ReferenceLimitTests(unittest.TestCase):
    def test_each_game_has_its_own_figures(self):
        self.assertEqual(gs_stats.reference_limits("map", "fe9")["triangles"], 853)
        self.assertEqual(gs_stats.reference_limits("map", "fe10")["triangles"], 1280)
        self.assertEqual(gs_stats.reference_limits("battle", "fe9")["triangles"], 8840)
        self.assertEqual(gs_stats.reference_limits("battle", "fe10")["triangles"], 15122)
        self.assertEqual(gs_stats.reference_limits("terrain", "fe10")["triangles"], 30837)
        self.assertEqual(gs_stats.map_median_triangles("fe10"), 502)
        self.assertEqual(gs_stats.texpack_limit("fe10"), gs_stats.RD_MAP_TEXPACK_LIMIT)

    def test_an_unknown_game_reads_as_path_of_radiance(self):
        self.assertIs(gs_stats.reference_limits("map", ""), gs_stats.MAP_BODY_LIMITS)
        self.assertEqual(gs_stats.texpack_limit(""), gs_stats.MAP_TEXPACK_LIMIT)
        self.assertEqual(gs_stats.map_median_triangles(), 444)

    def test_radiant_dawn_figures_are_not_below_path_of_radiance_ones_for_triangles(self):
        for kind in ("map", "battle", "terrain"):
            self.assertGreater(gs_stats.reference_limits(kind, "fe10")["triangles"],
                               gs_stats.reference_limits(kind, "fe9")["triangles"])


class ContainerGameTests(unittest.TestCase):
    def setUp(self):
        from fe_modding.gui import model_viewer
        self.mv = model_viewer
        self.tmp = tempfile.TemporaryDirectory()
        self.files = Path(self.tmp.name) / "files"
        for rel in ("ymu/soldier", "zu/fig1", "zmap/bmap01"):
            (self.files / rel).mkdir(parents=True)

    def tearDown(self):
        self.tmp.cleanup()

    def test_the_disc_data_file_names_the_game(self):
        (self.files / "FE10Data.cms").write_bytes(b"")
        self.assertEqual(self.mv.container_game(self.files / "ymu/soldier/pack.cmp"), "fe10")
        self.assertEqual(self.mv.container_game(self.files / "zmap/bmap01/map.cmp"), "fe10")

    def test_path_of_radiance_disc(self):
        (self.files / "FE8Data.bin").write_bytes(b"")
        self.assertEqual(self.mv.container_game(self.files / "ymu/soldier/pack.cmp"), "fe9")

    def test_without_a_data_file_the_container_shape_decides(self):
        self.assertEqual(self.mv.container_game(self.files / "zu/fig1/pack.cmp"), "fe10")
        self.assertEqual(self.mv.container_game(self.files / "zu/fig1/fig1_ax.pak"), "fe9")
        self.assertEqual(self.mv.container_game(self.files / "ymu/soldier/pack.cmp"), "fe9")


class RigCheckGameTests(unittest.TestCase):
    def _bones(self, count):
        return [SimpleNamespace(name=f"b{k}", parent_index=k - 1) for k in range(count)]

    def _bone_warnings(self, findings):
        return [f for f in findings if "more than any" in f.text]

    def test_a_battle_skeleton_is_compared_with_its_own_game(self):
        bones = self._bones(200)  # above Path of Radiance's 113, below Radiant Dawn's 260
        self.assertTrue(self._bone_warnings(rig_tools.rig_check(bones, [], battle=True)))
        self.assertFalse(self._bone_warnings(rig_tools.rig_check(bones, [], battle=True, game="fe10")))


@unittest.skipUnless(RD_FILES, "set FE10_EXTRACTED_FILES to the extracted Radiant Dawn files folder")
class RadiantDawnDiscTests(unittest.TestCase):
    def test_the_largest_map_model_is_within_the_radiant_dawn_figures(self):
        from fe_modding.gui import model_viewer as mv

        container = Path(RD_FILES) / "ymu/sanaki_sigrun2/pack.cmp"
        self.assertEqual(mv.container_game(container), "fe10")
        self.assertEqual(mv.map_triangle_budget(container), 1280)


if __name__ == "__main__":
    unittest.main()
