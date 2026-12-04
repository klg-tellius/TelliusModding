import os
import unittest
from pathlib import Path

from fe_modding.content import graph


class GraphTablesTest(unittest.TestCase):
    def test_links_name_known_kinds(self):
        self.assertEqual(graph.validate_graph(), [])

    def test_numbered_kinds_are_allocated(self):
        allocated = graph.allocated_kinds()
        for kind in ("item_icon", "skill_icon", "sound", "chapter", "battle_model"):
            self.assertIn(kind, allocated)
        self.assertNotIn("item", allocated)

    def test_skills_cannot_be_added(self):
        self.assertEqual(graph.KINDS["skill"].naming, graph.FIXED)


FILES = os.environ.get("FE9_EXTRACTED_FILES")


@unittest.skipUnless(FILES, "set FE9_EXTRACTED_FILES to an extracted Path of Radiance files/ directory")
class VanillaGraphTest(unittest.TestCase):
    def test_every_link_resolves_or_is_a_known_gap(self):
        results = graph.check_vanilla(Path(FILES))
        names = {r.link for r in results}
        self.assertLessEqual(set(graph.VANILLA_GAPS), names)
        for result in results:
            self.assertGreater(result.checked, 0, result.link)
            if result.link not in graph.VANILLA_GAPS:
                self.assertEqual(result.missing, [], result.line())


if __name__ == "__main__":
    unittest.main()
