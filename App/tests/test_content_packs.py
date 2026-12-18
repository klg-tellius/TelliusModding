"""Content packs, Phase 1: the pack file, the core operations and the installer, on synthetic projects."""

import io
import json
import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image

from fe_modding import config, tools, vanilla_store
from fe_modding.content import install as I
from fe_modding.content import ops as O
from fe_modding.content import remove as R
from fe_modding.content.pack import Pack, PackError, PackFile, manifest_text, parse_manifest, read_pack, sha1, write_pack
from fe_modding.content import allocations as A
from fe_modding.formats import (anim_registry, battle_camera, battle_weapons, effect_registry, fe8data,
                                fe9_portraits, gcdisc, icons, lz10, message, pak, tpl, zdbx)
from fe_modding.games import Game
from fe_modding.project import LAYOUT_OVERLAY, ModProject
from tests.test_fe8data_tables import build as build_fe8data

FIRE_FLAGS = 0x00050500
PACK_BYTES = b"effect pack bytes"


def vanilla_files() -> dict[str, bytes]:
    registry = effect_registry.build_effect_registry([effect_registry.make_record("EID_FIRE", FIRE_FLAGS),
                                                      effect_registry.make_record("EID_THUNDER", 0x02070500)])
    common = message.write_messages([message.Message("MIID_IRONSWORD", "Iron Sword"),
                                     message.Message("MPID_IKE", "Ike")])
    thunder = battle_weapons.new_weapon_dbx("THUNDER", kind=4, missile=1, effect_id="EID_K_THUNDER")
    cameras = pak.pack_pak([("THUNDER_at0.dbx", camera_script("THUNDER_at0").encode()),
                            ("THUNDER_at1.dbx", camera_script("THUNDER_at1").encode())])
    job_list = "{\r\n\t\tJID_RANGER\t\tfig1\r\n}\r\n"
    faces = fe9_portraits.build_face_table([
        fe9_portraits.FaceRecord("FID_IKE", "MPID_IKE", "IKE", (1, 2), (3, 4), (5, 6), 0, 0, 0, 0, 0),
        fe9_portraits.FaceRecord("FID_L_IKE", "MPID_IKE", "IKE", (1, 2), (3, 4), (5, 6), 0, 0xFFFF, 0, 0, 0)])
    anims = anim_registry.build_anim_registry([
        anim_registry.AnimRecord("AID_RANGER_SW", "ranger/", 1, 20, 0, (1, 2, 3, 4), 3)])
    from fe_modding.formats import supports
    game = build_fe8data()
    lists = supports.read_support_lists(game)
    supports.set_pair(lists, "PID_IKE", "PID_MIST", 3, 7, 11)  # the shared fixture lists Ike -> Mist only
    game = supports.write_support_lists(game, lists)
    return {"files/FE8Data.bin": game, "files/FE8Effect.bin": registry,
            "files/Face/facedata.bin": faces, "files/Face/IKE.cms": b"ike textures",
            "files/FE8Anim.bin": anims, "files/ymu/ranger/tex_1.tpl": b"ranger texture",
            "files/zdbx.cmp": zdbx.build_zdbx_archive([("xwp/THUNDER.dbx", thunder.encode("shift_jis")),
                                                       ("zdbx/jobList.dbx", job_list.encode()),
                                                       ("zu/fig1.dbx", b"fig1 model"),
                                                       ("zu/fig1_prm.dbx", b"fig1 params")]),
            "files/xcam/magic/cam.cmp": lz10.compress(cameras),
            "files/window/icon.tpl": icon_sheet(),
            "files/Mess/common.m": common, "sys/main.dol": b"\0" * 64,
            "sys/boot.bin": b"GFEE01\x00\x00" + bytes(0x438)}


def camera_script(name: str, dist: float = 40.0) -> str:
    return battle_camera.new_script(name, "camCharaL0", "", [battle_camera.Keyframe((0.0, 5.0, 0.0), (0.0, 90.0, 0.0),
                                                                                  dist, 0)])


def picture(colour, size=24) -> Image.Image:
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    image.paste(Image.new("RGBA", (size - 8, size - 8), colour), (4, 4))
    return image


def png(image: Image.Image) -> bytes:
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def icon_sheet(item_rows: int = 9) -> bytes:
    """A small icon.tpl: the Iron Sword's icon 0 drawn (cell 96), the rest blank; 2 skill icons."""
    items = Image.new("RGBA", (768, 24 * item_rows), (0, 0, 0, 0))
    items.paste(picture((200, 200, 200, 255)), (0, 24 * 3))
    skills = Image.new("RGBA", (1024, 96), (0, 0, 0, 0))
    skills.paste(picture((40, 160, 40, 255), 32), (0, 0))
    skills.paste(picture((160, 40, 40, 255), 32), (32, 0))
    return tpl.build_c8_tpl([([items], [0]), ([skills], [0])])


def item_icon(project, number) -> Image.Image:
    return icons.item_icon(icons.read_icon_images(project.files.read("files/window/icon.tpl")), number)


def flux_pack(**changes) -> Pack:
    pack = Pack("dark-tomes", "1.0", "por", "Dark tomes", ops=[
        {"kind": "text.add", "key": "MIID_FLUX", "text": "Flux"},
        {"kind": "effect.register", "name": "EID_FLUX", "flags_like": "EID_FIRE"},
        {"kind": "item.add", "id": "IID_FLUX", "copy_of": "IID_IRONSWORD",
         "fields": {"miid": "MIID_FLUX", "might": 3, "hit": 80, "effect": "EID_FLUX", "weapon_type": "flame"}},
        {"kind": "effect.register", "name": "EID_K_FLUX", "flags_like": "EID_THUNDER"},
        {"kind": "battle_weapon.add", "item": "IID_FLUX", "weapon_kind": 4, "missile": 1, "effectId": "EID_K_FLUX"},
        {"kind": "camera.add", "item": "IID_FLUX", "stage": "at0", "text": camera_script("X", 55.0)},
        {"kind": "camera.add", "item": "IID_FLUX", "stage": "at1", "text": camera_script("X", 66.0)},
    ], files=[PackFile("yme/EID_K_FLUX.cmp", "add", sha1(PACK_BYTES))],
        blobs={"files/yme/EID_K_FLUX.cmp": PACK_BYTES})
    for key, value in changes.items():
        setattr(pack, key, value)
    return pack


def item(project, iid):
    data = project.files.read(O.logical_rel_of(project, "game_data"))
    return next((i for i in fe8data.read_fe8data(data).items if i.iid == iid), None)


def texts(project) -> dict[str, str]:
    import io
    return {m.speaker: m.text for m in message.read_messages(io.BytesIO(project.files.read("files/Mess/common.m")))}


class _Project(unittest.TestCase):
    layout = None

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._cleanup)
        self.tmp = Path(self._tmp.name)
        if self.layout == LAYOUT_OVERLAY:
            from tests.test_overlay_project import TREE
            tree = {**TREE, **vanilla_files()}
            sizes = {rel[len("files/"):]: len(data) for rel, data in tree.items() if rel.startswith("files/")}

            def extract(_source, dest, **_):
                for rel, data in tree.items():
                    (Path(dest) / rel).parent.mkdir(parents=True, exist_ok=True)
                    (Path(dest) / rel).write_bytes(data)
            for patcher in (
                    mock.patch.object(config, "load_setting", lambda key, default=None: str(self.tmp / "stores")
                                      if key == vanilla_store.SETTING_KEY else default),
                    mock.patch.object(gcdisc, "read_fst_sizes", lambda _data: sizes),
                    mock.patch.object(tools, "extract_disc", extract)):
                patcher.start()
                self.addCleanup(patcher.stop)
            self.disc = self.tmp / "por.iso"
            self.disc.write_bytes(b"GFEE01" + bytes(64))
            self.project = ModProject.create(self.tmp, "Mod", Game.PATH_OF_RADIANCE, layout=LAYOUT_OVERLAY)
            self.project.set_source(self.disc)
            self.project.extract()
        else:
            self.project = ModProject.create(self.tmp, "Mod", Game.PATH_OF_RADIANCE)
            for rel, data in vanilla_files().items():
                path = self.project.extracted_dir / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)

    def _cleanup(self):
        for path in self.tmp.rglob("*"):
            if path.is_file():
                os.chmod(path, stat.S_IREAD | stat.S_IWRITE)
        self._tmp.cleanup()

    def install(self, pack, resolutions=None):
        plan = I.prepare(self.project, pack, resolutions)
        self.assertTrue(plan.ok, plan.summary())
        return I.install(self.project, plan)


