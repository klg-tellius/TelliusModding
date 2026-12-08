"""Game Code ``unit.summon`` (fe_modding/game_code/summon.py) on the three retail DOLs.

The retail DOLs are read from ``research/main_dol/dols`` or from the folder named by ``FE9_RETAIL_DOLS``;
the tests skip without them."""

from __future__ import annotations

import os
import struct
import unittest
from pathlib import Path

from fe_modding.game_code import entries, ppc, summon, versions  # noqa: F401  (entries fills the catalog)
from fe_modding.game_code.catalog import CATALOG, Edit, Session, State
from fe_modding.game_code.dol import Dol

_DIRS = [Path(__file__).resolve().parents[2] / "research" / "main_dol" / "dols"]
if os.environ.get("FE9_RETAIL_DOLS"):
    _DIRS.append(Path(os.environ["FE9_RETAIL_DOLS"]))


def _retail(code: str) -> Path | None:
    for folder in _DIRS:
        if (folder / f"{code}.dol").is_file():
            return folder / f"{code}.dol"
    return None


def _dols():
    found = [(code, _retail(code)) for code in summon.ALL]
    found = [(code, path) for code, path in found if path]
    if not found:
        raise unittest.SkipTest("no retail DOLs")
    return found


def _branch_target(dol: Dol, address: int) -> int:
    word = dol.u32(address)
    assert word >> 26 == 18, f"{address:08X}: {word:08X} is not a branch"
    delta = word & 0x03FFFFFC
    return address + (delta - 0x04000000 if delta & 0x02000000 else delta)


class SummonPatchTests(unittest.TestCase):
    def test_applies_and_reverts_exactly(self):
        patch = CATALOG.entries["unit.summon"]
        for code, path in _dols():
            with self.subTest(code):
                dol = Dol.open(path)
                before = dol.sha1()
                session = Session(dol, versions.VERSIONS[code], Dol.open(path).read)
                self.assertEqual(session.status(patch).state, State.ORIGINAL)
                session.set_patch(patch, True)
                self.assertEqual(session.status(patch).state, State.APPLIED)
                self.assertEqual(dol.read(summon.TRK[code], len(summon.block(code))), summon.block(code))
                session.set_patch(patch, False)
                self.assertEqual(dol.sha1(), before)

    def test_works_next_to_the_laguz_items_registration(self):
        ids = ("unit.summon", "laguz.items")
        for code, path in _dols():
            with self.subTest(code):
                dol = Dol.open(path)
                before = dol.sha1()
                session = Session(dol, versions.VERSIONS[code], Dol.open(path).read)
                for patch_id in ids:
                    session.set_patch(CATALOG.entries[patch_id], True)
                for patch_id in ids:
                    self.assertEqual(session.status(CATALOG.entries[patch_id]).state, State.APPLIED, patch_id)
                site, _ = summon.USE_REG_SITE[code]
                self.assertEqual(_branch_target(dol, site), summon.labels(code)["register"])
                self.assertNotEqual(_branch_target(dol, site + 4), summon.labels(code)["register"])
                for patch_id in ids:
                    session.set_patch(CATALOG.entries[patch_id], False)
                self.assertEqual(dol.sha1(), before)

    def test_no_other_game_code_edit_touches_the_same_bytes(self):
        patch = CATALOG.entries["unit.summon"]
        for code in summon.ALL:
            mine = [(e.address, e.address + e.length) for e in patch.versions[code]]
            for entry in CATALOG.entries.values():
                if entry is patch:
                    continue
                for edit in getattr(entry, "versions", {}).get(code, ()):
                    if not isinstance(edit, Edit):
                        continue
                    for start, end in mine:
                        if start < edit.address + edit.length and edit.address < end:
                            self.fail(f"{code}: unit.summon {start:08X}-{end:08X} overlaps {entry.id}")

    def test_retail_sites_are_what_the_hooks_expect(self):
        for code, path in _dols():
            with self.subTest(code):
                dol = Dol.open(path)
                site = summon.DEATH_SITE[code]
                self.assertEqual(dol.u32(site), summon.CMPLWI_R0_0)
                self.assertEqual(dol.u32(site - 4) >> 16, 0x8803)               # lbz r0,8(r3): the list id
                self.assertEqual(dol.u32(site + 4) >> 16, 0x4082)               # bne <not a player unit>
                free = summon.DEATH_FREE[code]
                self.assertEqual(dol.u32(free), 0x807F0190)                     # lwz r3,0x190(r31)
                self.assertEqual(_branch_target(dol, free + 8), summon.UNLINK[code])
                self.assertEqual(_branch_target(dol, free + 0x14), summon.INIT_UNIT[code])
                self.assertEqual(_branch_target(dol, free + 0x28), summon.APPEND[code])
                hi, lo, add = dol.u32(free + 0x18), dol.u32(free + 0x20), dol.u32(free + 0x24)
                base = ((hi & 0xFFFF) << 16) + ppc.sext16(lo & 0xFFFF)
                self.assertEqual((base + ppc.sext16(add & 0xFFFF)) & 0xFFFFFFFF, summon.LISTS[code] + 0x30)
                for call in summon.CLEAR_SITES[code]:
                    self.assertEqual(_branch_target(dol, call), summon.CLEAR[code])
                reg, theft = summon.USE_REG_SITE[code]
                self.assertEqual(_branch_target(dol, reg), theft)
                self.assertEqual(_branch_target(dol, reg - 4), summon.REGISTER[code])

    def test_nothing_calls_or_points_at_the_trk_space_but_trk(self):
        """Only the TRK packet dispatcher (in the TRK span) branches into the block, and no word points at it."""
        for code, path in _dols():
            with self.subTest(code):
                dol = Dol.open(path)
                start, end = summon.TRK[code], summon.TRK[code] + summon.TRK_SIZE
                for section in dol.text_sections:
                    data = dol.read(section.address, section.size)
                    for k in range(0, section.size - 3, 4):
                        word = struct.unpack_from(">I", data, k)[0]
                        here = section.address + k
                        if start <= here < end:
                            continue
                        if word >> 26 == 18:
                            target = _branch_target(dol, here)
                            if start <= target < end:
                                self.assertTrue(start - 0x1000 <= here < start, f"{here:08X} -> {target:08X}")
                        self.assertFalse(start <= word < end, f"{here:08X} holds {word:08X}")


