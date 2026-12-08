"""Pack operations that add animation clips and role lines, and turn on a Game Code patch."""

import unittest
from pathlib import Path

from fe_modding.content import ops as O
from fe_modding.content import remove as R
from fe_modding.content.pack import Pack
from fe_modding.formats import anim_registry, lz10, pak, zdbx
from tests.test_content_packs import _Project, vanilla_files

LETO_DBX = ("{\r\n\tclass\tModel\r\n\tname\tleto\r\n\tno_待機\tleto_poi_no\r\n\tno_回避\tleto_dog_no\r\n}\r\n\\\r\n"
            ).encode("shift_jis")
LETO_PAK = pak.pack_pak([("leto.g", b"skeleton"), ("leto_poi_no.ga", b"idle")])
MAP_PACK = lz10.compress(pak.pack_pak([("wait_N.ga", b"wait")]))
US_DOL = Path("G:/ROM/por_work/GFEE01/sys/main.dol")


def anim_pack(clip=b"attack") -> Pack:
    return Pack("laguz", "1", "por", ops=[
        {"kind": "clip.add", "container": "zu/leto/leto_no.pak", "file": "leto_at1_no.ga", "data": "at1.ga"},
        {"kind": "clip.add", "container": "ymu/cat/pack.cmp", "file": "atk1_N.ga", "data": "atk1.ga"},
        {"kind": "battle_role.add", "code": "leto", "roles": {"no_攻撃1": "leto_at1_no", "no_待機": "leto_poi_no"}},
        {"kind": "map_anim.actions", "aid": "AID_CAT_N", "add": ["atk1", "atk2", "crit"]},
        {"kind": "battle_set.copy", "code": "leto", "from": "no", "to": "cr"},
    ], blobs={"assets/at1.ga": clip, "assets/atk1.ga": b"map attack"})


class AnimOpTests(_Project):
    def setUp(self):
        super().setUp()
        files = vanilla_files()
        archive = dict(zdbx.read_zdbx_files(files["files/zdbx.cmp"]))
        archive["zu/leto.dbx"] = LETO_DBX
        self.write("files/zdbx.cmp", zdbx.build_zdbx_archive(list(archive.items())))
        self.write("files/zu/leto/leto_no.pak", LETO_PAK)
        self.write("files/ymu/cat/pack.cmp", MAP_PACK)
        records = anim_registry.read_anim_registry(files["files/FE8Anim.bin"])
        records.append(anim_registry.AnimRecord("AID_CAT_N", "cat/", 0, 20, 0, (1, 2, 3, 4), 0b11))
        self.write("files/FE8Anim.bin", anim_registry.build_anim_registry(records))

    def mask(self):
        records = anim_registry.read_anim_registry(self.project.files.read("files/FE8Anim.bin"))
        return next(r for r in records if r.aid_name == "AID_CAT_N").animation_mask

    def write(self, rel, data):
        path = self.project.extracted_dir / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def roles(self):
        text = dict(zdbx.read_zdbx_files(self.project.files.read("files/zdbx.cmp")))["zu/leto.dbx"].decode("shift_jis")
        return text

    def clips(self, rel):
        data = self.project.files.read(rel)
        raw = data if rel.endswith(".pak") else lz10.decompress(data)
        return {e.name: pak.read_pak_file_content(raw, e) for e in pak.read_pak_entries(raw)}

    def test_install_adds_clips_and_roles(self):
        self.install(anim_pack())
        self.assertEqual(self.clips("files/zu/leto/leto_no.pak"),
                         {"leto.g": b"skeleton", "leto_poi_no.ga": b"idle", "leto_at1_no.ga": b"attack"})
        self.assertEqual(self.clips("files/ymu/cat/pack.cmp")["atk1_N.ga"], b"map attack")
        text = self.roles()
        self.assertIn("\tno_攻撃1\tleto_at1_no\r\n", text)
        self.assertEqual(text.count("no_待機"), 1)
        self.assertEqual(self.mask(), 0b11111)
        self.assertEqual(self.clips("files/zu/leto/leto_cr.pak"), self.clips("files/zu/leto/leto_no.pak"))
        self.assertIn("\tcr_攻撃1\tleto_at1_no\r\n", text)
        self.assertIn("\tcr_回避\tleto_dog_no\r\n", text)
        from fe_modding.content import install as I
        self.assertEqual({i.status for i in I.prepare(self.project, anim_pack()).items}, {O.SKIP})

    def test_role_mapped_elsewhere_is_a_conflict(self):
        from fe_modding.content import install as I
        pack = anim_pack()
        pack.ops[2]["roles"] = {"no_待機": "leto_at1_no"}
        self.assertEqual([c.op.kind for c in I.prepare(self.project, pack).conflicts], ["battle_role.add"])

    def test_clip_name_taken_is_a_conflict(self):
        from fe_modding.content import install as I
        self.install(anim_pack())
        pack = anim_pack(b"another attack")
        pack.id = "other"
        self.assertIn("clip.add", [c.op.kind for c in I.prepare(self.project, pack).conflicts])

    def test_existing_set_is_a_conflict(self):
        from fe_modding.content import install as I
        self.write("files/zu/leto/leto_cr.pak", LETO_PAK + b"x")
        self.assertIn("battle_set.copy", [c.op.kind for c in I.prepare(self.project, anim_pack()).conflicts])

    def test_remove_takes_them_out(self):
        self.install(anim_pack())
        plan = R.prepare_remove(self.project, "laguz")
        self.assertTrue(plan.ok, plan.summary())
        R.remove(self.project, plan)
        self.assertEqual(self.clips("files/zu/leto/leto_no.pak"), {"leto.g": b"skeleton", "leto_poi_no.ga": b"idle"})
        self.assertNotIn("攻撃1", self.roles())
        self.assertNotIn("cr_", self.roles())
        self.assertIsNone(self.project.files.read_or_none("files/zu/leto/leto_cr.pak"))
        self.assertEqual(self.mask(), 0b11)