class InstallTests(_Project):
    def test_install_adds_everything(self):
        written = self.install(flux_pack())
        flux = item(self.project, "IID_FLUX")
        self.assertEqual((flux.miid, flux.might, flux.hit, flux.effect, flux.weapon_type),
                         ("MIID_FLUX", 3, 80, "EID_FLUX", "flame"))
        self.assertEqual(texts(self.project)["MIID_FLUX"], "Flux")
        effects = {r.eid_name: r for r in effect_registry.read_effect_registry(
            self.project.files.read("files/FE8Effect.bin"))}
        self.assertEqual(effects["EID_FLUX"].flags, FIRE_FLAGS)
        self.assertEqual(self.project.files.read("files/yme/EID_K_FLUX.cmp"), PACK_BYTES)
        self.assertEqual(len(written), 6)
        weapon = battle_weapons.read_weapon(zdbx.read_zdbx_archive(self.project.files.read("files/zdbx.cmp"))[-1].text)
        self.assertEqual((weapon.name, weapon.kind, weapon.effect_id), ("FLUX", 4, "EID_K_FLUX"))
        scripts = battle_camera.read_script_pack(self.project.files.read("files/xcam/magic/cam.cmp"))
        self.assertEqual([c.name for c in scripts], ["THUNDER_at0", "THUNDER_at1", "FLUX_at0", "FLUX_at1"])
        record = I.installed_packs(self.project)["dark-tomes"]
        self.assertEqual(record["version"], "1.0")
        self.assertEqual({op["target"] for op in record["ops"]},
                         {"MIID_FLUX", "EID_FLUX", "EID_K_FLUX", "IID_FLUX", "yme/EID_K_FLUX.cmp", "xwp/FLUX.dbx",
                          "FLUX_at0", "FLUX_at1"})
        self.assertIsNone(record["files"]["files/yme/EID_K_FLUX.cmp"]["before_sha1"])

    def test_installing_twice_changes_nothing(self):
        self.install(flux_pack())
        before = self.project.files.read("files/FE8Data.bin")
        plan = I.prepare(self.project, flux_pack())
        self.assertEqual({i.status for i in plan.items}, {O.SKIP}, plan.summary())
        self.assertEqual(plan.changes, {})
        I.install(self.project, plan)
        self.assertEqual(self.project.files.read("files/FE8Data.bin"), before)

    def test_conflict_needs_a_resolution(self):
        self.install(Pack("other", "1", "por", ops=[
            {"kind": "item.add", "id": "IID_FLUX", "copy_of": "IID_IRONSWORD", "fields": {"might": 9}}]))
        plan = I.prepare(self.project, flux_pack())
        self.assertFalse(plan.ok)
        self.assertEqual([c.op.target for c in plan.conflicts], ["IID_FLUX"])
        with self.assertRaises(PackError):
            I.install(self.project, plan)

    def test_skip_keeps_the_project_record(self):
        self.install(Pack("other", "1", "por", ops=[
            {"kind": "item.add", "id": "IID_FLUX", "copy_of": "IID_IRONSWORD", "fields": {"might": 9}}]))
        self.install(flux_pack(), {"IID_FLUX": "skip"})
        self.assertEqual(item(self.project, "IID_FLUX").might, 9)
        self.assertIn("MIID_FLUX", texts(self.project))

    def test_overwrite_replaces_in_place(self):
        self.install(Pack("other", "1", "por", ops=[
            {"kind": "item.add", "id": "IID_FLUX", "copy_of": "IID_IRONSWORD", "fields": {"might": 9}}]))
        index = item(self.project, "IID_FLUX").index
        self.install(flux_pack(), {"IID_FLUX": "overwrite"})
        flux = item(self.project, "IID_FLUX")
        self.assertEqual((flux.index, flux.might, flux.miid), (index, 3, "MIID_FLUX"))
        items = fe8data.read_fe8data(self.project.files.read("files/FE8Data.bin")).items
        self.assertEqual(len(items), 2)

    def test_rename_renames_the_packs_references(self):
        self.install(Pack("other", "1", "por", ops=[{"kind": "effect.register", "name": "EID_FLUX", "flags": 7}]))
        self.install(flux_pack(), {"EID_FLUX": "rename:EID_FLUX_2"})
        self.assertEqual(item(self.project, "IID_FLUX").effect, "EID_FLUX_2")
        record = I.installed_packs(self.project)["dark-tomes"]
        self.assertEqual(record["renames"], {"EID_FLUX": "EID_FLUX_2"})

    def test_missing_reference_blocks(self):
        pack = flux_pack()
        pack.ops = [op for op in pack.ops if op.get("name") != "EID_FLUX"]  # EID_FLUX is nowhere
        plan = I.prepare(self.project, pack)
        self.assertFalse(plan.ok)
        self.assertTrue(any("EID_FLUX" in p for p in plan.problems), plan.problems)

    def test_patch_checks_expected_values(self):
        patch = Pack("rebalance", "1", "por", ops=[
            {"kind": "item.patch", "id": "IID_IRONSWORD", "fields": {"might": 7}, "expect": {"might": 5}}])
        self.install(patch)
        self.assertEqual(item(self.project, "IID_IRONSWORD").might, 7)
        stale = Pack("rebalance2", "1", "por", ops=[
            {"kind": "item.patch", "id": "IID_IRONSWORD", "fields": {"might": 8}, "expect": {"might": 5}}])
        self.assertEqual([c.op.target for c in I.prepare(self.project, stale).conflicts], ["IID_IRONSWORD"])

    def test_text_patch_and_requires(self):
        pack = Pack("rename-ike", "1", "por", requires=["dark-tomes"],
                    ops=[{"kind": "text.patch", "key": "MPID_IKE", "text": "Ike!", "expect": "Ike"}])
        self.assertIn("Install dark-tomes first.", I.prepare(self.project, pack).problems)
        self.install(flux_pack())
        self.install(pack)
        self.assertEqual(texts(self.project)["MPID_IKE"], "Ike!")

    def test_file_replace_needs_the_base(self):
        pack = Pack("swap", "1", "por", files=[PackFile("FE8Effect.bin", "replace", sha1(b"x"), sha1(b"not it"))],
                    blobs={"files/FE8Effect.bin": b"x"})
        self.assertEqual([c.op.target for c in I.prepare(self.project, pack).conflicts], ["FE8Effect.bin"])

    def test_wrong_game_is_refused(self):
        self.assertFalse(I.prepare(self.project, flux_pack(game="rd")).ok)

    def icon_pack(self, pack_id="dark-tomes", colour=(120, 40, 200, 255), key="flux", iid="IID_FLUX"):
        return Pack(pack_id, "1", "por", ops=[
            {"kind": "item.add", "id": iid, "copy_of": "IID_IRONSWORD", "fields": {"icon": f"@icon:{key}"}},
            {"kind": "icon.add", "key": key, "image": f"icons/{key}.png"},  # after its user: run first anyway
        ], blobs={f"assets/icons/{key}.png": png(picture(colour))})

    def test_icon_is_allocated_and_drawn(self):
        self.install(self.icon_pack())
        flux = item(self.project, "IID_FLUX")
        self.assertEqual(flux.icon, 1)  # 0 is the Iron Sword's
        self.assertTrue(A.same_picture(item_icon(self.project, 1), picture((120, 40, 200, 255))))
        self.assertEqual(I.installed_packs(self.project)["dark-tomes"]["allocations"],
                         {"icon:flux": {"kind": "item_icon", "number": 1}})

    def test_icon_reinstall_keeps_its_number(self):
        self.install(self.icon_pack())
        plan = I.prepare(self.project, self.icon_pack())
        self.assertEqual({i.status for i in plan.items}, {O.SKIP}, plan.summary())
        self.assertEqual(plan.allocations["icon:flux"]["number"], 1)

    def test_two_packs_get_two_numbers_and_share_a_picture(self):
        self.install(self.icon_pack())
        self.install(self.icon_pack("ruin", (200, 40, 40, 255), "ruin", "IID_RUIN"))
        self.assertEqual(item(self.project, "IID_RUIN").icon, 2)
        self.install(self.icon_pack("same", (120, 40, 200, 255), "violet", "IID_VIOLET"))
        self.assertEqual(item(self.project, "IID_VIOLET").icon, 1)

    def test_numbers_other_packs_hold_are_skipped(self):
        record = Path(self.project.directory) / I.RECORD_FILE
        record.write_text(json.dumps({"other": {"allocations": {"icon:x": {"kind": "item_icon", "number": 1}}}}))
        self.install(self.icon_pack())
        self.assertEqual(item(self.project, "IID_FLUX").icon, 2)

    def test_unallocated_reference_is_an_error(self):
        pack = Pack("p", "1", "por", ops=[
            {"kind": "item.add", "id": "IID_X", "copy_of": "IID_IRONSWORD", "fields": {"icon": "@icon:nope"}}])
        plan = I.prepare(self.project, pack)
        self.assertEqual(plan.items[0].status, O.ERROR, plan.summary())

    def test_icon_must_be_the_cell_size(self):
        pack = self.icon_pack()
        pack.blobs["assets/icons/flux.png"] = png(picture((1, 2, 3, 255), 32))
        self.assertFalse(I.prepare(self.project, pack).ok)

    def test_skill_sheet(self):
        pack = Pack("p", "1", "por", ops=[{"kind": "icon.add", "key": "s", "sheet": "skill", "image": "s.png"}],
                    blobs={"assets/s.png": png(picture((10, 20, 200, 255), 32))})
        plan = I.prepare(self.project, pack)
        self.assertTrue(plan.ok, plan.summary())
        self.assertEqual(plan.allocations["icon:s"], {"kind": "skill_icon", "number": 3})


