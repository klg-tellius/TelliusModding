"""Recruit Chapters (fe_modding.map_randomizer.recruits)."""
import os
import unittest
from pathlib import Path

from fe_modding.map_randomizer import recruits as R

DISC = Path(os.environ.get("FE9_EXTRACTED_FILES", "G:/ROM/por_work/GFEE01/files"))


class RecruitsTest(unittest.TestCase):
    def test_flag_names(self):
        self.assertEqual(R.flag("PID_ZIHARK"), "rnd_rc_zihark")

    def test_talks_go_into_startup_once(self):
        src = 'def Startup():\n    regist("a")\n\ndef Opening0():\n    pass\n'
        out = R.with_talks(src, ["rnd_rc_x"], "\n# the map randomizer's Recruit Chapters: x\n")
        self.assertIn('def Startup():\n    regist("rnd_rc_x")\n    regist("a")', out)
        self.assertEqual(R.with_talks(out, ["rnd_rc_x"], "\n# the map randomizer's Recruit Chapters: x\n"), out)


@unittest.skipUnless((DISC / "Scripts" / "C12.cmb").exists(), "needs the extracted disc")
class RecruitsDiscTest(unittest.TestCase):
    def test_every_recruit_has_talks_and_ike_among_them(self):
        for pid, home in R.RECRUITS:
            talks = R.talks(DISC, pid, home)
            self.assertTrue(talks, pid)
            self.assertTrue(any(t.first == "PID_IKE" or t.second == "PID_IKE" for t in talks), pid)

    def test_rows_and_a_script_with_the_talks(self):
        rows = R.recruit_rows(DISC)
        self.assertEqual(len(rows), len(R.RECRUITS))
        self.assertIn('"PID_ZIHARK", "C12", 12, "rnd_rc_zihark"', rows[1])
        data = R.script_with_talks((DISC / "Scripts" / "C05.cmb").read_bytes(), "C05.cmb", DISC, "")
        self.assertGreater(len(data), (DISC / "Scripts" / "C05.cmb").stat().st_size)


if __name__ == "__main__":
    unittest.main()
