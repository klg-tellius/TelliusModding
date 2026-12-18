"""Game Code ``item.bound`` (fe_modding/game_code/bound.py) on the three retail DOLs.

The retail DOLs are read from ``research/main_dol/dols`` or from the folder named by ``FE9_RETAIL_DOLS``;
the tests skip without them."""

from __future__ import annotations

import os
import unittest
from pathlib import Path

from fe_modding.game_code import bound, entries, ppc, series_weapons, versions  # noqa: F401  (entries fills the catalog)
from fe_modding.game_code.catalog import CATALOG, Session, State
from fe_modding.game_code.dol import Dol

_DIRS = [Path(__file__).resolve().parents[2] / "research" / "main_dol" / "dols"]
if os.environ.get("FE9_RETAIL_DOLS"):
    _DIRS.append(Path(os.environ["FE9_RETAIL_DOLS"]))


def _dols():
    found = []
    for code in bound.ALL:
        for folder in _DIRS:
            if (folder / f"{code}.dol").is_file():
                found.append((code, folder / f"{code}.dol"))
                break
    if not found:
        raise unittest.SkipTest("no retail DOLs")
    return found


def _branch_target(dol: Dol, address: int) -> int:
    word = dol.u32(address)
    assert word >> 26 == 18, f"{address:08X}: {word:08X} is not a branch"
    delta = word & 0x03FFFFFC
    return address + (delta - 0x04000000 if delta & 0x02000000 else delta)


class BoundPatchTests(unittest.TestCase):
    def test_retail_sites(self):
        for code, path in _dols():
            with self.subTest(code):
                dol = Dol.open(path)
                site, bne, next_test, end = bound.PARSE[code]
                self.assertEqual(dol.u32(site), bne)
                self.assertEqual(site + (bne & 0xFFFC), next_test)
                self.assertEqual(dol.u32(site - 4), 0x2C030000)                     # cmpwi r3,0
                self.assertEqual(bound.retail_sha1(dol, code), bound.STUB_SHA1[code])
                for gate in bound.GATES[code]:
                    self.assertEqual(dol.u32(gate), bound.FANG_MASK, f"{gate:08X}")
                    # flags B is the word at +4 of get_equipped_item_flags' result, masked by r3 two words on
                    self.assertEqual(dol.u32(gate - 4) & 0xFC1FFFFF, 0x80030004, f"{gate:08X}")
                    self.assertTrue(any(dol.u32(gate + 4 * n) & 0xFC00FFFF == 0x7C001838 for n in (1, 2, 3)),
                                    f"{gate:08X}")           # and r3,rB,r3

    def test_applies_and_reverts_exactly(self):
        patch = CATALOG.entries["item.bound"]
        for code, path in _dols():
            with self.subTest(code):
                dol = Dol.open(path)
                before = dol.sha1()
                session = Session(dol, versions.VERSIONS[code], Dol.open(path).read)
                self.assertEqual(session.status(patch).state, State.ORIGINAL)
                session.set_patch(patch, True)
                self.assertEqual(session.status(patch).state, State.APPLIED)
                site, _bne, next_test, end = bound.PARSE[code]
                stub = bound.stub_address(code)
                self.assertEqual(_branch_target(dol, site), stub)
                self.assertEqual(dol.read(stub + 0x40, 6), b"bound\0")
                words = [dol.u32(stub + 4 * n) for n in range(14)]
                self.assertIn(ppc.ori(0, 0, bound.BIT), words)
                self.assertEqual(_branch_target(dol, stub + 4), site + 4)
                self.assertEqual(_branch_target(dol, stub + 4 * 12), next_test)
                self.assertEqual(_branch_target(dol, stub + 4 * 11), end)
                for gate in bound.GATES[code]:
                    self.assertEqual(dol.u32(gate), bound.BOUND_MASK)
                session.set_patch(patch, False)
                self.assertEqual(dol.sha1(), before)

    def test_works_with_the_other_token_hooks_and_the_summon(self):
        ids = ("item.bound", "weapon.series", "weapon.nostr", "unit.summon")
        for code, path in _dols():
            with self.subTest(code):
                dol = Dol.open(path)
                before = dol.sha1()
                session = Session(dol, versions.VERSIONS[code], Dol.open(path).read)
                for name in ids:
                    session.set_patch(CATALOG.entries[name], True)
                for name in ids:
                    self.assertEqual(session.status(CATALOG.entries[name]).state, State.APPLIED, name)
                for name in reversed(ids):
                    session.set_patch(CATALOG.entries[name], False)
                self.assertEqual(dol.sha1(), before)


if __name__ == "__main__":
    unittest.main()