class OverlayInstallTests(InstallTests):
    layout = LAYOUT_OVERLAY

    def test_vanilla_store_is_untouched(self):
        self.install(flux_pack())
        root = self.project.input_root
        self.assertEqual((root / "files/FE8Data.bin").read_bytes(), vanilla_files()["files/FE8Data.bin"])
        self.assertTrue((self.project.output_dir / "files/FE8Data.bin").is_file())


class RemoveTests(_Project):
    icon_pack = InstallTests.icon_pack

    def touched(self):
        return ["files/FE8Data.bin", "files/FE8Effect.bin", "files/Mess/common.m", "files/zdbx.cmp",
                "files/xcam/magic/cam.cmp"]

    def remove(self, pack_id):
        plan = R.prepare_remove(self.project, pack_id)
        self.assertTrue(plan.ok, plan.summary())
        R.remove(self.project, plan)
        return plan

    def test_remove_puts_every_file_back(self):
        self.install(flux_pack())
        plan = self.remove("dark-tomes")
        self.assertEqual({i.status for i in plan.items}, {R.RESTORED}, plan.summary())
        vanilla = vanilla_files()
        for rel in self.touched():
            self.assertEqual(self.project.files.read(rel), vanilla[rel], rel)
        self.assertIsNone(self.project.files.read_or_none("files/yme/EID_K_FLUX.cmp"))
        self.assertEqual(I.installed_packs(self.project), {})
        self.assertFalse((Path(self.project.directory) / I.BACKUP_DIR).exists())

    def test_edits_made_since_are_kept(self):
        self.install(flux_pack())
        data = self.project.files.read("files/FE8Data.bin")
        sword = item(self.project, "IID_IRONSWORD").index
        self.project.files.write("files/FE8Data.bin", fe8data.patch_item_field(data, sword, "might", 17))
        plan = self.remove("dark-tomes")
        statuses = {i.target: i.status for i in plan.items}
        self.assertEqual(statuses["IID_FLUX"], R.REVERTED, plan.summary())
        self.assertEqual(statuses["MIID_FLUX"], R.RESTORED)
        self.assertIsNone(item(self.project, "IID_FLUX"))
        self.assertEqual(item(self.project, "IID_IRONSWORD").might, 17)
        self.assertNotIn("MIID_FLUX", texts(self.project))

    def test_an_edited_record_stays_and_is_reported(self):
        self.install(flux_pack())
        data = self.project.files.read("files/FE8Data.bin")
        self.project.files.write("files/FE8Data.bin",
                                 fe8data.patch_item_field(data, item(self.project, "IID_FLUX").index, "might", 9))
        plan = self.remove("dark-tomes")
        self.assertEqual([i.target for i in plan.kept], ["IID_FLUX"], plan.summary())
        self.assertEqual(item(self.project, "IID_FLUX").might, 9)

    def test_records_added_after_it_keep_their_numbers(self):
        self.install(flux_pack())
        self.install(Pack("more", "1", "por", ops=[
            {"kind": "item.add", "id": "IID_MORE", "copy_of": "IID_IRONSWORD", "fields": {"might": 2}}]))
        plan = self.remove("dark-tomes")
        kept = {i.target: i.message for i in plan.kept}
        self.assertIn("renumber", kept["IID_FLUX"])
        self.assertIsNotNone(item(self.project, "IID_MORE"))
        self.assertNotIn("MIID_FLUX", texts(self.project))  # common.m was not edited since: restored

    def test_a_pack_others_need_stays(self):
        self.install(flux_pack())
        self.install(Pack("addon", "1", "por", requires=["dark-tomes"],
                          ops=[{"kind": "text.add", "key": "MIID_ADDON", "text": "Addon"}]))
        self.assertFalse(R.prepare_remove(self.project, "dark-tomes").ok)
        self.remove("addon")
        self.remove("dark-tomes")

    def test_removing_the_icon_frees_its_number(self):
        self.install(self.icon_pack())
        self.remove("dark-tomes")
        self.assertFalse(A.visible(A.cell_picture(self.project.files.read("files/window/icon.tpl"),
                                                  A.sheet_of("item"), 1)).any())
        self.install(self.icon_pack("ruin", (200, 40, 40, 255), "ruin", "IID_RUIN"))
        self.assertEqual(item(self.project, "IID_RUIN").icon, 1)

    def test_update_keeps_the_icon_number_and_drops_old_files(self):
        self.install(self.icon_pack("ruin", (200, 40, 40, 255), "ruin", "IID_RUIN"))
        v1 = flux_pack(blobs={**flux_pack().blobs, **self.icon_pack().blobs})
        v1.ops = [dict(op, fields={**op["fields"], "icon": "@icon:flux"}) if op.get("id") == "IID_FLUX" else op
                  for op in v1.ops] + [self.icon_pack().ops[1]]
        self.install(v1)
        number = item(self.project, "IID_FLUX").icon
        self.assertEqual(number, 2)
        new = flux_pack(version="2.0", files=[], blobs=dict(self.icon_pack().blobs))
        new.ops = [dict(op, fields={**op["fields"], "might": 5}) if op.get("id") == "IID_FLUX" else op
                   for op in v1.ops]
        plan = R.prepare_update(self.project, new)
        self.assertTrue(plan.ok, plan.summary())
        I.install(self.project, plan)
        flux = item(self.project, "IID_FLUX")
        self.assertEqual((flux.might, flux.icon), (5, number))
        self.assertIsNone(self.project.files.read_or_none("files/yme/EID_K_FLUX.cmp"))
        self.assertEqual(I.installed_packs(self.project)["dark-tomes"]["version"], "2.0")
        # removing v2 now gives the project as it was before v1
        self.remove("dark-tomes")
        self.assertIsNone(item(self.project, "IID_FLUX"))
        self.assertIsNotNone(item(self.project, "IID_RUIN"))
        self.assertEqual(self.project.files.read("files/Mess/common.m"), vanilla_files()["files/Mess/common.m"])

    def test_update_keeps_owning_files_it_writes_unchanged(self):
        # v2 carries the same file and texts as v1: the update writes them back byte for byte, so they are not
        # changes on disk, but they are still the pack's (a later update or removal must take them away)
        self.install(flux_pack())
        new = flux_pack(version="2.0")
        new.ops = [dict(op, fields={**op["fields"], "might": 5}) if op.get("id") == "IID_FLUX" else op
                   for op in new.ops]
        plan = R.prepare_update(self.project, new)
        self.assertTrue(plan.ok, plan.summary())
        I.install(self.project, plan)
        owned = I.installed_packs(self.project)["dark-tomes"]["files"]
        self.assertIn("files/yme/EID_K_FLUX.cmp", owned)
        self.assertIn("files/Mess/common.m", owned)
        again = R.prepare_update(self.project, flux_pack(version="3.0"))
        self.assertTrue(again.ok, again.summary())
        I.install(self.project, again)
        self.remove("dark-tomes")
        self.assertIsNone(self.project.files.read_or_none("files/yme/EID_K_FLUX.cmp"))
        self.assertIsNone(item(self.project, "IID_FLUX"))
        self.assertEqual(self.project.files.read("files/Mess/common.m"), vanilla_files()["files/Mess/common.m"])


