"""weapon.series (nocounter / eclipse / sleephit / devil) and the matching simulator rules."""

import os
import unittest
from pathlib import Path

from fe_modding.battle_sim.engine import FixedOutcomes, simulate
from fe_modding.battle_sim.rules_fe9 import Fe9Rules
from fe_modding.battle_sim.units import Combatant, Weapon
from fe_modding.formats import fe8data
from fe_modding.game_code import entries, series_weapons, summon, versions
from fe_modding.game_code.catalog import CATALOG, Session, State
from fe_modding.game_code.dol import Dol

RETAIL_DIR = Path(os.environ.get("FE9_RETAIL_DOLS", Path(__file__).resolve().parents[2] / "research" / "main_dol" / "dols"))
IDS = ("weapon.series", "weapon.nostr", "unit.summon", "laguz.items", "weapon.knife_rank", "weapon.strike_skill")


class PatchTests(unittest.TestCase):
    def test_tokens_are_known_to_the_data_editor(self):
        for token in series_weapons.TOKENS:
            self.assertIn(token, fe8data.ITEM_PROPERTY_TOKENS)

    def test_bits_are_distinct_and_clear_of_retail_flags_a(self):
        bits = list(series_weapons.TOKENS.values())
        self.assertEqual(len(set(bits)), len(bits))
        for bit in bits:
            self.assertEqual(bit & 0x0001FFFF, 0)    # retail A bits are <= 0x2000; nostr is 0x10000

    def test_block_sits_before_the_summon_block_and_holds_the_names(self):
        for v in series_weapons.ALL:
            block = series_weapons.block(v)
            self.assertEqual(len(block), series_weapons.TRK2_SIZE)
            self.assertEqual(series_weapons.TRK2[v] + series_weapons.TRK2_SIZE, summon.TRK[v])
            for name in series_weapons.TOKENS:
                self.assertIn(name.encode() + b"\0", block)
            at = series_weapons.labels(v)
            for label in ("parse", "exchange", "strike"):
                self.assertTrue(series_weapons.TRK2[v] <= at[label] < series_weapons.TRK2[v] + len(block))

    def test_all_versions_registered(self):
        entry = CATALOG.entries["weapon.series"]
        self.assertEqual(set(entry.versions), set(entries.ALL))

    def test_applies_with_the_other_weapon_patches_and_reverts(self):
        found = 0
        for code in entries.ALL:
            path = RETAIL_DIR / f"{code}.dol"
            if not path.is_file():
                continue
            found += 1
            with self.subTest(code):
                dol = Dol.open(path)
                before = dol.sha1()
                session = Session(dol, versions.VERSIONS[code], Dol.open(path).read)
                for patch_id in IDS:
                    self.assertEqual(session.status(CATALOG.entries[patch_id]).state, State.ORIGINAL, patch_id)
                    session.set_patch(CATALOG.entries[patch_id], True)
                for patch_id in IDS:
                    self.assertEqual(session.status(CATALOG.entries[patch_id]).state, State.APPLIED, patch_id)
                for patch_id in IDS:
                    session.set_patch(CATALOG.entries[patch_id], False)
                self.assertEqual(dol.sha1(), before)
        if not found:
            self.skipTest(f"no retail DOLs in {RETAIL_DIR}")


SWORD = Weapon("IID_IRONSWORD", "sword", "sword", might=5, hit=90, weight=5)
LANCE = Weapon("IID_IRONLANCE", "lance", "lance", might=7, hit=80, weight=9)


def unit(name="U", weapon=SWORD, stats=(30, 10, 5, 10, 10, 5, 5, 3), **kw):
    return Combatant(name, level=10, stats=list(stats), weapon=weapon, **kw)


def with_props(weapon, *props):
    return Weapon(**{**weapon.__dict__, "properties": frozenset(props)})


class SimulatorTests(unittest.TestCase):
    def setUp(self):
        self.rules = Fe9Rules()

    def test_reaver_reverses_the_triangle_and_two_reavers_cancel(self):
        reaver = with_props(SWORD, "revatr")            # a Lancereaver
        self.assertEqual(self.rules.side(unit(), unit(weapon=LANCE)).triangle, -1)
        self.assertEqual(self.rules.side(unit(weapon=reaver), unit(weapon=LANCE)).triangle, 1)
        self.assertEqual(self.rules.side(unit(weapon=LANCE), unit(weapon=reaver)).triangle, -1)
        both = with_props(LANCE, "revatr")
        self.assertEqual(self.rules.side(unit(weapon=reaver), unit(weapon=both)).triangle, -1)

    def test_nocounter_stops_the_counter_and_the_double(self):
        a = unit("A", weapon=with_props(SWORD, "nocounter"))
        d = unit("D", stats=(30, 10, 5, 10, 30, 5, 5, 3))   # fast enough to double
        f = self.rules.forecast(a, d)
        self.assertFalse(f.defender.can_attack)
        log = simulate(a, d)
        self.assertTrue(all(s.side == 0 for s in log.strikes))
        # not when the wielder is attacked
        log = simulate(d, a)
        self.assertTrue(any(s.side == 1 for s in log.strikes))

    def test_eclipse_halves_the_target_hp(self):
        a = unit("A", weapon=with_props(SWORD, "eclipse"))
        d = unit("D", weapon=None, stats=(41, 0, 0, 0, 0, 0, 0, 0))
        log = simulate(a, d)
        self.assertEqual(log.strikes[0].damage, 20)

    def test_devil_backfire(self):
        axe = with_props(Weapon("IID_DEVILAXE", "axe", "axe", might=18, hit=55, weight=18), "devil")
        a = unit("A", weapon=axe, stats=(30, 10, 5, 10, 10, 6, 5, 3))
        d = unit("D", weapon=None)
        self.assertIn("25 % chance", " ".join(self.rules.side(a, d).notes))
        log = simulate(a, d, outcomes=FixedOutcomes({(1, "devil"): True}))
        self.assertEqual(log.strikes[0].damage, 0)
        self.assertLess(log.hp_end[0], 30)
        self.assertEqual(log.hp_end[1], 30)


if __name__ == "__main__":
    unittest.main()