@unittest.skipUnless(US_DOL.is_file(), "needs the US main.dol")
class GameCodePatchOpTests(_Project):
    def setUp(self):
        super().setUp()
        path = self.project.extracted_dir / "sys/main.dol"
        path.write_bytes(US_DOL.read_bytes())

    def test_turns_the_patch_on_and_off(self):
        from fe_modding.content import install as I
        pack = Pack("laguz", "1", "por", ops=[{"kind": "game_code.patch", "id": "laguz.untransformed_attack"}])
        self.install(pack)
        dol = self.project.files.read("sys/main.dol")
        self.assertNotEqual(dol, US_DOL.read_bytes())
        self.assertEqual({i.status for i in I.prepare(self.project, pack).items}, {O.SKIP})
        plan = R.prepare_remove(self.project, "laguz")
        R.remove(self.project, plan)
        self.assertEqual(self.project.files.read("sys/main.dol"), US_DOL.read_bytes())

    def test_shared_patch_stays_until_its_last_user_goes(self):
        """Two packs list one patch; removing the one that turned it on hands it to the other, which turns it
        off when it goes. ``weapon.series`` reverts a long hashed edit, so this also needs the retail reader."""
        first = Pack("a", "1", "por", ops=[{"kind": "game_code.patch", "id": "weapon.series"},
                                          {"kind": "game_code.patch", "id": "weapon.nostr"}])
        second = Pack("b", "1", "por", ops=[{"kind": "game_code.patch", "id": "weapon.series"}])
        self.install(first)
        self.install(second)
        plan = R.prepare_remove(self.project, "a")
        self.assertIn("kept     game_code.patch weapon.series: b uses it too", [i.line() for i in plan.items])
        R.remove(self.project, plan)
        series = O.build_op({"kind": "game_code.patch", "id": "weapon.series"}, 0, "por")
        nostr = O.build_op({"kind": "game_code.patch", "id": "weapon.nostr"}, 0, "por")
        self.assertEqual(series.check(O.State(self.project)).status, O.SKIP)     # still on
        self.assertEqual(nostr.check(O.State(self.project)).status, O.ADD)       # a's own patch went
        R.remove(self.project, R.prepare_remove(self.project, "b"))
        self.assertEqual(self.project.files.read("sys/main.dol"), US_DOL.read_bytes())

    def test_unknown_patch_is_an_error(self):
        from fe_modding.content import install as I
        pack = Pack("x", "1", "por", ops=[{"kind": "game_code.patch", "id": "no.such.patch"}])
        self.assertFalse(I.prepare(self.project, pack).ok)


if __name__ == "__main__":
    unittest.main()