class OverlayRemoveTests(RemoveTests):
    layout = LAYOUT_OVERLAY

    def test_restored_files_go_back_to_the_disc(self):
        self.install(flux_pack())
        self.remove("dark-tomes")
        for rel in self.touched():
            self.assertFalse(self.project.files.is_modified(rel), rel)


class RecipeTests(_Project):
    """Recipes build their file at install time from discs the user has (here: readers patched in)."""

    def sources(self, **readers):
        patcher = mock.patch("fe_modding.content.recipes.disc_sources", lambda: readers)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_icon_from_another_disc(self):
        sheet = icon_sheet()
        self.sources(rd=lambda rel: sheet if rel == "window/icon.tpl" else None)
        pack = Pack("p", "1", "por", ops=[
            {"kind": "item.add", "id": "IID_X", "copy_of": "IID_IRONSWORD", "fields": {"icon": "@icon:rd_sword"}},
            {"kind": "icon.from_disc", "key": "rd_sword", "source": "rd", "cell": 96 + 0}])
        # the cell drawn on that sheet is the Iron Sword's: the project shows it already, so it is shared
        plan = I.prepare(self.project, pack)
        self.assertTrue(plan.ok, plan.summary())
        self.assertEqual(plan.allocations["icon:rd_sword"]["number"], 0)
        other = Image.new("RGBA", (768, 24 * 9), (0, 0, 0, 0))
        other.paste(picture((10, 200, 250, 255)), (24 * 5, 24 * 4))
        drawn = tpl.build_c8_tpl([([other], [0])])
        self.sources(rd=lambda rel: drawn)
        pack.ops[1]["cell"] = 4 * 32 + 5
        plan = I.prepare(self.project, pack)
        self.assertTrue(plan.ok, plan.summary())
        I.install(self.project, plan)
        number = item(self.project, "IID_X").icon
        self.assertTrue(A.same_picture(item_icon(self.project, number), picture((10, 200, 250, 255))))
        self.assertEqual({i.status for i in I.prepare(self.project, pack).items}, {O.SKIP})

    def test_file_from_disc_copies_the_file_and_reinstalls_as_skip(self):
        model = b"RD bowgun model"
        self.sources(rd=lambda rel: model if rel == "xwp/bowgun/bowgun.cmp" else None)
        pack = Pack("p", "1", "por", ops=[
            {"kind": "file.from_disc", "path": "xwp/bowgun/bowgun.cmp", "source": "rd:xwp/bowgun/bowgun.cmp"}])
        plan = I.prepare(self.project, pack)
        self.assertTrue(plan.ok, plan.summary())
        I.install(self.project, plan)
        self.assertEqual(self.project.files.read("files/xwp/bowgun/bowgun.cmp"), model)
        self.assertEqual({i.status for i in I.prepare(self.project, pack).items}, {O.SKIP})
        removal = R.prepare_remove(self.project, "p")
        self.assertTrue(removal.ok, removal.summary())
        R.remove(self.project, removal)
        self.assertIsNone(self.project.files.path("files/xwp/bowgun/bowgun.cmp"))
        pack.ops[0]["source"] = "rd:xwp/nothing/nothing.cmp"
        plan = I.prepare(self.project, pack)
        self.assertFalse(plan.ok)
        self.assertIn("nothing.cmp", plan.summary())

    def test_missing_disc_is_an_error_naming_it(self):
        self.sources()
        pack = Pack("p", "1", "por", ops=[{"kind": "effect.port_rd", "source": "yme/EID_K_WORM.cmp",
                                           "path": "yme/EID_K_WORM.cmp"}])
        plan = I.prepare(self.project, pack)
        self.assertFalse(plan.ok)
        self.assertIn("EID_K_WORM", plan.summary())

    def test_port_and_merge_use_the_formats_and_remove_cleanly(self):
        import sys
        import types
        port = types.SimpleNamespace(
            EffectPortError=ValueError,
            port_fe10_effect_pack=lambda data, name, **_: types.SimpleNamespace(data=b"ported:" + name.encode() + data))
        merge = types.SimpleNamespace(EffectMergeError=ValueError,
                                      merge_effect_packs=lambda a, b, name, delay=0: b"|".join((a, b, name.encode(),
                                                                                                 str(delay).encode())))
        with mock.patch.dict(sys.modules, {"fe_modding.formats.effect_port": port,
                                           "fe_modding.formats.effect_merge": merge}):
            import fe_modding.formats as formats
            with mock.patch.object(formats, "effect_port", port, create=True),                     mock.patch.object(formats, "effect_merge", merge, create=True):
                self.sources(rd=lambda rel: b"RD " + rel.encode())
                pack = Pack("p", "1", "por", ops=[
                    {"kind": "effect.port_rd", "source": "yme/EID_K_WORM.cmp", "path": "yme/EID_K_WORM.cmp"},
                    {"kind": "effect.merge", "base": "yme/EID_K_WORM.cmp", "extra": "rd:yme/EID_WORM.cmp",
                     "path": "yme/EID_K_FLUX.cmp", "name": "EID_K_FLUX", "delay": 12}])
                self.install(pack)
                self.assertEqual(self.project.files.read("files/yme/EID_K_WORM.cmp"),
                                 b"ported:EID_K_WORMRD yme/EID_K_WORM.cmp")
                self.assertEqual(self.project.files.read("files/yme/EID_K_FLUX.cmp"),
                                 b"ported:EID_K_WORMRD yme/EID_K_WORM.cmp|RD yme/EID_WORM.cmp|EID_K_FLUX|12")
                self.assertEqual({i.status for i in I.prepare(self.project, pack).items}, {O.SKIP})
                plan = R.prepare_remove(self.project, "p")
                R.remove(self.project, plan)
        self.assertIsNone(self.project.files.read_or_none("files/yme/EID_K_WORM.cmp"))
        self.assertIsNone(self.project.files.read_or_none("files/yme/EID_K_FLUX.cmp"))


