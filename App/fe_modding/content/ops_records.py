"""Phase 4 operations on the remaining Path of Radiance records.

- ``class.add`` / ``class.patch``, ``character.add`` / ``character.patch``: like ``item.add`` / ``item.patch``
  (:mod:`.ops`), with the field names ``fe8data.patch_class_field`` / ``patch_character_field`` take. Label fields
  that point at other records (``promotes_to``, ``jid``, ``sid0``...) may name records the pack adds later, so two
  new classes can promote into each other; every one is checked once the whole pack is in.
- ``skill.patch``: skills cannot be added (``SkillData`` is a fixed 98), only changed; ``param0`` (the icon) may
  be ``@icon:<key>`` from an ``icon.add`` with ``sheet = "skill"``.
- ``face.add``: a ``Face/facedata.bin`` record (the ``.cms`` texture set is a ``[[file]]``).
- ``map_anim.add``: an ``FE8Anim.bin`` record (the ``ymu/<folder>/`` files are ``[[file]]`` entries).
- ``job_line.set``: a ``zdbx/jobList.dbx`` line choosing a battle model by AID, class + character, or class.
- ``support.pair``, ``bond.add``: support thresholds and bonds between two characters.
- ``shop.add_items``: items appended to a chapter's armory (``W``) or vendor (``I``) list.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Callable, Optional

from ..formats import anim_registry, fe8data, fe9_portraits, shop, supports, zdbx
from . import ops as O
from . import ops_battle as B
from .pack import PackError

FACE_TABLE = "files/Face/facedata.bin"
ANIM_REGISTRY = "files/FE8Anim.bin"
JOB_LIST = "zdbx/jobList.dbx"


@dataclass(frozen=True)
class RecordKind:
    table: str
    id_attr: str
    prefix: str
    size: int
    label_fields: dict[str, tuple[int, Optional[str]]]  # name -> (record offset, kind it names)
    fields: Callable[[Any], dict[str, Any]]
    patch: Callable[[bytes, int, str, Any], bytes]


def _numbered(prefix: str, values) -> dict[str, Any]:
    return {f"{prefix}{i}": v for i, v in enumerate(values)}


def _character_fields(entry: fe8data.CharacterEntry) -> dict[str, Any]:
    out = {k: getattr(entry, k) for k in ("mpid", "fid", "jid", "aid_unpromoted", "aid_promoted", "weapon_ranks",
                                          "level", "start_transform_gauge", "biorhythm_phase", "build", "weight",
                                          "roster_order", "biorhythm_pattern")}
    out.update(_numbered("sid", (list(entry.sids) + [None] * 3)[:3]))
    out.update(_numbered("stat_bonus", entry.stat_bonus))
    out.update(_numbered("growth", entry.growth))
    out.update(_numbered("fixed_growth_start", entry.fixed_growth_start))
    return out


def _class_fields(entry: fe8data.ClassEntry) -> dict[str, Any]:
    out = {k: getattr(entry, k) for k in ("mjid", "hybrid_id", "promotes_to", "innate_weapon", "aid", "weapon_ranks",
                                          "movement", "build", "weight", "skill_capacity", "vision", "movement_type")}
    out["categories"] = [t for t in entry.categories if t]
    out.update(_numbered("skill", (list(entry.skills) + [None] * 5)[:5]))
    out.update(_numbered("cap", entry.stat_caps))
    out.update(_numbered("base_stat", entry.base_stats))
    out.update(_numbered("growth", entry.growths))
    out.update(_numbered("growth_modifier", entry.growth_modifiers))
    return out


def _skill_fields(entry: fe8data.SkillEntry) -> dict[str, Any]:
    out = {k: getattr(entry, k) for k in ("japanese_name", "msid", "help_key", "help2_key", "effect")}
    out.update(_numbered("param", entry.params))
    out["restricted_to"] = list(entry.restricted_to)
    out["skill_items"] = list(entry.skill_items)
    return out


KINDS = {
    "character": RecordKind("character", "pid", "PID_", fe8data.CHARACTER_RECORD_SIZE, {
        "mpid": (0x04, "message"), "fid": (0x0C, "face"), "jid": (0x10, "class"), "sid0": (0x1C, "skill"),
        "sid1": (0x20, "skill"), "sid2": (0x24, "skill"), "aid_unpromoted": (0x28, "map_anim"),
        "aid_promoted": (0x2C, "map_anim")}, _character_fields, fe8data.patch_character_field),
    "class": RecordKind("class", "jid", "JID_", fe8data.CLASS_RECORD_SIZE, {
        "mjid": (0x04, "message"), "hybrid_id": (0x08, "message"), "promotes_to": (0x0C, "class"),
        "innate_weapon": (0x10, "item"), **{f"skill{i}": (0x18 + 4 * i, "skill") for i in range(5)},
        "aid": (fe8data.CLASS_AID_OFFSET, "map_anim")}, _class_fields, fe8data.patch_class_field),
    "skill": RecordKind("skill", "sid", "SID_", fe8data.SKILL_RECORD_SIZE, {
        "japanese_name": (0x04, None), "msid": (0x08, "message"), "help_key": (0x0C, "message"),
        "help2_key": (0x10, "message"), "effect": (0x14, "effect")}, _skill_fields, fe8data.patch_skill_field),
}


def _entries(kind: RecordKind, fe8: fe8data.Fe8Data) -> list:
    return {"character": fe8.characters, "class": fe8.classes, "skill": fe8.skills}[kind.table]


def record_index(kind: RecordKind, data: bytes, name: str) -> Optional[int]:
    return next((e.index for e in _entries(kind, fe8data.read_fe8data(data)) if getattr(e, kind.id_attr) == name),
                None)


def record_fields(kind: RecordKind, data: bytes, index: int) -> dict[str, Any]:
    fields = kind.fields(_entries(kind, fe8data.read_fe8data(data))[index])
    if kind.table == "character":
        fields["affinity"] = supports.AFFINITY_KEYS[supports.character_affinity(data, index)]
    return fields


def _normal(name: str, value: Any) -> Any:
    if value == "" or value is None:
        return None
    if name == "categories":
        return sorted(t for t in value if t)
    if isinstance(value, tuple):
        return list(value)
    return value


def patch_record(kind: RecordKind, data: bytes, index: int, fields: dict[str, Any]) -> bytes:
    off = fe8data.table_start(data, kind.table) + index * kind.size
    for name, value in fields.items():
        if isinstance(value, str) and value.startswith("@"):
            raise PackError(f"{name} = {value}: no operation of this pack allocates it.")
        value = None if value == "" else value
        try:
            if name in kind.label_fields:
                data = fe8data._patch_label_field(data, off + kind.label_fields[name][0],
                                                  str(value).strip() if value else None, append=True)
            elif name == "affinity" and kind.table == "character":
                if (value or "none") not in supports.AFFINITY_KEYS:
                    raise ValueError(f"affinity is one of {', '.join(supports.AFFINITY_KEYS)}")
                data = fe8data._patch_label_field(data, off + supports.CHARACTER_AFFINITY_OFFSET,
                                                  None if (value or "none") == "none" else value, append=True)
            else:
                data = kind.patch(data, index, name, value)
        except ValueError as exc:
            raise PackError(f"{kind.table} {name}: {exc}") from exc
    return data


def _references(kind: RecordKind, fields: dict[str, Any]) -> list[tuple[str, str]]:
    return [(kind.label_fields[k][1], v) for k, v in fields.items()
            if k in kind.label_fields and kind.label_fields[k][1] and v]


class RecordAdd(O.Op):
    record_kind = ""

    @property
    def rk(self) -> RecordKind:
        return KINDS[self.record_kind]

    @property
    def target(self) -> str:
        return self._require("id")

    def _build(self, data: bytes, new_id: str) -> tuple[bytes, int]:
        copy_of = self.spec.get("copy_of")
        source = None
        if copy_of:
            source = record_index(self.rk, data, copy_of)
            if source is None:
                raise PackError(f"{self.target}: copy_of {copy_of} is not a {self.rk.table} of this project.")
        data, index = fe8data.add_record(data, self.rk.table, new_id, copy_from=source)
        return patch_record(self.rk, data, index, self.spec.get("fields", {})), index

    def check(self, state: O.State) -> O.Outcome:
        data = state.require(state.game_data_rel)
        try:
            built, probe = self._build(data, f"{self.rk.prefix}_CONTENT_PACK_PROBE")
        except (PackError, ValueError) as exc:
            return O.Outcome(O.ERROR, str(exc))
        index = record_index(self.rk, data, self.target)
        if index is None:
            return O.Outcome(O.ADD)
        if record_fields(self.rk, built, probe) == record_fields(self.rk, data, index):
            return O.Outcome(O.SKIP, "already there")
        return O.Outcome(O.CONFLICT, f"{self.target} exists with other values")

    def apply(self, state: O.State, *, overwrite: bool = False) -> dict[str, Any]:
        data = state.require(state.game_data_rel)
        index = record_index(self.rk, data, self.target)
        if index is None:
            data, index = self._build(data, self.target)
            state.write(state.game_data_rel, data)
            return {"action": "added", "index": index}
        if not overwrite:
            raise PackError(f"{self.target} already exists.")
        before = record_fields(self.rk, data, index)
        built, probe = self._build(data, f"{self.rk.prefix}_CONTENT_PACK_PROBE")
        rows = fe8data.read_table(built, self.rk.table)
        rows[index] = rows[probe]
        data = fe8data.write_table(built, self.rk.table, rows[:probe] + rows[probe + 1:])
        data = fe8data._patch_id(data, self.rk.table, index, self.target)
        state.write(state.game_data_rel, data)
        return {"action": "overwritten", "index": index, "before": before}

    def revert(self, state: O.State, undo: dict[str, Any]) -> None:
        if undo.get("action") != "added":
            raise PackError(f"the {self.rk.table} it replaced can only come back with the whole file")
        data = state.require(state.game_data_rel)
        index = record_index(self.rk, data, self.target)
        if index != len(fe8data.read_table(data, self.rk.table)) - 1:
            raise PackError(f"other {self.rk.table} records were added after it; removing it would renumber them")
        try:
            state.write(state.game_data_rel, fe8data.remove_record(data, self.rk.table, index))
        except ValueError as exc:
            raise PackError(str(exc)) from exc

    def references(self) -> list[tuple[str, str]]:
        refs = _references(self.rk, self.spec.get("fields", {}))
        return refs + ([(self.rk.table, self.spec["copy_of"])] if self.spec.get("copy_of") else [])


class RecordPatch(O.Op):
    record_kind = ""

    @property
    def rk(self) -> RecordKind:
        return KINDS[self.record_kind]

    @property
    def target(self) -> str:
        return self._require("id")

    def check(self, state: O.State) -> O.Outcome:
        data = state.require(state.game_data_rel)
        index = record_index(self.rk, data, self.target)
        if index is None:
            return O.Outcome(O.ERROR, f"{self.target} is not a {self.rk.table} of this project")
        have = record_fields(self.rk, data, index)
        fields, expect = self.spec.get("fields", {}), self.spec.get("expect", {})
        unknown = [k for k in fields if k not in have]
        if unknown:
            return O.Outcome(O.ERROR, f"unknown {self.rk.table} fields {', '.join(unknown)}")
        try:
            wanted = record_fields(self.rk, patch_record(self.rk, data, index, fields), index)
        except PackError as exc:
            return O.Outcome(O.ERROR, str(exc))
        if wanted == have:
            return O.Outcome(O.SKIP, "already there")
        stale = [k for k in fields if k in expect and k in have and _normal(k, have[k]) != _normal(k, expect[k])
                 and _normal(k, have[k]) != _normal(k, wanted[k])]
        if stale:
            return O.Outcome(O.CONFLICT, f"{self.target}: {', '.join(stale)} changed in this project")
        return O.Outcome(O.CHANGE)

    def apply(self, state: O.State, *, overwrite: bool = False) -> dict[str, Any]:
        data = state.require(state.game_data_rel)
        index = record_index(self.rk, data, self.target)
        before = record_fields(self.rk, data, index)
        state.write(state.game_data_rel, patch_record(self.rk, data, index, self.spec.get("fields", {})))
        return {"action": "changed", "before": {k: before.get(k) for k in self.spec.get("fields", {})}}

    def revert(self, state: O.State, undo: dict[str, Any]) -> None:
        data = state.require(state.game_data_rel)
        index = record_index(self.rk, data, self.target)
        state.write(state.game_data_rel, patch_record(self.rk, data, index, undo["before"]))

    def references(self) -> list[tuple[str, str]]:
        return _references(self.rk, self.spec.get("fields", {}))


def _record_ops():
    out = []
    for table in ("class", "character"):
        out.append(type(f"{table.title()}Add", (RecordAdd,), {"kind": f"{table}.add", "target_kind": table,
                                                              "record_kind": table}))
    for table in ("class", "character", "skill"):
        out.append(type(f"{table.title()}Patch", (RecordPatch,), {"kind": f"{table}.patch", "target_kind": table,
                                                                  "record_kind": table}))
    return out


# --- faces -----------------------------------------------------------------------------------------------------

FACE_FIELDS = ("name_id", "filename", "left_eye", "right_eye", "mouth", "flags", "mini_portrait", "default_mouth",
               "depth", "menu_offset")


def face_spec(record: fe9_portraits.FaceRecord) -> dict[str, Any]:
    values = asdict(record)
    return {k: list(values[k]) if isinstance(values[k], tuple) else values[k] for k in FACE_FIELDS}


class FaceAdd(O.Op):
    """``face.add``: face record ``fid`` with the :data:`FACE_FIELDS`."""

    kind, target_kind = "face.add", "face"

    @property
    def target(self) -> str:
        return self._require("fid")

    def record(self) -> fe9_portraits.FaceRecord:
        values = {k: self._require(k) if k in ("name_id", "filename") else self.spec.get(k) for k in FACE_FIELDS}
        for k in ("left_eye", "right_eye", "mouth"):
            values[k] = tuple(values[k] or (-1, -1))
        for k, default in (("flags", 0), ("mini_portrait", 0xFFFF), ("default_mouth", 0), ("depth", 0),
                           ("menu_offset", 0)):
            values[k] = int(values[k] if values[k] is not None else default)
        return fe9_portraits.FaceRecord(self.target, **values)

    def check(self, state: O.State) -> O.Outcome:
        data = state.read(FACE_TABLE)
        if data is None:
            return O.Outcome(O.ERROR, "the project has no Face/facedata.bin")
        try:
            wanted = self.record()
        except (PackError, TypeError, ValueError) as exc:
            return O.Outcome(O.ERROR, str(exc))
        have = fe9_portraits.read_face_table(data).get(self.target)
        if have is None:
            return O.Outcome(O.ADD)
        return O.Outcome(O.SKIP, "already there") if have == wanted else O.Outcome(
            O.CONFLICT, f"{self.target} has other positions or texture")

    def apply(self, state: O.State, *, overwrite: bool = False) -> dict[str, Any]:
        records = list(fe9_portraits.read_face_table(state.require(FACE_TABLE)).values())
        old = next((r for r in records if r.fid == self.target), None)
        if old is not None and not overwrite:
            raise PackError(f"{self.target} already exists.")
        records = [r for r in records if r.fid != self.target] + [self.record()]
        state.write(FACE_TABLE, fe9_portraits.build_face_table(records))
        return {"action": "added"} if old is None else {"action": "overwritten", "before": face_spec(old)}

    def references(self) -> list[tuple[str, str]]:
        filename = str(self.spec.get("filename", ""))
        refs = [("file", f"Face/{filename}" if "." in filename else f"Face/{filename}.cms")] if filename else []
        return refs + ([("message", self.spec["name_id"])] if self.spec.get("name_id") else [])


# --- map animations ------------------------------------------------------------------------------------------------

def anim_spec(record: anim_registry.AnimRecord) -> dict[str, Any]:
    return {"folder": record.class_folder, "weapon_type": record.weapon_type, "blend_weight": record.blend_weight,
            "body_type": record.body_type, "textures": list(record.texture_ids), "mask": record.animation_mask}


class MapAnimAdd(O.Op):
    """``map_anim.add``: ``FE8Anim.bin`` record ``aid`` (the full name, weapon suffix included)."""

    kind, target_kind = "map_anim.add", "map_anim"

    @property
    def target(self) -> str:
        return self._require("aid")

    def record(self) -> anim_registry.AnimRecord:
        textures = tuple(int(t) for t in self._require("textures"))
        if len(textures) != 4:
            raise PackError(f"{self.target}: textures lists one tex_N number per army (4).")
        return anim_registry.AnimRecord(self.target, str(self._require("folder")), int(self._require("weapon_type")),
                                        int(self.spec.get("blend_weight", 20)), int(self.spec.get("body_type", 0)),
                                        textures, int(self._require("mask")))

    def check(self, state: O.State) -> O.Outcome:
        data = state.read(ANIM_REGISTRY)
        if data is None:
            return O.Outcome(O.ERROR, "the project has no FE8Anim.bin")
        try:
            wanted = anim_spec(self.record())
        except (PackError, ValueError, TypeError) as exc:
            return O.Outcome(O.ERROR, str(exc))
        have = next((r for r in anim_registry.read_anim_registry(data) if r.aid_name == self.target), None)
        if have is None:
            return O.Outcome(O.ADD)
        return O.Outcome(O.SKIP, "already there") if anim_spec(have) == wanted else O.Outcome(
            O.CONFLICT, f"{self.target} differs")

    def apply(self, state: O.State, *, overwrite: bool = False) -> dict[str, Any]:
        records = anim_registry.read_anim_registry(state.require(ANIM_REGISTRY))
        old = next((r for r in records if r.aid_name == self.target), None)
        if old is not None and not overwrite:
            raise PackError(f"{self.target} already exists.")
        records = [self.record() if r.aid_name == self.target else r for r in records]
        if old is None:
            records.append(self.record())
        state.write(ANIM_REGISTRY, anim_registry.build_anim_registry(records))
        return {"action": "added"} if old is None else {"action": "overwritten", "before": anim_spec(old)}


# --- battle-model job lines ----------------------------------------------------------------------------------------

class JobLineSet(O.Op):
    """``job_line.set``: ``aid``, or ``jid`` (with ``pid`` for one character), uses battle model ``code``."""

    kind, target_kind = "job_line.set", "job_line"

    @property
    def target(self) -> str:
        if self.spec.get("aid"):
            return self.spec["aid"]
        jid = self._require("jid")
        return f"{jid}+{self.spec['pid']}" if self.spec.get("pid") else jid

    def _text(self, state: O.State) -> str:
        entry = B.find_entry(B.read_archive(state, B.ZDBX), JOB_LIST)
        if entry is None:
            raise PackError(f"zdbx.cmp has no {JOB_LIST}.")
        return entry[1].decode("shift_jis")

    def check(self, state: O.State) -> O.Outcome:
        try:
            models = zdbx.job_list_models(self._text(state))
        except PackError as exc:
            return O.Outcome(O.ERROR, str(exc))
        code = self._require("code")
        if models.get(self.target) == code:
            return O.Outcome(O.SKIP, "already there")
        if self.target in models and not self.spec.get("expect") == models[self.target]:
            return O.Outcome(O.CONFLICT, f"{self.target} already uses model {models[self.target]}")
        return O.Outcome(O.ADD if self.target not in models else O.CHANGE)

    def apply(self, state: O.State, *, overwrite: bool = False) -> dict[str, Any]:
        text = self._text(state)
        before = zdbx.job_list_models(text).get(self.target)
        try:
            text = zdbx.set_job_model(text, self._require("code"), jid=self.spec.get("jid"), pid=self.spec.get("pid"),
                                      aid=self.spec.get("aid"))
        except ValueError as exc:
            raise PackError(str(exc)) from exc
        B.put_entry(state, B.ZDBX, JOB_LIST, text.encode("shift_jis"))
        return {"action": "added" if before is None else "changed", "before": before}

    def revert(self, state: O.State, undo: dict[str, Any]) -> None:
        text = self._text(state)
        if undo.get("before") is None:
            text, _ = zdbx.remove_job_lines(text, key=self.target)
        else:
            text = zdbx.set_job_model(text, undo["before"], jid=self.spec.get("jid"), pid=self.spec.get("pid"),
                                      aid=self.spec.get("aid"))
        B.put_entry(state, B.ZDBX, JOB_LIST, text.encode("shift_jis"))

    def references(self) -> list[tuple[str, str]]:
        return [("archive_entry", f"{B.ZDBX}:zu/{self.spec['code']}.dbx")] if self.spec.get("code") else []


# --- supports and bonds --------------------------------------------------------------------------------------------

class SupportPair(O.Op):
    """``support.pair``: ``pid_a`` and ``pid_b`` can support, with C/B/A thresholds ``c``, ``b``, ``a``."""

    kind, target_kind = "support.pair", "support"

    @property
    def target(self) -> str:
        return f"{self._require('pid_a')}+{self._require('pid_b')}"

    def _thresholds(self) -> tuple[int, int, int]:
        return int(self._require("c")), int(self._require("b")), int(self._require("a"))

    def check(self, state: O.State) -> O.Outcome:
        lists = supports.read_support_lists(state.require(state.game_data_rel))
        owner = next((s for s in lists if s.owner == self.spec["pid_a"]), None)
        slot = None if owner is None else owner.slot_of(self.spec["pid_b"])
        if owner is None or slot < 0:
            return O.Outcome(O.ADD)
        have = owner.slots[slot]
        return O.Outcome(O.SKIP, "already there") if (have.c, have.b, have.a) == self._thresholds() else O.Outcome(
            O.CONFLICT, f"{self.target} has other thresholds")

    def apply(self, state: O.State, *, overwrite: bool = False) -> dict[str, Any]:
        data = state.require(state.game_data_rel)
        lists = supports.read_support_lists(data)
        supports.set_pair(lists, self.spec["pid_a"], self.spec["pid_b"], *self._thresholds())
        try:
            state.write(state.game_data_rel, supports.write_support_lists(data, lists))
        except ValueError as exc:
            raise PackError(str(exc)) from exc
        return {"action": "added"}

    def references(self) -> list[tuple[str, str]]:
        return [("character", self.spec["pid_a"]), ("character", self.spec["pid_b"])]


class BondAdd(O.Op):
    """``bond.add``: a bond (``bond_kind`` 1: Critical bonus when adjacent; 2: cannot be critted) worth ``value``."""

    kind, target_kind = "bond.add", "bond"

    @property
    def target(self) -> str:
        return f"{self._require('pid1')}+{self._require('pid2')}"

    def bond(self) -> supports.Bond:
        return supports.Bond(self.spec["pid1"], self.spec["pid2"], int(self._require("bond_kind")),
                             int(self.spec.get("value", 0)))

    def check(self, state: O.State) -> O.Outcome:
        bonds = supports.read_bonds(state.require(state.game_data_rel))
        have = next((b for b in bonds if (b.pid1, b.pid2) == (self.spec["pid1"], self.spec["pid2"])), None)
        if have is None:
            return O.Outcome(O.ADD)
        return O.Outcome(O.SKIP, "already there") if (have.kind, have.value) == (
            self.bond().kind, self.bond().value) else O.Outcome(O.CONFLICT, f"{self.target} differs")

    def apply(self, state: O.State, *, overwrite: bool = False) -> dict[str, Any]:
        data = state.require(state.game_data_rel)
        bonds = [b for b in supports.read_bonds(data) if (b.pid1, b.pid2) != (self.spec["pid1"], self.spec["pid2"])]
        state.write(state.game_data_rel, supports.write_bonds(data, bonds + [self.bond()]))
        return {"action": "added"}

    def references(self) -> list[tuple[str, str]]:
        return [("character", self.spec["pid1"]), ("character", self.spec["pid2"])]


# --- shops -----------------------------------------------------------------------------------------------------------

SHOP_FILES = {d: f"files/shop/{name}" for d, name in shop.DIFFICULTY_FILES.items()}


class ShopAddItems(O.Op):
    """``shop.add_items``: append ``items`` to chapter ``chapter``'s ``shop`` (``W`` armory, ``I`` vendor) in
    ``difficulty`` (``n``, ``h``, ``m`` or ``all``); items already listed stay where they are."""

    kind, target_kind = "shop.add_items", "shop"

    @property
    def target(self) -> str:
        return shop.section_name(self._require("shop"), int(self._require("chapter")))

    def _files(self) -> list[str]:
        difficulty = self.spec.get("difficulty", "all")
        if difficulty == "all":
            return list(SHOP_FILES.values())
        if difficulty not in SHOP_FILES:
            raise PackError(f"difficulty is n, h, m or all, not {difficulty!r}")
        return [SHOP_FILES[difficulty]]

    def _missing(self, state: O.State) -> dict[str, list[str]]:
        if self._require("shop") not in ("W", "I"):
            raise PackError("shop is W (armory) or I (vendor).")
        out = {}
        for rel in self._files():
            data = state.read(rel)
            if data is None:
                raise PackError(f"The project has no {rel}.")
            section = shop.parse_shop(data).section(self.target)
            have = [] if section is None else [v for v in section.items if isinstance(v, str)]
            missing = [i for i in self._require("items") if i not in have]
            if missing:
                out[rel] = missing
        return out

    def check(self, state: O.State) -> O.Outcome:
        try:
            missing = self._missing(state)
        except PackError as exc:
            return O.Outcome(O.ERROR, str(exc))
        return O.Outcome(O.CHANGE) if missing else O.Outcome(O.SKIP, "already listed")

    def apply(self, state: O.State, *, overwrite: bool = False) -> dict[str, Any]:
        added = {}
        for rel, missing in self._missing(state).items():
            doc = shop.parse_shop(state.require(rel))
            if doc.section(self.target) is None:
                shop.add_chapter(doc, int(self.spec["chapter"]))
            doc.section(self.target).items.extend(missing)
            state.write(rel, shop.build_shop(doc))
            added[rel] = missing
        return {"action": "changed", "added": added}

    def still_ours(self, state: O.State, undo: dict[str, Any]) -> bool:
        for rel, items in undo.get("added", {}).items():
            data = state.read(rel)
            section = None if data is None else shop.parse_shop(data).section(self.target)
            if section is None or any(i not in section.items for i in items):
                return False
        return True

    def revert(self, state: O.State, undo: dict[str, Any]) -> None:
        for rel, items in undo.get("added", {}).items():
            doc = shop.parse_shop(state.require(rel))
            section = doc.section(self.target)
            for item in items:
                section.items.remove(item)
            state.write(rel, shop.build_shop(doc))

    def references(self) -> list[tuple[str, str]]:
        return [("item", i) for i in self.spec.get("items", [])]


O.register(*_record_ops(), FaceAdd, MapAnimAdd, JobLineSet, SupportPair, BondAdd, ShopAddItems)


def exists(state: O.State, kind: str, name: str) -> Optional[bool]:
    """Lookups for the kinds this module adds (None: not one of them)."""
    if kind in KINDS:
        return record_index(KINDS[kind], state.require(state.game_data_rel), name) is not None
    if kind == "face":
        data = state.read(FACE_TABLE)
        return data is not None and name in fe9_portraits.read_face_table(data)
    if kind == "map_anim":
        data = state.read(ANIM_REGISTRY)
        return data is not None and any(r.base_aid == name or r.aid_name == name
                                        for r in anim_registry.read_anim_registry(data))
    if kind == "archive_entry":
        archive, entry = name.split(":", 1)
        return B.find_entry(B.read_archive(state, archive), entry) is not None
    return None



O.LOOKUPS.append(exists)
