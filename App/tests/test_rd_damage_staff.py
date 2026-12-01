import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fe_modding.game_code import entries_fe10, ppc, rd_damage_staff  # noqa: F401
from fe_modding.game_code.catalog import CATALOG, CAVE_ADDRESS, Session, State, in_cave
from fe_modding.game_code.dol import Dol
from fe_modding.game_code.versions import RADIANT_DAWN_VERSIONS


def _retail_us_dol() -> Path | None:
    files = os.environ.get("FE10_EXTRACTED_FILES")
    path = Path(files).parent / "sys" / "main.dol" if files else None
    return path if path is not None and path.is_file() else None


class DamageStaffDefinitionTest(unittest.TestCase):
    def test_poison_sites(self):
        for tunable_id, address, expect, default, maximum in (
                ("rd.poison.damage_minimum", 0x80054418, "3803", 1, 100),
                ("rd.poison.damage_values", 0x80054410, "3860", 3, 27),
                ("rd.poison.duration", 0x8002A678, "38A0", 5, 6)):
            tunable = CATALOG.entries[tunable_id]
            field, = tunable.versions["RFEE01"]
            self.assertEqual((field.address, field.kind, field.expect, tunable.default, tunable.maximum),
                             (address, "imm16s", bytes.fromhex(expect), default, maximum))
        # The damage is sign-extended from a byte: the largest setting stays at or below 127.
        largest = (CATALOG.entries["rd.poison.damage_minimum"].maximum
                   + CATALOG.entries["rd.poison.damage_values"].maximum - 1)
        self.assertLessEqual(largest, 127)

    def test_damage_staff_hooks(self):
        edits = CATALOG.entries["rd.staves.damage_staff"].versions["RFEE01"]
        call, step = edits[0], edits[1]
        self.assertEqual((call.address, call.original), (0x801C9FA8, ppc.bl(0x801C9FA8, 0x80076D48).to_bytes(4, "big")))
        self.assertEqual(call.patched, ppc.bl(0x801C9FA8, rd_damage_staff._REGISTER).to_bytes(4, "big"))
        self.assertEqual((step.address, step.original, step.patched),
                         (0x8037AEB0, bytes.fromhex("80049618"), rd_damage_staff._DEATH.to_bytes(4, "big")))
        cave = [edit for edit in edits[2:]]
        self.assertTrue(all(in_cave(edit.address, edit.length) for edit in cave))
        spans = sorted((edit.address, edit.address + edit.length) for edit in cave)
        self.assertTrue(all(end <= start for (_, end), (start, _) in zip(spans, spans[1:])))
        self.assertGreaterEqual(spans[0][0], CAVE_ADDRESS + 0xC40)
        self.assertLessEqual(spans[-1][1], CAVE_ADDRESS + 0x1000)
        name = next(edit for edit in cave if edit.address == rd_damage_staff._NAME)
        self.assertEqual(name.patched, b"IID_DAMAGEROD_UFX\0")

    def test_cave_does_not_overlap_other_radiant_dawn_entries(self):
        mine = [(e.address, e.address + e.length)
                for e in CATALOG.entries["rd.staves.damage_staff"].versions["RFEE01"] if in_cave(e.address)]
        for entry in CATALOG.entries.values():
            if entry.id == "rd.staves.damage_staff" or "RFEE01" not in entry.versions:
                continue
            for site in entry.versions["RFEE01"]:
                length = getattr(site, "length", None) or site.span
                if not in_cave(site.address):
                    continue
                for start, end in mine:
                    self.assertFalse(site.address < end and start < site.address + length,
                                     f"{entry.id} overlaps the damage staff's cave")


class DamageStaffRetailTest(unittest.TestCase):
    def setUp(self):
        path = _retail_us_dol()
        if path is None:
            self.skipTest("set FE10_EXTRACTED_FILES to an extracted RFEE01 files/ directory")
        self.session = Session(Dol.open(path), RADIANT_DAWN_VERSIONS["RFEE01"])

    def test_retail_is_original_then_applies_and_reverts(self):
        patch = CATALOG.entries["rd.staves.damage_staff"]
        self.assertEqual(self.session.status(patch).state, State.ORIGINAL)
        self.session.set_patch(patch, True)
        self.assertEqual(self.session.status(patch).state, State.APPLIED)
        self.session.set_patch(patch, False)
        self.assertEqual(self.session.status(patch).state, State.ORIGINAL)

    def test_poison_tunables_read_retail_and_write(self):
        for tunable_id, retail, new in (("rd.poison.damage_minimum", 1, 4),
                                        ("rd.poison.damage_values", 3, 1),
                                        ("rd.poison.duration", 5, 3)):
            tunable = CATALOG.entries[tunable_id]
            self.assertEqual(self.session.status(tunable).value, retail)
            self.session.set_tunable(tunable, new)
            self.assertEqual(self.session.status(tunable).value, new)


if __name__ == "__main__":
    unittest.main()