class ExportTests(_Project):
    layout = LAYOUT_OVERLAY  # the older layout needs the disc's file table to tell added files from vanilla ones

    def fresh(self, name="Target"):
        project = ModProject.create(self.tmp, name, Game.PATH_OF_RADIANCE, layout=LAYOUT_OVERLAY)
        project.set_source(self.disc)
        project.extract()
        return project

    def source(self):
        pack = flux_pack()
        pack.ops = [{"kind": "icon.add", "key": "violet", "image": "v.png"}] + pack.ops
        next(op for op in pack.ops if op["kind"] == "item.add")["fields"]["icon"] = "@icon:violet"
        pack.blobs["assets/v.png"] = png(picture((120, 40, 200, 255)))
        self.install(pack)
        patch = Pack("rebalance", "1", "por", ops=[
            {"kind": "item.patch", "id": "IID_IRONSWORD", "fields": {"might": 6, "miid": "MIID_IRONSWORD"}},
            {"kind": "text.patch", "key": "MIID_IRONSWORD", "text": "Iron Blade"}])
        self.install(patch)

    def test_export_holds_what_vanilla_lacks(self):
        from fe_modding.content import export as E
        self.source()
        result = E.export(self.project, [("item", "IID_FLUX"), ("item", "IID_IRONSWORD")], "exported")
        kinds = [op["kind"] for op in result.pack.ops]
        self.assertEqual(kinds, ["icon.add", "text.add", "text.patch", "effect.register", "effect.register",
                                 "item.add", "item.patch", "battle_weapon.add", "camera.add", "camera.add"],
                         result.summary())
        kinds = kinds[:4] + kinds[5:]  # the indexes below skip EID_K_FLUX
        add = result.pack.ops[5]
        self.assertEqual((add["copy_of"], add["fields"]["icon"]), ("IID_IRONSWORD", "@icon:flux"))
        self.assertNotIn("weight", add["fields"])  # same as the Iron Sword
        self.assertEqual(result.pack.ops[3]["flags_like"], "EID_FIRE")
        self.assertEqual(result.pack.ops[6], {"kind": "item.patch", "id": "IID_IRONSWORD",
                                              "fields": {"miid": "MIID_IRONSWORD", "might": 6},
                                              "expect": {"miid": "", "might": 5}})
        self.assertEqual([f.path for f in result.pack.files], ["yme/EID_K_FLUX.cmp"])

    def test_a_ported_rd_effect_becomes_a_recipe(self):
        import sys
        import types
        import fe_modding.formats as formats
        port = types.SimpleNamespace(port_fe10_effect_pack=lambda data, name, **_: types.SimpleNamespace(
            data=b"ported " + data))
        self.install(flux_pack())
        from fe_modding.content import export as E
        self.project.files.write("files/yme/EID_FLUX.cmp", b"ported RD flux")
        with mock.patch.dict(sys.modules, {"fe_modding.formats.effect_port": port}),                 mock.patch.object(formats, "effect_port", port, create=True),                 mock.patch("fe_modding.content.recipes.disc_sources",
                           lambda: {"rd": lambda rel: b"RD flux" if rel == "yme/EID_FLUX.cmp" else None}):
            result = E.export(self.project, [("item", "IID_FLUX")], "dark")
        self.assertIn({"kind": "effect.port_rd", "source": "rd:yme/EID_FLUX.cmp", "path": "yme/EID_FLUX.cmp"},
                      result.pack.ops, result.summary())
        self.assertNotIn("yme/EID_FLUX.cmp", [f.path for f in result.pack.files])
        self.assertIn("yme/EID_K_FLUX.cmp", [f.path for f in result.pack.files])  # not a port: carried

    def test_round_trip_into_a_fresh_project(self):
        from fe_modding.content import export as E
        self.source()
        result = E.export(self.project, [("item", "IID_FLUX"), ("item", "IID_IRONSWORD")], "exported")
        raw = write_pack(None, result.pack)
        target = self.fresh()
        plan = I.prepare(target, read_pack(raw))
        self.assertTrue(plan.ok, plan.summary())
        I.install(target, plan)
        for iid in ("IID_FLUX", "IID_IRONSWORD"):
            a, b = E.item_fields(item(self.project, iid)), E.item_fields(item(target, iid))
            self.assertEqual(a, b, iid)
        self.assertEqual(texts(target)["MIID_IRONSWORD"], "Iron Blade")
        self.assertTrue(A.same_picture(item_icon(target, item(target, "IID_FLUX").icon),
                                       item_icon(self.project, item(self.project, "IID_FLUX").icon)))
        again = E.export(target, [("item", "IID_FLUX"), ("item", "IID_IRONSWORD")], "exported")
        self.assertEqual(manifest_text(again.pack), manifest_text(result.pack))


def lion_pack() -> Pack:
    """A new character with a new class pair, portrait, map model, battle model, support and skill icon."""
    return Pack("lion", "1", "por", ops=[
        {"kind": "icon.add", "key": "roar", "sheet": "skill", "image": "roar.png"},
        {"kind": "text.add", "key": "MPID_LEONIS", "text": "Leonis"},
        {"kind": "face.add", "fid": "FID_LEONIS", "name_id": "MPID_LEONIS", "filename": "LEONIS",
         "left_eye": [10, 20], "right_eye": [30, 20], "mouth": [20, 40]},
        {"kind": "map_anim.add", "aid": "AID_LION_SW", "folder": "lion/", "weapon_type": 1, "blend_weight": 40,
         "textures": [7, 7, 7, 7], "mask": 3},
        {"kind": "class.add", "id": "JID_LION", "copy_of": "JID_RANGER",
         "fields": {"promotes_to": "JID_KING", "movement": 7, "aid": "AID_LION", "skill0": "SID_COUNTER"}},
        {"kind": "class.add", "id": "JID_KING", "copy_of": "JID_RANGER",
         "fields": {"promotes_to": "JID_LION", "movement": 8}},
        {"kind": "character.add", "id": "PID_LEONIS", "copy_of": "PID_BOLE",
         "fields": {"mpid": "MPID_LEONIS", "fid": "FID_LEONIS", "jid": "JID_LION", "affinity": "wind",
                    "level": 9, "growth0": 70}},
        {"kind": "support.pair", "pid_a": "PID_IKE", "pid_b": "PID_LEONIS", "c": 10, "b": 20, "a": 30},
        {"kind": "skill.patch", "id": "SID_COUNTER", "fields": {"param0": "@icon:roar"}, "expect": {"param0": 2}},
        {"kind": "archive.entry", "archive": "zdbx.cmp", "entry": "zu/lion.dbx", "text": "lion model"},
        {"kind": "job_line.set", "jid": "JID_LION", "code": "lion"},
    ], files=[PackFile("Face/LEONIS.cms", "add", sha1(b"leonis")), PackFile("ymu/lion/tex_7.tpl", "add", sha1(b"lion"))],
        blobs={"files/Face/LEONIS.cms": b"leonis", "files/ymu/lion/tex_7.tpl": b"lion",
               "assets/roar.png": png(picture((220, 160, 20, 255), 32))})