class SummonDataTests(unittest.TestCase):
    def test_records_and_table(self):
        for code in summon.ALL:
            with self.subTest(code):
                block = summon.block(code)
                base = summon.TRK[code]
                data = summon.CODE_ROOM

                def string(address: int) -> str:
                    offset = address - base
                    return block[offset:block.index(b"\0", offset)].decode()

                def word(offset: int) -> int:
                    return struct.unpack_from(">I", block, data + offset)[0]

                at = summon.labels(code)
                for n, kind in enumerate(summon.KINDS):
                    self.assertEqual([word(summon.UFX_RECORD + 0x10 * n + 4 * i) for i in range(4)],
                                     [at["can_use"], 0x01000000, 0, at[f"apply_{n}"]])
                    row = [word(summon.TABLE + summon.TABLE_STRIDE * n + 4 * i) for i in range(5)]
                    self.assertEqual([string(w) if w else None for w in row],
                                     [kind.person, kind.job, kind.promoted_job, kind.weapon, kind.promoted_extra])
                    self.assertEqual(string(base + data + summon.STRING_AT[kind.item + "_UFX"]), kind.item + "_UFX")
                self.assertEqual(summon.KINDS[0].promoted_extra, "IID_PHANTOM_B")   # the Phantom Lord's bow
                laguz = [k for k in summon.KINDS if k.item in ("IID_SUMMON_T", "IID_SUMMON_H")]
                self.assertEqual([k.weapon for k in laguz], [None, None])           # innate claws / beak
                self.assertEqual(block[data + summon.SECTION:data + summon.SECTION + 4], bytes((1, 4, 1, 0)))
                record = summon.RECORD
                self.assertEqual(string(word(record + summon.R_PID)), "PID_PHANTOM")
                self.assertEqual(string(word(record + summon.R_SEQ_ATTACK)), "SEQ_NOATTACK")
                self.assertEqual(string(word(record + summon.R_MTYPE)), "MTYPE_NORMAL")
                self.assertEqual(block[data + record + summon.R_FACTION], 0)
                self.assertEqual(block[data + record + summon.R_FLAGS], summon.FLAG_AUTOLEVEL)
                self.assertEqual(string(base + data + summon.STRING_AT[summon.GROUP_NAME]), "SUMMON_PHANTOM")
                self.assertEqual(len(block), summon.CODE_ROOM + summon.DATA_SIZE)
                self.assertLessEqual(len(block), summon.TRK_SIZE)
                for offset in (summon.UFX_RECORD, summon.TABLE, summon.SECTION):
                    self.assertEqual((base + data + offset) % 4, 0)


if __name__ == "__main__":
    unittest.main()
