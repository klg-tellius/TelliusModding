"""The reference graph of Path of Radiance's shared files: what each record kind is named by, what its fields
point at, and which numbers two mods could both pick.

A content pack (``research/CONTENT_PACKS_PLAN.md``) stores additions to shared files as operations by name. This
module is the map those operations and the exporter's reference walker follow:

- :data:`KINDS`: every record kind a pack can add or change, the file that holds it, how the game names a record
  (:data:`LABEL`, :data:`NAME`, :data:`DERIVED`, :data:`NUMBER`, :data:`FIXED`) and the writer that adds one.
- :data:`LINKS`: every field that points at another record, and how (by label, by a name built from the source's
  own ID, or by number).
- :data:`POSITIONAL`: the places where a record's *position* matters, which no name can carry.

Kinds whose ID is :data:`NUMBER` need an allocator at install time (Phase 2); :func:`allocated_kinds` lists them.
:func:`check_vanilla` reads an extracted disc and resolves every link it can, so the map is tested against the game.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

#: How a record is named. LABEL: an ID string with a prefix (``IID_FLUX``) that the game looks up. NAME: a free
#: name, also looked up (``FLUX_at0``, a battle model code). DERIVED: no name of its own; found from another
#: record's ID (``xwp/FLUX.dbx`` from ``IID_FLUX``). NUMBER: a number two packs could both pick (icon cells,
#: sound ids): allocated at install. FIXED: a set the engine walks to a literal count (skills, terrain): records
#: can be changed, never added.
LABEL, NAME, DERIVED, NUMBER, FIXED = "label", "name", "derived", "number", "fixed"


@dataclass(frozen=True)
class Kind:
    name: str
    file: str  # disc path under files/ ("FE8Data.bin#ItemData": a section of the file)
    naming: str  # LABEL, NAME, DERIVED, NUMBER or FIXED
    key: str  # what names one record
    writer: str  # the existing function that adds or edits one ("" when there is none yet)
    notes: str = ""
    in_system_cmp: bool = False  # the game reads the copy bundled in system.cmp


@dataclass(frozen=True)
class Link:
    source: str  # kind name
    field: str  # field of the source record
    target: str  # kind name
    by: str  # LABEL, NAME, DERIVED or NUMBER
    notes: str = ""


KINDS: dict[str, Kind] = {k.name: k for k in (
    # FE8Data.bin (bundled in system.cmp; the loose copy is the one editors change)
    Kind("character", "FE8Data.bin#PersonData", LABEL, "PID_", "fe8data.add_record",
         "Saved by 1-based position: append only.", True),
    Kind("class", "FE8Data.bin#JobData", LABEL, "JID_", "fe8data.add_record",
         "Saved by 1-based position: append only. promotes_to is two-way.", True),
    Kind("item", "FE8Data.bin#ItemData", LABEL, "IID_", "fe8data.add_record",
         "Saved by 1-based position: append only.", True),
    Kind("skill", "FE8Data.bin#SkillData", FIXED, "SID_", "fe8data.patch_skill_field",
         "Looped to a literal 98 and indexed by literal skill ids: edit only, no new skills.", True),
    Kind("chapter", "FE8Data.bin#ChapterData", NUMBER, "chapter id (+0x3C)", "fe8data.add_record",
         "A new chapter takes the lowest free story id (33-89); its shop sections, script and messages are "
         "named by the chapter's disc file number.", True),
    Kind("item_rule", "FE8Data.bin#ItemRestrictionData", DERIVED, "the item's IID", "item_rules.write_item_rules",
         "Needs the item-rules main.dol hook.", True),
    Kind("support_list", "FE8Data.bin#RelianceData", DERIVED, "owner PID", "supports.write_support_lists",
         "A slot's index is saved with the unit: add slots, never move them.", True),
    Kind("bond", "FE8Data.bin#KiznaData", DERIVED, "PID pair", "supports.write_bonds", "", True),
    Kind("affinity", "FE8Data.bin#DivineData", FIXED, "affinity token", "supports",
         "Nine affinities; rows can be edited.", True),
    Kind("army", "FE8Data.bin#GroupData", FIXED, "army index", "", "Army-name keys.", True),
    Kind("terrain", "FE8Data.bin#TerrainData", FIXED, "terrain index", "fe8data.patch_terrain_field",
         "The engine walks a fixed 77 entries.", True),
    Kind("battle_backdrop", "FE8Data.bin#BattleTerrData", NAME, "map name (bmapNN)", "fe8data",
         "One row per map, one battle-scene name per terrain.", True),
    # Other shared files
    Kind("effect", "FE8Effect.bin", LABEL, "EID_", "effects.add_registry_record",
         "Flags byte 1 is an unconfirmed small number (0-66): copy the flags of a vanilla effect "
         "(flags_like), do not invent them.", True),
    Kind("map_anim", "FE8Anim.bin", LABEL, "AID_<base><weapon suffix>", "model_slots.clone_map_model",
         "Registered by name, order free.", True),
    Kind("face", "Face/facedata.bin", LABEL, "FID_ (and FID_L_ for the large face)", "portraits.add_portrait",
         "", True),
    Kind("message", "Mess/*.m", LABEL, "message key (MPID_, MIID_, MH_I_, MSID_...)",
         "message_reference.create_message", "Item, class, character and skill names are in common.m.", True),
    Kind("item_icon", "window/icon.tpl#0", NUMBER, "item +0x49 (cell = icon + 96)", "tpl.append_images",
         "24x24 cells, 32 per row; the sheet can grow taller.", True),
    Kind("skill_icon", "window/icon.tpl#1", NUMBER, "skill +0x19 (cell = icon - 1, 0 = none)", "tpl.append_images",
         "32x32 cells, 32 per row.", True),
    Kind("battle_weapon", "zdbx.cmp:xwp/<NAME>.dbx", DERIVED, "the item's IID without IID_",
         "battle_tables.add_entry", "No table: bare hands, no spell effect."),
    Kind("magic_camera", "xcam/magic/cam.cmp:<NAME>_at0, _at1", DERIVED, "battle weapon name",
         "battle_camera.new_script", "Loaded for kind 4 (magic) weapons."),
    Kind("job_line", "zdbx.cmp:zdbx/jobList.dbx", DERIVED, "AID, JID+PID or JID", "zdbx.set_job_model",
         "Picks the battle model code."),
    Kind("battle_model", "zdbx.cmp:zu/<code>.dbx + zu/<code>_prm.dbx, files zu/<code>/", NAME,
         "4-character code", "model_slots.clone_battle_model",
         "Codes are cut to 4 characters, so two packs can pick the same one: treat as allocated."),
    Kind("battle_scenery", "zdbx.cmp:zbg/<name>/param.dbx, files zbg/<name>/", NAME, "scenery name",
         "battle_scenery.clone_scenery", ""),
    Kind("sfx_cue", "Sound/gcfesnd.bin", NAME, "SFX_ name", "gcfesnd.add_sfx_cue", ""),
    Kind("bgm_cue", "Sound/gcfesnd.bin", NAME, "BGM_ name", "gcfesnd.add_bgm_cue", "Points at a Sound/*.stm file."),
    Kind("sound", "Sound/*.pool/.proj/.sdir/.samp (MusyX)", NUMBER, "sound id", "musyx_write",
         "A new sample needs a free sound id."),
    Kind("shop", "shop/shopitem_<n|h|m>.bin", DERIVED, "[WIF]SHOP_ITEMS_C<chapter file number>",
         "shop.add_chapter", "Lists of IIDs per chapter and difficulty."),
    # Own files: copied whole, named by their path
    Kind("effect_pack", "yme/<EID>.cmp", DERIVED, "the effect's name", "", "Battle effects keep the K_."),
    Kind("map_model", "ymu/<folder>/", NAME, "folder name", "model_slots.clone_map_model",
         "tex_<n>.tpl numbers are local to the folder."),
    Kind("weapon_model", "xwp/<folder>/<model>.cmp", NAME, "folder", "weapon_slots.clone_weapon_model", ""),
    Kind("portrait_textures", "Face/<filename>.cms", NAME, "file name", "portraits.add_portrait",
         "The mini-face index is a texture of this file, not a shared number."),
    Kind("stream", "Sound/*.stm", NAME, "file name", "", ""),
)}

_CHAR, _CLASS, _ITEM, _SKILL = "character", "class", "item", "skill"

LINKS: tuple[Link, ...] = (
    Link(_CHAR, "mpid", "message", LABEL),
    Link(_CHAR, "fid", "face", LABEL, "FID_L_<same> is the large face."),
    Link(_CHAR, "jid", _CLASS, LABEL),
    Link(_CHAR, "sids", _SKILL, LABEL),
    Link(_CHAR, "aid_unpromoted", "map_anim", LABEL, "Base name: the game adds the weapon suffix."),
    Link(_CHAR, "aid_promoted", "map_anim", LABEL, "Base name: the game adds the weapon suffix."),
    Link(_CHAR, "affinity", "affinity", LABEL),
    Link(_CHAR, "pid", "job_line", DERIVED, "JID+PID and AID lines pick a personal battle model."),
    Link(_CHAR, "pid", "support_list", DERIVED),
    Link(_CHAR, "pid", "bond", DERIVED),
    Link(_CLASS, "mjid", "message", LABEL),
    Link(_CLASS, "hybrid_id", "message", LABEL, "The class description."),
    Link(_CLASS, "promotes_to", _CLASS, LABEL),
    Link(_CLASS, "innate_weapon", _ITEM, LABEL),
    Link(_CLASS, "skills", _SKILL, LABEL),
    Link(_CLASS, "aid", "map_anim", LABEL, "Base name; used when the character has none."),
    Link(_CLASS, "jid", "job_line", DERIVED),
    Link(_ITEM, "miid", "message", LABEL),
    Link(_ITEM, "help_key", "message", LABEL),
    Link(_ITEM, "effect", "effect", LABEL, "Map/use effect."),
    Link(_ITEM, "weapon_effect", "effect", LABEL),
    Link(_ITEM, "icon", "item_icon", NUMBER),
    Link(_ITEM, "iid", "battle_weapon", DERIVED),
    Link(_ITEM, "iid", "item_rule", DERIVED),
    Link(_SKILL, "msid", "message", LABEL),
    Link(_SKILL, "help_key", "message", LABEL),
    Link(_SKILL, "effect", "effect", LABEL),
    Link(_SKILL, "icon", "skill_icon", NUMBER),
    Link(_SKILL, "skill_items", _ITEM, LABEL, "The scroll that teaches it."),
    Link(_SKILL, "restricted_to", _CHAR, LABEL, "PID_ or JID_ labels."),
    Link("item_rule", "rules", _CHAR, LABEL, "Rules name PIDs, JIDs and SIDs."),
    Link("support_list", "partners", _CHAR, LABEL),
    Link("bond", "pids", _CHAR, LABEL),
    Link("effect", "next_in_chain", "effect", LABEL),
    Link("effect", "name", "effect_pack", DERIVED, "Registry names drop the K_ the battle packs keep."),
    Link("map_anim", "class_folder", "map_model", NAME),
    Link("face", "filename", "portrait_textures", NAME),
    Link("face", "name_id", "message", LABEL),
    Link("battle_weapon", "effectId", "effect_pack", NAME),
    Link("battle_weapon", "damageEffId", "effect_pack", NAME),
    Link("battle_weapon", "model", "weapon_model", NAME),
    Link("battle_weapon", "name", "magic_camera", DERIVED, "Magic weapons only."),
    Link("job_line", "code", "battle_model", NAME),
    Link("battle_backdrop", "scenes", "battle_scenery", NAME),
    Link("chapter", "title_key", "message", LABEL),
    Link("chapter", "bgm", "bgm_cue", NAME),
    Link("bgm_cue", "path", "stream", NAME),
    Link("sfx_cue", "sound_id", "sound", NUMBER),
    Link("shop", "items", _ITEM, LABEL),
)

#: Where a record's position, not its name, is what the game or a save keeps.
POSITIONAL: tuple[tuple[str, str], ...] = (
    ("character, class, item", "Saves store the 1-based table position: append new records, never insert, "
                               "remove or reorder (fe8data.SAVED_BY_NUMBER)."),
    ("skill", "SkillData is a fixed 98-record table indexed by literal ids; a save's skill bits are table "
              "indices (fe8data.FIXED_TABLES)."),
    ("support_list", "The partner slot index is saved with the unit (support points at unit +0x214 + slot)."),
    ("terrain", "Map tiles name terrain by index into a fixed 77-entry table."),
    ("chapter, shop, message, script", "A chapter's shop sections, Mess/cNN.m and Scripts file are named by its "
                                       "disc file number, which a save stores."),
    ("item_icon, skill_icon", "Cells are numbered by position in the sheet."),
)

#: Inbound references: files that name records by label but are not records a pack adds (fe8_references searches
#: them). A pack carrying a chapter carries them whole.
INBOUND_TEXT_FILES = ("Scripts/*.cmb", "zmap/*/dispos.cmp", "cp_data.bin", "sys/main.dol")


#: A job-list code meaning "no battle model" (children, citizens, the black dragon).
NO_BATTLE_MODEL = "no"

#: What :func:`check_vanilla` finds unresolved on the US disc (GFEE01), and why. An installer cannot demand that
#: every key of a record copied from vanilla resolves; it checks the keys a pack adds.
VANILLA_GAPS = {
    "character.fid -> face (large)": "158 generic faces have no FID_L_ twin; only named characters need one.",
    "character.mpid -> message": "3 keys with no text (MPID_HEATHER, MPID_BLACKKNIGHT).",
    "class.mjid -> message": "MJID_BLACKDRAGON and the typo MJID_CITIZRN.",
    "class.hybrid_id -> message": "the two black dragon descriptions.",
    "class.promotes_to -> class": "JID_PRIEST/F and JID_THIEF/F do not exist.",
    "class.aid -> map_anim": "6 base names with no FE8Anim record (female sage/swordmaster, black dragon).",
    "item.miid -> message": "14 unused items (staves and scrolls cut from the game).",
    "item.help_key -> message": "the same unused items.",
    "skill.help_key -> message": "12 skills whose Mess_Help_skill_ key has no text.",
    "face.name_id -> message": "17 army and group faces whose name key has no text.",
    "item.iid -> battle_weapon (weapons and tomes)": "siege tomes, ballistae, laguz beaks and the Devil Axe "
                                                      "have no xwp table (13 items).",
    "job_line.code -> battle_model": "asm2 (JID_ASSASSIN/F) has no zu/ model.",
}


def allocated_kinds() -> list[str]:
    """Kinds whose records are numbered: a pack names them ``@kind:key`` and the target allocates the number."""
    return [k.name for k in KINDS.values() if k.naming == NUMBER or k.name == "battle_model"]


def links_from(kind: str) -> list[Link]:
    return [link for link in LINKS if link.source == kind]


def validate_graph() -> list[str]:
    """Problems in the tables themselves (a link to an unknown kind...)."""
    problems = []
    for link in LINKS:
        for end in (link.source, link.target):
            if end not in KINDS:
                problems.append(f"{link.source}.{link.field} -> {link.target}: unknown kind {end}")
        if link.by not in (LABEL, NAME, DERIVED, NUMBER):
            problems.append(f"{link.source}.{link.field}: unknown 'by' {link.by}")
    return problems


# --- vanilla check ---------------------------------------------------------------------------------------------


@dataclass
class LinkResult:
    link: str
    checked: int = 0
    missing: list[str] = field(default_factory=list)

    def line(self) -> str:
        shown = ", ".join(self.missing[:6]) + (" ..." if len(self.missing) > 6 else "")
        return f"{self.link}: {self.checked} checked, {len(self.missing)} unresolved" + (f" ({shown})" if shown else "")


class _Disc:
    """Lazy readers over an extracted Path of Radiance ``files/`` tree (system.cmp copies win)."""

    def __init__(self, files: Path):
        from ..formats import lz10, pak
        self.files = files
        unpacked = lz10.decompress((files / "system.cmp").read_bytes())
        self.system = {e.name.lower(): pak.read_pak_file_content(unpacked, e) for e in pak.read_pak_entries(unpacked)}
        self._cache: dict[str, object] = {}

    def file(self, path: str) -> bytes:
        inner = self.system.get(path.lower())
        return inner if inner is not None else _find(self.files, path).read_bytes()

    def get(self, name: str, build: Callable[[], object]):
        if name not in self._cache:
            self._cache[name] = build()
        return self._cache[name]


def _find(root: Path, relative: str) -> Path:
    path = root
    for part in relative.split("/"):
        matches = [p for p in path.iterdir() if p.name.lower() == part.lower()] if path.is_dir() else []
        if not matches:
            raise FileNotFoundError(root / relative)
        path = matches[0]
    return path


def check_vanilla(files: Path | str) -> list[LinkResult]:
    """Resolve every link this module can read on an extracted disc's ``files/`` directory.

    An unresolved reference is not necessarily wrong (vanilla has dead keys); the point is to see which links
    hold in the game's own data before an installer relies on them."""
    from ..formats import anim_registry, battle_camera, battle_weapons, effect_registry, fe8data, fe9_portraits
    from ..formats import icons, message, shop, zdbx
    import io

    disc = _Disc(Path(files))
    data = disc.file("FE8Data.bin")
    fe8 = fe8data.read_fe8data(data)
    pids = {c.pid for c in fe8.characters if c.pid}
    jids = {c.jid for c in fe8.classes if c.jid}
    iids = {i.iid for i in fe8.items if i.iid}
    sids = {s.sid for s in fe8.skills if s.sid}
    effects = effect_registry.read_effect_registry(disc.file("FE8Effect.bin"))
    eids = {e.eid_name for e in effects}
    anims = anim_registry.read_anim_registry(disc.file("FE8Anim.bin"))
    anim_bases = {a.base_aid for a in anims}
    faces = fe9_portraits.read_face_table(disc.file("face/facedata.bin"))
    keys: set[str] = set()
    for m in sorted((Path(files) / "Mess").glob("*.m")):
        keys |= {msg.speaker for msg in message.read_messages(io.BytesIO(disc.file(f"Mess/{m.name}")))}
    keys |= {msg.speaker for msg in message.read_messages(io.BytesIO(disc.file("mess/common.m")))}
    images = icons.read_icon_images(disc.file("window/icon.tpl"))
    item_cells = icons.cell_count(images, 0, 24)
    skill_cells = icons.cell_count(images, 1, 32)
    dbx = {e.name: e.text for e in zdbx.read_zdbx_archive(disc.file("zdbx.cmp"))}
    packs = {p.stem.upper() for p in _find(Path(files), "yme").glob("*.cmp")}

    results: list[LinkResult] = []

    def run(name: str, values, exists: Callable[[str], bool]) -> None:
        result = LinkResult(name)
        for owner, value in values:
            if value is None or value == "":
                continue
            result.checked += 1
            if not exists(value):
                result.missing.append(f"{owner}:{value}")
        results.append(result)

    run("character.mpid -> message", ((c.pid, c.mpid) for c in fe8.characters), keys.__contains__)
    run("character.fid -> face", ((c.pid, c.fid) for c in fe8.characters), faces.__contains__)
    run("character.fid -> face (large)", ((c.pid, c.fid) for c in fe8.characters),
        lambda f: fe9_portraits.large_face_id(f) in faces)
    run("character.jid -> class", ((c.pid, c.jid) for c in fe8.characters), jids.__contains__)
    run("character.sids -> skill", ((c.pid, s) for c in fe8.characters for s in c.sids), sids.__contains__)
    run("character.aid -> map_anim", ((c.pid, a) for c in fe8.characters for a in (c.aid_unpromoted, c.aid_promoted)),
        anim_bases.__contains__)
    run("class.mjid -> message", ((c.jid, c.mjid) for c in fe8.classes), keys.__contains__)
    run("class.hybrid_id -> message", ((c.jid, c.hybrid_id) for c in fe8.classes), keys.__contains__)
    run("class.promotes_to -> class", ((c.jid, c.promotes_to) for c in fe8.classes), jids.__contains__)
    run("class.innate_weapon -> item", ((c.jid, c.innate_weapon) for c in fe8.classes), iids.__contains__)
    run("class.skills -> skill", ((c.jid, s) for c in fe8.classes for s in c.skills), sids.__contains__)
    run("class.aid -> map_anim", ((c.jid, c.aid) for c in fe8.classes), anim_bases.__contains__)
    run("item.miid -> message", ((i.iid, i.miid) for i in fe8.items), keys.__contains__)
    run("item.help_key -> message", ((i.iid, i.help_key) for i in fe8.items), keys.__contains__)
    run("item.effect -> effect", ((i.iid, i.effect) for i in fe8.items), eids.__contains__)
    run("item.weapon_effect -> effect", ((i.iid, i.weapon_effect) for i in fe8.items), eids.__contains__)
    run("item.icon -> item_icon", ((i.iid, str(i.icon)) for i in fe8.items),
        lambda n: icons.item_cell(int(n)) < item_cells)
    run("skill.msid -> message", ((s.sid, s.msid) for s in fe8.skills), keys.__contains__)
    run("skill.help_key -> message", ((s.sid, s.help_key) for s in fe8.skills), keys.__contains__)
    run("skill.effect -> effect", ((s.sid, s.effect) for s in fe8.skills), eids.__contains__)
    run("skill.icon -> skill_icon", ((s.sid, str(s.params[0])) for s in fe8.skills if s.params[0]),
        lambda n: (icons.skill_cell(int(n)) or 0) < skill_cells)
    run("skill.skill_items -> item", ((s.sid, i) for s in fe8.skills for i in s.skill_items), iids.__contains__)
    run("skill.restricted_to -> character/class", ((s.sid, r) for s in fe8.skills for r in s.restricted_to),
        lambda r: r in pids or r in jids)
    run("effect.next_in_chain -> effect", ((e.eid_name, e.next_in_chain) for e in effects), eids.__contains__)
    run("effect.name -> effect_pack", ((e.eid_name, e.eid_name) for e in effects),
        lambda n: n.upper() in packs or n.replace("EID_", "EID_K_", 1).upper() in packs)
    run("face.name_id -> message", ((f.fid, f.name_id) for f in faces.values()), keys.__contains__)
    face_files = {p.stem.upper() for p in _find(Path(files), "Face").glob("*.cms")}
    run("face.filename -> portrait_textures", ((f.fid, f.filename) for f in faces.values()),
        lambda n: Path(n).stem.upper() in face_files)
    ymu = {p.name.lower() for p in _find(Path(files), "ymu").iterdir() if p.is_dir()}
    run("map_anim.class_folder -> map_model", ((a.aid_name, a.class_folder) for a in anims),
        lambda f: f.rstrip("/").lower() in ymu)

    weapons = {}
    for name, text in dbx.items():
        if name.lower().startswith("xwp/") and name.lower().endswith(".dbx"):
            try:
                weapons[Path(name).stem.upper()] = battle_weapons.read_weapon(text)
            except Exception:  # noqa: BLE001 - a table that does not parse is reported below
                weapons[Path(name).stem.upper()] = None
    run("item.iid -> battle_weapon (weapons and tomes)",
        ((i.iid, i.iid) for i in fe8.items if i.weapon_type and i.weapon_type not in ("rod", "item", "acc")),
        lambda iid: iid.removeprefix("IID_").upper() in weapons)
    run("battle_weapon.effectId -> effect_pack", ((n, w.effect_id) for n, w in weapons.items() if w),
        lambda e: e.upper() in packs)
    run("battle_weapon.damageEffId -> effect_pack", ((n, w.damage_effect_id) for n, w in weapons.items() if w),
        lambda e: e.upper() in packs)
    camera = {s.name for s in battle_camera.read_script_pack(disc.file("xcam/magic/cam.cmp"))}
    run("battle_weapon.name -> magic_camera _at0", ((n, n) for n, w in weapons.items() if w and w.kind == 4),
        lambda n: any(c.upper() == f"{n}_AT0" for c in camera))
    job = next(t for n, t in dbx.items() if n.lower() == "zdbx/joblist.dbx")
    codes = {Path(n).stem.upper() for n in dbx if n.lower().startswith("zu/") and not n.lower().endswith("_prm.dbx")}
    run("job_line.code -> battle_model",
        ((key, code) for key, code in zdbx.job_list_models(job).items() if code != NO_BATTLE_MODEL),
        lambda c: c.upper()[:4] in {x[:4] for x in codes})
    for difficulty in ("n", "h", "m"):
        doc = shop.parse_shop(disc.file(f"shop/shopitem_{difficulty}.bin"))
        run(f"shop({difficulty}).items -> item",
            ((s.name, v) for s in doc.sections if s.kind in ("W", "I") for v in s.items if isinstance(v, str)),
            iids.__contains__)
    return results


def main(argv: Optional[list[str]] = None) -> int:
    import argparse
    parser = argparse.ArgumentParser(description="Check the content reference graph against a vanilla disc.")
    parser.add_argument("files", type=Path, help="an extracted Path of Radiance files/ directory")
    args = parser.parse_args(argv)
    for problem in validate_graph():
        print("graph:", problem)
    for result in check_vanilla(args.files):
        print(result.line())
    print("allocated kinds:", ", ".join(allocated_kinds()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