class RecordOpTests(_Project):
    layout = LAYOUT_OVERLAY

    def record(self, project, table, name):
        from fe_modding.content import ops_records as R
        data = project.files.read("files/FE8Data.bin")
        return R.record_fields(R.KINDS[table], data, R.record_index(R.KINDS[table], data, name))

    def test_lion_installs(self):
        self.install(lion_pack())
        leonis = self.record(self.project, "character", "PID_LEONIS")
        self.assertEqual((leonis["jid"], leonis["fid"], leonis["affinity"], leonis["level"], leonis["growth0"]),
                         ("JID_LION", "FID_LEONIS", "wind", 9, 70))
        self.assertEqual(self.record(self.project, "class", "JID_KING")["promotes_to"], "JID_LION")
        self.assertEqual(self.record(self.project, "skill", "SID_COUNTER")["param0"], 3)
        faces = fe9_portraits.read_face_table(self.project.files.read("files/Face/facedata.bin"))
        self.assertEqual(faces["FID_LEONIS"].left_eye, (10, 20))
        anims = anim_registry.read_anim_registry(self.project.files.read("files/FE8Anim.bin"))
        self.assertEqual(anims[-1].aid_name, "AID_LION_SW")
        entries = dict(zdbx.read_zdbx_files(self.project.files.read("files/zdbx.cmp")))
        self.assertEqual(zdbx.job_list_models(entries["zdbx/jobList.dbx"].decode())["JID_LION"], "lion")
        from fe_modding.formats import supports
        lists = supports.read_support_lists(self.project.files.read("files/FE8Data.bin"))
        ike = next(s for s in lists if s.owner == "PID_IKE")
        self.assertEqual(ike.slots[ike.slot_of("PID_LEONIS")].a, 30)
        self.assertEqual({i.status for i in I.prepare(self.project, lion_pack()).items}, {O.SKIP})

    def test_missing_class_blocks(self):
        pack = lion_pack()
        pack.ops = [op for op in pack.ops if op.get("id") != "JID_KING"]
        plan = I.prepare(self.project, pack)
        self.assertTrue(any("JID_KING" in p for p in plan.problems), plan.summary())

    def test_class_without_battle_model_warns(self):
        pack = lion_pack()
        pack.ops = [op for op in pack.ops if not (op["kind"] == "job_line.set" and op.get("jid") == "JID_LION")]
        plan = I.prepare(self.project, pack)
        self.assertTrue(plan.ok, plan.summary())            # a warning does not block the install
        self.assertTrue(any("JID_LION" in w and "zu/.dbx" in w for w in plan.warnings), plan.summary())
        self.assertIn("warning: Class JID_LION", plan.summary())

    def test_class_with_battle_model_does_not_warn(self):
        plan = I.prepare(self.project, lion_pack())
        self.assertFalse([w for w in plan.warnings if "JID_LION" in w], plan.summary())

    def test_skill_patch_conflict(self):
        stale = Pack("s", "1", "por", ops=[{"kind": "skill.patch", "id": "SID_COUNTER", "fields": {"param1": 9},
                                            "expect": {"param1": 4}}])
        self.assertEqual([c.op.target for c in I.prepare(self.project, stale).conflicts], ["SID_COUNTER"])

    def test_lion_round_trip(self):
        from fe_modding.content import export as E
        self.install(lion_pack())
        result = E.export(self.project, [("character", "PID_LEONIS")], "lion-out")
        kinds = sorted(op["kind"] for op in result.pack.ops)
        for kind in ("icon.add", "text.add", "face.add", "map_anim.add", "class.add", "character.add",
                     "support.pair", "skill.patch", "archive.entry", "job_line.set"):
            self.assertIn(kind, kinds, result.summary())
        self.assertEqual(sorted(f.path for f in result.pack.files), ["Face/LEONIS.cms", "ymu/lion/tex_7.tpl"])
        target = ExportTests.fresh(self, "Target")
        plan = I.prepare(target, read_pack(write_pack(None, result.pack)))
        self.assertTrue(plan.ok, plan.summary())
        I.install(target, plan)
        for table, name in (("character", "PID_LEONIS"), ("class", "JID_LION"), ("class", "JID_KING")):
            self.assertEqual(self.record(target, table, name), self.record(self.project, table, name), name)
        again = E.export(target, [("character", "PID_LEONIS")], "lion-out")
        self.assertEqual(manifest_text(again.pack), manifest_text(result.pack))


class AllocatorTests(unittest.TestCase):
    def test_full_sheet_grows_a_row(self):
        sheet = A.SHEETS["item"]
        data = icon_sheet(item_rows=4)  # icons 0-31
        image = Image.open(io.BytesIO(png(picture((90, 90, 90, 255)))))
        full = data
        for number in range(1, 32):
            full = A.draw_icon(full, sheet, number, picture((number * 7, 90, 255 - number * 7, 255)))
        game = build_fe8data()
        self.assertEqual(A.free_icon(sheet, full, game), 32)
        grown = A.draw_icon(full, sheet, 32, image)
        images = icons.read_icon_images(grown)
        self.assertEqual(images[0].size, (768, 120))
        self.assertTrue(A.same_picture(icons.item_icon(images, 32), image))
        for number in range(32):
            self.assertTrue(A.same_picture(icons.item_icon(images, number),
                                           icons.item_icon(icons.read_icon_images(full), number)))

    def test_an_icon_quantised_into_the_sheet_still_counts_as_shown(self):
        # more colours than a C8 palette holds: the cell keeps the nearest ones, and a reinstall must still see
        # the picture there (Radiant Dawn icons on the Path of Radiance sheet)
        sheet = A.SHEETS["item"]
        gradient = Image.new("RGBA", (24, 24))
        gradient.putdata([(x * 10, y * 10, (x * y * 7) % 256, 255) for y in range(24) for x in range(24)])
        drawn = A.draw_icon(icon_sheet(), sheet, 5, gradient)
        self.assertFalse(A.same_picture(A.cell_picture(drawn, sheet, 5), gradient))
        self.assertTrue(A.shows_picture(drawn, sheet, 5, gradient))
        self.assertFalse(A.shows_picture(drawn, sheet, 5, picture((255, 0, 0, 255))))
        self.assertFalse(A.shows_picture(drawn, sheet, 6, gradient))

    def test_battle_codes(self):
        self.assertEqual(A.free_battle_code("lion", {"fig1", "kni1"}), "lion")
        self.assertEqual(A.free_battle_code("lion", {"lion"}), "lio0")
        self.assertEqual(A.free_battle_code("leonis", {"leon", "leo0"}), "leo1")
        with self.assertRaises(PackError):
            A.free_battle_code("x!", set())


class PackFileTests(unittest.TestCase):
    def test_round_trip(self):
        raw = write_pack(None, flux_pack())
        pack = read_pack(raw)
        self.assertEqual((pack.id, pack.version, pack.ops, pack.files), (flux_pack().id, "1.0", flux_pack().ops,
                                                                         flux_pack().files))
        self.assertEqual(pack.file_bytes(pack.files[0]), PACK_BYTES)

    def test_manifest_quotes_text(self):
        pack = Pack("p", "1", "por", ops=[{"kind": "text.add", "key": "K", "text": 'A "quote"\nand\\ more'}])
        self.assertEqual(parse_manifest(manifest_text(pack)).ops, pack.ops)

    def test_refusals(self):
        for bad in ('[pack]\nid = "X"\ngame = "por"\n', '[pack]\nid = "x"\ngame = "fe8"\n',
                    '[pack]\nid = "x"\ngame = "por"\n[[file]]\npath = "../evil"\n',
                    '[pack]\nid = "x"\ngame = "por"\n[[file]]\npath = "a"\nmode = "replace"\n'):
            with self.assertRaises(PackError, msg=bad):
                parse_manifest(bad)
        pack = flux_pack()
        pack.blobs = {"files/yme/EID_K_FLUX.cmp": b"tampered"}
        raw = write_pack(None, pack)
        import io
        import zipfile
        out = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(raw)) as src, zipfile.ZipFile(out, "w") as dst:
            for name in src.namelist():
                dst.writestr(name, src.read(name) if name == "manifest.toml" else b"other")
        with self.assertRaises(PackError):
            read_pack(out.getvalue())


FILES = os.environ.get("FE9_EXTRACTED_FILES")


