"""The FE9 PC Port map randomizer's bosses (fe_modding.map_randomizer.bosses)."""
import io
import os
import unittest
from pathlib import Path

from fe_modding.formats import fe9_portraits, lz10, tpl
from fe_modding.map_randomizer import bosses as B


class TableTest(unittest.TestCase):
    def test_slot_chapters(self):
        for n in (0, 1, 16):
            self.assertNotIn(n, B.SLOT_CHAPTERS)
        for n in (8, 18, 21, 22, 29, 31):
            self.assertIn(n, B.SLOT_CHAPTERS)

    def test_laguz_forms(self):
        for un, tr in B.LAGUZ_FORMS.values():
            self.assertTrue(un.startswith(("JID_BEAST", "JID_BIRD", "JID_DRAGON")), un)
            self.assertIn(tr, B.LAGUZ_FORMS)

    def test_cpp_rows(self):
        por = [B.PorBoss(2, "PID_X", ("JID_A", "JID_B"), 0, False, "MS_02_BT", "MS_02_DIE")]
        rd = [B.RdBoss("JELD", "Jarod", ("JID_SOLDIER", "JID_HALBERDIER"), False, (1, 2), (3, 4), (5, 6))]
        text = B.cpp_rows(por, rd)
        self.assertIn('{2, "PID_X", "JID_A", "JID_B", 0, 0, "MS_02_BT", "MS_02_DIE"},', text)
        self.assertIn('{"JELD", "Jarod", "JID_SOLDIER", "JID_HALBERDIER", 0, 1, 2, 3, 4, 5, 6},', text)


@unittest.skipUnless(os.environ.get("FE9_EXTRACTED_FILES") and os.environ.get("FE10_EXTRACTED_FILES"),
                     "set FE9_EXTRACTED_FILES and FE10_EXTRACTED_FILES to extracted files/ directories")
class DiscTest(unittest.TestCase):
    por = Path(os.environ.get("FE9_EXTRACTED_FILES", "."))
    rd = Path(os.environ.get("FE10_EXTRACTED_FILES", "."))

    def test_por_bosses(self):
        rows = B.por_bosses(self.por)
        self.assertEqual(sorted({b.chapter for b in rows}), list(B.SLOT_CHAPTERS))
        self.assertEqual(len({b.pid for b in rows}), len(rows))
        self.assertEqual([b.pid for b in rows if b.laguz], ["PID_CHIGU", "PID_NAESALA", "PID_ENA"])
        two = [b.pid for b in rows if b.chapter in (10, 20, 31)]
        self.assertEqual(two, ["PID_KOTAHU", "PID_NEDATA", "PID_HOMAS", "PID_NAESALA", "PID_ASHNARD", "PID_ASHNARD2"])

    def test_rd_bosses_and_portraits(self):
        rows = B.rd_bosses(self.rd)
        self.assertEqual([b.name for b in rows], list(B.RD_BOSSES))
        retail = lz10.decompress((self.por / "Face" / "IKE.cms").read_bytes())
        retail_sizes = [(i.width, i.height) for i in tpl.read_tpl_image_info(io.BytesIO(retail))]
        for b in rows:
            with self.subTest(boss=b.name):
                self.assertTrue(b.english.isprintable())
                for x, y in (b.left_eye, b.right_eye, b.mouth):
                    self.assertTrue(0 <= x < 192 and 0 <= y < 128)
                face = lz10.decompress(B.por_face((self.rd / "Face" / f"{b.name}.cms").read_bytes()))
                infos = tpl.read_tpl_image_info(io.BytesIO(face))
                self.assertEqual(len(infos), len(retail_sizes))
                self.assertEqual((infos[0].width, infos[0].height), fe9_portraits.FACE_BODY_SIZE)
                self.assertEqual((infos[13].width, infos[13].height), fe9_portraits.MENU_FACE_SIZE)
                # body, mouths and eyes share one palette; the menu face has its own
                self.assertEqual(len({i.palette_offset for i in infos[:13]}), 1)


if __name__ == "__main__":
    unittest.main()
