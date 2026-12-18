"""The FE9 PC Port map randomizer's battle map shuffle (spliced chapter scripts)."""
import os
import unittest
from pathlib import Path

from fe_modding.map_randomizer import shuffle as S

SLOT = '''# function 0
@export
def Startup():
    regist("slot flag")
    RegistBaseFlags()

# function 1
@export
def RegistBaseFlags():
    pass

# function 2
@on_base_talk(flag=None, mpid="MPID_MIST", stars=1)
def func_2():
    TalkEvent("MS_98_BASE")

# function 3
@export
def Opening0():
    MapLoad("bmap98")
    TalkEvent("MS_98_OP")

# function 4
@export
def Opening1():
    MapLoad("bmap98")
    InstantDispos("bmap98_mikata_c")
    TalkEvent("MS_98_OP2")

# function 5
@export
def Opening2():
    TalkEvent("MS_98_PREP")

# function 6
@export
def FinalDisposition():
    InstantDisposRank("bmap98_first")

# function 7
@export
def RestoreSallyDisposition():
    SallySetByGroup("bmap98_mikata_c")

# function 8 - Before a phase starts
@before_phase(turn_from=3, turn_to=3, phase="player")
def func_8():
    Dispos("bmap98_z01_n")

# function 9 - Map goal achieved
@on_complete(flag="gf_complete")
def func_9():
    MapFree()
    TalkEvent("MS_98_ED")
'''

MAPC = '''# function 0
@export
def Startup():
    regist("map flag")
    RegistLocationFlags()

# function 1
@export
def RegistLocationFlags():
    pass

# function 2
def func_2():
    MapLoad("bmap99")
    InstantDisposRank("bmap99_first")
    Dispos("bmap99_event_01_c")
    SallySetByGroup("bmap99_mikata_c")
    SetGrid(-1)
    UnitForcedSallyByPID("PID_IKE")
    UnitForcedSallyByPID("PID_TIAMAT")

# function 3
@export
def Opening0():
    func_2()

# function 4
@export
def Opening2():
    Dispos("bmap99_z00_n")
    Dispos("bmap99_m01_c")
    TalkEvent("MS_99_PREP")

# function 5
@export
def FinalDisposition():
    InstantDisposRank("bmap99_first")

# function 6
@export
def RestoreSallyDisposition():
    SallySetByGroup("bmap99_mikata_c")

# function 7
def func_7():
    set("gf_complete")

# function 8 - A unit dies in battle
@on_death(pid="PID_BOSS99")
def func_8():
    func_7()
'''


class SpliceTest(unittest.TestCase):
    def setUp(self):
        self.out = S.splice(S._Script.of("C98", SLOT), S._Script.of("C99", MAPC), "bmap99", {"bmap99_z00_n"})

    def test_slot_story_kept_and_its_battle_left_out(self):
        self.assertIn('TalkEvent("MS_98_OP2")', self.out)
        self.assertIn('TalkEvent("MS_98_ED")', self.out)  # the ending
        self.assertIn('TalkEvent("MS_98_BASE")', self.out)
        self.assertNotIn("bmap98_z01_n", self.out)  # the slot's reinforcements
        self.assertNotIn('InstantDisposRank("bmap98_first")', self.out)  # its FinalDisposition

    def test_map_chapter_battle_added_with_renamed_helpers(self):
        self.assertIn('@on_death(pid="PID_BOSS99")', self.out)
        self.assertIn("def m_func_7():", self.out)
        self.assertIn("    m_func_7()", self.out)
        self.assertNotIn("TalkEvent(\"MS_99_PREP\")", self.out)  # its post-preparations story

    def test_openings_wrapped_with_the_battle_map(self):
        self.assertIn("def rnd_slot_opening():", self.out)
        self.assertIn("def rnd_slot_prep_scene():", self.out)
        self.assertIn("@export\ndef Opening1():\n    rnd_slot_opening()\n    rnd_slot_prep_scene()\n    rnd_battle_map()",
                      self.out)
        battle = self.out.split("def rnd_battle_map():")[1].split("\n\n")[0]
        self.assertIn('MapLoad("bmap99")', battle)
        self.assertIn("RestoreSallyDisposition()", battle)
        self.assertIn('InstantDisposFirst("bmap99_mikata_c")', battle)
        self.assertIn("FinalDisposition()", battle)
        self.assertIn("SetGrid(-1)", battle)
        self.assertIn('UnitForcedSallyByPID("PID_IKE")', battle)
        self.assertNotIn("PID_TIAMAT", battle)
        self.assertNotIn("event", battle)

    def test_new_opening2_places_only_the_enemies(self):
        opening2 = self.out.split("@export\ndef Opening2():")[1]
        self.assertIn('InstantDispos("bmap99_z00_n")', opening2)
        self.assertNotIn("bmap99_m01_c", opening2)

    def test_startup_has_both_flags(self):
        startup = self.out.split("def Startup():")[1].split("\n\n")[0]
        self.assertIn('regist("slot flag")', startup)
        self.assertIn('regist("map flag")', startup)
        self.assertIn("RegistLocationFlags()", startup)

    def test_compiles(self):
        from fe_modding.formats.cmb import compile_source
        compile_source(self.out)


@unittest.skipUnless(os.environ.get("FE9_EXTRACTED_FILES"), "set FE9_EXTRACTED_FILES to an extracted files/ directory")
class DiscTest(unittest.TestCase):
    def test_every_pair_splices_and_compiles(self):
        from fe_modding.formats.cmb import compile_source
        files = Path(os.environ["FE9_EXTRACTED_FILES"])
        chapters = S._chapters(files)
        sources = {c: S._source(files, c) for pool in S.POOLS for c in pool}
        for pool in S.POOLS:
            for slot in pool:
                for mapc in pool:
                    if slot == mapc:
                        continue
                    with self.subTest(slot=slot, mapc=mapc):
                        battle_map = chapters[mapc].map_name
                        out = S.splice(S._Script.of(slot, sources[slot][1]), S._Script.of(mapc, sources[mapc][1]),
                                       battle_map, S.enemy_groups(files, battle_map))
                        self.assertIn(f'MapLoad("{battle_map}")', out.split("def rnd_battle_map():")[1])
                        compile_source(out, base=sources[slot][0])


if __name__ == "__main__":
    unittest.main()