@unittest.skipUnless(FILES, "set FE9_EXTRACTED_FILES to an extracted Path of Radiance files/ directory")
class VanillaDiscInstallTests(unittest.TestCase):
    """The core operations on the US disc's own FE8Data.bin, FE8Effect.bin and Mess/common.m."""

    def test_dark_tome_on_vanilla_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = ModProject.create(tmp, "Mod", Game.PATH_OF_RADIANCE)
            for rel in ("files/FE8Data.bin", "files/FE8Effect.bin", "files/Mess/common.m", "sys/main.dol",
                        "sys/boot.bin"):
                path = project.extracted_dir / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes((Path(FILES).parent / rel).read_bytes())
            pack = Pack("dark", "1", "por", ops=[
                {"kind": "text.add", "key": "MIID_FLUX", "text": "Flux"},
                {"kind": "text.add", "key": "MH_I_FLUX", "text": "A dark tome."},
                {"kind": "effect.register", "name": "EID_FLUX", "flags_like": "EID_THUNDER"},
                {"kind": "item.add", "id": "IID_FLUX", "copy_of": "IID_THUNDER",
                 "fields": {"miid": "MIID_FLUX", "help_key": "MH_I_FLUX", "effect": "EID_FLUX", "might": 7},
                 "rule": {"jids": ["JID_SAGE"]}},
            ])
            plan = I.prepare(project, pack)
            self.assertTrue(plan.ok, plan.summary())
            I.install(project, plan)
            data = project.files.read("files/FE8Data.bin")
            fe8 = fe8data.read_fe8data(data)
            flux, thunder = (next(i for i in fe8.items if i.iid == iid) for iid in ("IID_FLUX", "IID_THUNDER"))
            self.assertEqual(flux.index, len(fe8.items) - 1)
            self.assertEqual((flux.might, flux.hit, flux.weapon_type), (7, thunder.hit, thunder.weapon_type))
            from fe_modding.formats import item_rules
            self.assertEqual(item_rules.read_item_rules(data)["IID_FLUX"].jids, ("JID_SAGE",))
            # the rule needs the main.dol hook: the installer adds it by itself
            from fe_modding.game_code import item_restrictions
            from fe_modding.game_code.dol import Dol
            vanilla_dol = (Path(FILES).parent / "sys/main.dol").read_bytes()
            self.assertIsNotNone(item_restrictions._section(Dol(project.files.read("sys/main.dol"))))
            self.assertEqual({i.status for i in I.prepare(project, pack).items}, {O.SKIP})
            removal = R.prepare_remove(project, "dark")
            self.assertTrue(removal.ok, removal.summary())
            R.remove(project, removal)
            self.assertEqual(project.files.read("sys/main.dol"), vanilla_dol)

    def test_hook_reverted_alone_only_when_no_rule_is_left(self):
        from fe_modding.content import ops_code
        from fe_modding.formats import item_rules
        from fe_modding.game_code import item_restrictions
        from fe_modding.game_code.dol import Dol
        with tempfile.TemporaryDirectory() as tmp:
            project = ModProject.create(tmp, "Mod", Game.PATH_OF_RADIANCE)
            for rel in ("files/FE8Data.bin", "sys/main.dol", "sys/boot.bin"):
                path = project.extracted_dir / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes((Path(FILES).parent / rel).read_bytes())
            pack = Pack("b", "1", "por", ops=[{"kind": "item.add", "id": "IID_CARRIED", "copy_of": "IID_LONGARCH",
                                              "rule": {"sids": ["SID_SHOOT"]}}])
            self.assertEqual(ops_code.effective_ops(pack)[-1], {"kind": ops_code.KIND})
            state = O.State(project)
            op = O.build_op(pack.ops[0], 0, "por")
            op.apply(state)
            hook = ops_code.ItemRulesHook({"kind": ops_code.KIND}, 1)
            hook.pack = pack
            undo = hook.apply(state)
            self.assertEqual(undo, {"action": "added"})
            # another rule (the user's) keeps the hook in
            data = state.require(state.game_data_rel)
            rules = item_rules.read_item_rules(data)
            rules["IID_THUNDER"] = item_rules.ItemRule("IID_THUNDER", jids=("JID_SAGE",))
            state.write(state.game_data_rel, item_rules.write_item_rules(data, rules))
            hook.revert(state, undo)
            self.assertIsNotNone(item_restrictions._section(Dol(state.require("sys/main.dol"))))
            rules.pop("IID_THUNDER")
            state.write(state.game_data_rel, item_rules.write_item_rules(state.require(state.game_data_rel), rules))
            hook.revert(state, undo)
            self.assertIsNone(item_restrictions._section(Dol(state.require("sys/main.dol"))))

    def test_shop_items_on_the_us_shops(self):
        from fe_modding.formats import shop
        with tempfile.TemporaryDirectory() as tmp:
            project = ModProject.create(tmp, "Mod", Game.PATH_OF_RADIANCE)
            for rel in ("FE8Data.bin", "shop/shopitem_n.bin", "shop/shopitem_h.bin", "shop/shopitem_m.bin"):
                path = project.extracted_dir / "files" / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes((Path(FILES) / rel).read_bytes())
            pack = Pack("s", "1", "por", ops=[{"kind": "shop.add_items", "shop": "W", "chapter": 8,
                                               "items": ["IID_THUNDER", "IID_IRONSWORD"]}])
            plan = I.prepare(project, pack)
            self.assertTrue(plan.ok, plan.summary())
            I.install(project, plan)
            for rel in ("n", "h", "m"):
                doc = shop.parse_shop(project.files.read(f"files/shop/shopitem_{rel}.bin"))
                self.assertIn("IID_THUNDER", doc.section("WSHOP_ITEMS_C08").items)
            self.assertEqual({i.status for i in I.prepare(project, pack).items}, {O.SKIP})

    def test_recolor_a_disc_effect(self):
        from fe_modding.formats import effects
        with tempfile.TemporaryDirectory() as tmp:
            project = ModProject.create(tmp, "Mod", Game.PATH_OF_RADIANCE)
            for rel in ("FE8Data.bin", "yme/EID_FIRE.cmp"):
                path = project.extracted_dir / "files" / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes((Path(FILES) / rel).read_bytes())
            pack = Pack("r", "1", "por", ops=[{"kind": "effect.recolor", "source": "yme/EID_FIRE.cmp",
                                               "path": "yme/EID_BLUEFIRE.cmp", "shift": 200}])
            plan = I.prepare(project, pack)
            self.assertTrue(plan.ok, plan.summary())
            I.install(project, plan)
            parts = effects.read_effect_pack(project.files.read("files/yme/EID_BLUEFIRE.cmp"))
            self.assertEqual(effects.validate_pack(parts), "EID_BLUEFIRE")
            self.assertEqual({i.status for i in I.prepare(project, pack).items}, {O.SKIP})

    def test_us_sheet_allocations(self):
        sheet_data = (Path(FILES) / "window/icon.tpl").read_bytes()
        game = (Path(FILES) / "FE8Data.bin").read_bytes()
        # 187-191 hold pictures no item uses: the first free icon is the first one past the 216-pixel sheet
        self.assertEqual(A.free_icon(A.SHEETS["item"], sheet_data, game), 192)
        self.assertEqual(A.free_icon(A.SHEETS["skill"], sheet_data, game), 80)  # 46 icons, then drawn empty frames
        from fe_modding.formats import zdbx
        codes = A.used_battle_codes((Path(FILES) / "zdbx.cmp").read_bytes())
        self.assertIn("fig1", codes)
        self.assertNotIn(A.free_battle_code("fig1", codes), codes)
        self.assertTrue(A.used_sound_ids((Path(FILES) / "Sound/gcfesnd.bin").read_bytes()))


RD_FILES = os.environ.get("FE10_EXTRACTED_FILES")


def rd_pack(**changes) -> Pack:
    pack = Pack("rd-tomes", "1", "rd", "RD tomes", ops=[
        {"kind": "text.add", "key": "MIID_CONTENT_FLUX", "text": "Flux"},
        {"kind": "effect.register", "name": "EID_K_CONTENT_FLUX", "flags_like": "EID_K_FIRE"},
        {"kind": "item.add", "id": "IID_CONTENT_FLUX", "copy_of": "IID_IRONSWORD",
         "fields": {"miid": "MIID_CONTENT_FLUX", "might": 9, "attributes": ["IATTR_MAG"]}},
        {"kind": "class.add", "id": "JID_CONTENT_LION", "copy_of": "JID_BRAVE", "fields": {}},
        {"kind": "character.patch", "id": "PID_IKE", "fields": {"level": 12, "skills": ["SID_HERO"]},
         "expect": {"level": 11}},
        {"kind": "skill.patch", "id": "SID_HERO", "fields": {}},
    ])
    for key, value in changes.items():
        setattr(pack, key, value)
    return pack


@unittest.skipUnless(RD_FILES, "set FE10_EXTRACTED_FILES to an extracted Radiant Dawn files/ directory")
class RadiantDawnTests(unittest.TestCase):
    """Radiant Dawn packs on the disc's own FE10Data.cms, FE10Effect.cms and Mess/common.m."""

    RELS = ("FE10Data.cms", "FE10Effect.cms", "Mess/common.m")

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.project = ModProject.create(self._tmp.name, "Mod", Game.RADIANT_DAWN)
        for rel in self.RELS:
            path = self.project.extracted_dir / "files" / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes((Path(RD_FILES) / rel).read_bytes())

    def data(self):
        from fe_modding.content import ops_rd
        return lz10.decompress(self.project.files.read("files/FE10Data.cms")), ops_rd

    def test_install_reinstall_remove(self):
        pack = rd_pack()
        data, rd = self.data()
        hp_key = next(k for k in rd.record_values(data, "class", 0) if k.lower() == "base_hp")
        pack.ops[3]["fields"] = {hp_key: 30}
        plan = I.prepare(self.project, pack)
        self.assertTrue(plan.ok, plan.summary())
        I.install(self.project, plan)
        data, rd = self.data()
        flux = rd.record_values(data, "item", rd.record_index(data, "item", "IID_CONTENT_FLUX"))
        self.assertEqual((flux["miid"], flux["might"], flux["attributes"]), ("MIID_CONTENT_FLUX", 9, ["IATTR_MAG"]))
        lion = rd.record_values(data, "class", rd.record_index(data, "class", "JID_CONTENT_LION"))
        self.assertEqual(lion[hp_key], 30)
        ike = rd.record_values(data, "character", rd.record_index(data, "character", "PID_IKE"))
        self.assertEqual((ike["level"], ike["skills"]), (12, ["SID_HERO"]))
        from fe_modding.formats import fe10_effect_registry as fx
        registry = fx.read_fe10_effect_registry(lz10.decompress(self.project.files.read("files/FE10Effect.cms")))
        self.assertEqual(registry.records[-1].eid_name, "EID_K_CONTENT_FLUX")
        self.assertEqual({i.status for i in I.prepare(self.project, pack).items}, {O.SKIP})

        plan = R.prepare_remove(self.project, "rd-tomes")
        R.remove(self.project, plan)
        for rel in self.RELS:
            self.assertEqual(self.project.files.read(f"files/{rel}"), (Path(RD_FILES) / rel).read_bytes(), rel)

    def test_edited_since_reverts_records(self):
        pack = rd_pack()
        pack.ops = [op for op in pack.ops if op["kind"] != "class.add"]
        I.install(self.project, I.prepare(self.project, pack))
        data, rd = self.data()
        from fe_modding.formats import fe10data
        sword = rd.record_index(data, "item", "IID_IRONSWORD")
        self.project.files.write("files/FE10Data.cms", lz10.compress(fe10data.patch_field(data, "item", sword,
                                                                                           "might", 7)))
        plan = R.prepare_remove(self.project, "rd-tomes")
        statuses = {i.target: i.status for i in plan.items}
        self.assertEqual((statuses["IID_CONTENT_FLUX"], statuses["PID_IKE"]), (R.REVERTED, R.REVERTED),
                         plan.summary())
        R.remove(self.project, plan)
        data, rd = self.data()
        self.assertIsNone(rd.record_index(data, "item", "IID_CONTENT_FLUX"))
        self.assertEqual(rd.record_values(data, "item", sword)["might"], 7)
        ike = rd.record_values(data, "character", rd.record_index(data, "character", "PID_IKE"))
        self.assertEqual((ike["level"], ike["skills"]), (11, ["SID_HERO", "SID_EQ_A"]))

    def test_export_round_trip(self):
        from fe_modding.content import export as E
        pack = rd_pack()
        I.install(self.project, I.prepare(self.project, pack))
        result = E.export(self.project, [("item", "IID_CONTENT_FLUX"), ("character", "PID_IKE"),
                                         ("class", "JID_CONTENT_LION")], "rd-copy")
        kinds = {(op["kind"], op.get("id") or op.get("name") or op.get("key")) for op in result.pack.ops}
        self.assertTrue({("item.add", "IID_CONTENT_FLUX"), ("character.patch", "PID_IKE"),
                         ("class.add", "JID_CONTENT_LION"), ("text.add", "MIID_CONTENT_FLUX")} <= kinds,
                        result.summary())
        self.assertEqual(result.pack.game, "rd")
        with tempfile.TemporaryDirectory() as tmp:
            other = ModProject.create(tmp, "Copy", Game.RADIANT_DAWN)
            for rel in self.RELS:
                path = other.extracted_dir / "files" / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes((Path(RD_FILES) / rel).read_bytes())
            plan = I.prepare(other, read_pack(write_pack(None, result.pack)))
            self.assertTrue(plan.ok, plan.summary())
            I.install(other, plan)
            from fe_modding.content import ops_rd as rd
            a = lz10.decompress(self.project.files.read("files/FE10Data.cms"))
            b = lz10.decompress(other.files.read("files/FE10Data.cms"))
            for kind, name in (("item", "IID_CONTENT_FLUX"), ("character", "PID_IKE"), ("class", "JID_CONTENT_LION")):
                self.assertEqual(rd.record_values(a, kind, rd.record_index(a, kind, name)),
                                 rd.record_values(b, kind, rd.record_index(b, kind, name)), name)

    def test_por_only_kinds_are_refused(self):
        pack = Pack("x", "1", "rd", ops=[{"kind": "shop.add_items", "shop": "W", "chapter": 1, "items": []}])
        plan = I.prepare(self.project, pack)
        self.assertIn("not available for Radiant Dawn", plan.summary())


class ContentDialogTests(_Project):
    layout = LAYOUT_OVERLAY

    def setUp(self):
        super().setUp()
        import tkinter as tk
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)

    def test_export_then_install_through_the_dialogs(self):
        from fe_modding.gui.content_dialog import ExportContentDialog, InstallContentDialog
        self.install(flux_pack())
        dialog = ExportContentDialog(self.root, self.project)
        self.assertEqual(dialog._iids, ["IID_FLUX"])  # only what differs from vanilla
        dialog._items.selection_set(0)
        dialog._id.set("dark")
        result = dialog._run_preview()
        self.assertIn("item IID_FLUX (new, like IID_IRONSWORD)", result.included)
        dialog.destroy()

        target = ExportTests.fresh(self, "Target")
        installed = []
        install = InstallContentDialog(self.root, target, lambda: installed.append(True))
        install._pack = read_pack(write_pack(None, result.pack))
        install._refresh()
        self.assertEqual(str(install._install.cget("state")), "normal")
        with mock.patch("tkinter.messagebox.showinfo"):
            install._run()
        self.assertEqual(installed, [True])
        self.assertEqual(item(target, "IID_FLUX").might, 3)

    def test_update_then_remove_through_the_dialogs(self):
        from fe_modding.gui.content_dialog import InstallContentDialog, InstalledPacksDialog
        self.install(flux_pack())
        dialog = InstallContentDialog(self.root, self.project, lambda: None)
        new = flux_pack(version="2.0")
        new.ops = [dict(op, fields={**op["fields"], "might": 4}) if op.get("id") == "IID_FLUX" else op
                   for op in new.ops]
        dialog._pack = new
        dialog._refresh()
        self.assertTrue(dialog._updating)
        self.assertIn("Updates dark-tomes 1.0 to 2.0", dialog._problems.cget("text"))
        with mock.patch("tkinter.messagebox.showinfo"):
            dialog._run()
        self.assertEqual(item(self.project, "IID_FLUX").might, 4)

        changed = []
        manage = InstalledPacksDialog(self.root, self.project, lambda: changed.append(True))
        self.assertEqual(manage._tree.get_children(), ("dark-tomes",))
        manage._tree.selection_set("dark-tomes")
        self.assertIsNotNone(manage._remove(confirm=lambda _text: True))
        self.assertEqual(manage._tree.get_children(), ())
        manage._close()
        self.assertEqual(changed, [True])
        self.assertIsNone(item(self.project, "IID_FLUX"))


if __name__ == "__main__":
    unittest.main()
