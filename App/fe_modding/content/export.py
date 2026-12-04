"""Make a content pack from a project: follow the chosen records' references and keep what differs from vanilla.

The author picks **roots** (``("item", "IID_FLUX")``...). :func:`export` walks their references
(:mod:`.graph`) and compares each thing it reaches with the vanilla disc (the project's file layer knows it):

- a record vanilla lacks becomes an ``*.add`` (an item is a ``copy_of`` the vanilla item it shares most fields
  with, plus the fields that differ);
- a vanilla record the project changed becomes a ``*.patch`` of the changed fields, with the vanilla values as
  ``expect``;
- an unchanged vanilla record is only a reference (every target has it);
- an item icon whose picture is not vanilla's becomes ``icon.add`` with the cell as a PNG, and the item names
  ``@icon:<key>``;
- a file the project added or changed goes in whole (``add``, or ``replace`` with the vanilla hash).

What the walker cannot carry (a record kind without an operation yet, a key with no text) is listed in
:attr:`ExportResult.left_out`, never guessed.
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from PIL import Image

from ..formats import (anim_registry, battle_weapons, effect_registry, fe8data, fe9_portraits, icons, item_rules,
                       lz10, message, pak, shop, supports, zdbx)
from ..game_files import files_of
from ..games import Game
from ..game_profile import logical_rel_of
from . import allocations as A
from . import ops as O
from . import ops_battle
from . import ops_records as R
from .pack import Pack, PackError, PackFile, sha1

ITEM_TEXT_FIELDS = ("miid", "help_key")
ITEM_EFFECT_FIELDS = ("effect", "weapon_effect")


def item_fields(entry: fe8data.ItemEntry) -> dict[str, Any]:
    """An item's fields under the names ``item.add`` / ``item.patch`` take (``patch_item_field``'s)."""
    out: dict[str, Any] = {}
    for name in ("miid", "help_key", "weapon_type", "attack_type", "rank", "effect", "weapon_effect", "cost",
                 "uses", "might", "hit", "weight", "crit", "min_range", "max_range", "icon", "weapon_exp",
                 "trail_color"):
        out[name] = getattr(entry, name)
    out["properties"] = [t for t in entry.properties if t]
    out["categories"] = [t for t in entry.categories if t]
    for i, value in enumerate(entry.stat_bonus):
        out[f"stat_bonus{i}"] = value
    for i, value in enumerate(entry.growth_bonus):
        out[f"growth_bonus{i}"] = value
    return out


def _same(name: str, a: Any, b: Any) -> bool:
    return O._normal(name, a) == O._normal(name, b)


def _diff(fields: dict[str, Any], base: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in fields.items() if not _same(k, v, base.get(k))}


def _manifest_value(value: Any) -> Any:
    return "" if value is None else value


@dataclass
class ExportResult:
    pack: Pack
    included: list[str] = field(default_factory=list)  # what the pack adds or changes
    referenced: list[str] = field(default_factory=list)  # vanilla things it only names
    left_out: list[tuple[str, str]] = field(default_factory=list)  # (thing, why)

    def summary(self) -> str:
        lines = [f"{self.pack.id}: {len(self.pack.ops)} operations, {len(self.pack.files)} files"]
        lines += [f"  + {x}" for x in self.included]
        lines += [f"  = {x} (vanilla)" for x in self.referenced]
        lines += [f"  ! {x}: {why}" for x, why in self.left_out]
        return "\n".join(lines)


class _Side:
    """The project's or the vanilla disc's copy of the shared files."""

    def __init__(self, read: Callable[[str], Optional[bytes]], game_rel: str, mess_rel: str):
        self.read = read
        data = read(game_rel)
        if data is None:
            raise PackError(f"{game_rel} is missing.")
        self.game_data = data
        self.fe8 = fe8data.read_fe8data(data)
        self.items = {i.iid: i for i in self.fe8.items if i.iid}
        self.rules = item_rules.read_item_rules(data)
        registry = read(O.EFFECT_REGISTRY)
        self.effects = {} if registry is None else {r.eid_name: r for r in
                                                    effect_registry.read_effect_registry(registry)}
        mess = read(mess_rel)
        self.texts = {} if mess is None else {O._shown(m.speaker): m.text
                                             for m in message.read_messages(io.BytesIO(mess))}
        sheet = read(A.ICON_TPL)
        self.icons = icons.read_icon_images(sheet) if sheet is not None else None


class Exporter:
    def __init__(self, project, pack: Pack):
        self.project = project
        self.files = files_of(project)
        game_rel, mess_rel = logical_rel_of(project, "game_data"), logical_rel_of(project, "common_mess")
        self.here = _Side(self.files.read_or_none, game_rel, mess_rel)
        self.vanilla = _Side(self.files.vanilla, game_rel, mess_rel)
        self.result = ExportResult(pack)
        self.seen: set[tuple[str, str]] = set()
        self.icon_ops: dict[tuple[str, int], str] = {}  # (sheet, number) -> key, for records sharing an icon
        self.texts: list[dict[str, Any]] = []
        self.allocating: list[dict[str, Any]] = []
        self.effects: list[dict[str, Any]] = []
        self.records: list[dict[str, Any]] = []
        self.battle: list[dict[str, Any]] = []
        self.faces: list[dict[str, Any]] = []
        self._archives: dict[tuple[str, bool], dict[str, bytes]] = {}
        self.recipes: list[dict[str, Any]] = []
        self._rd_disc = None  # reader of the store's Radiant Dawn disc, found on first use (False: none)

    # -- walking -------------------------------------------------------------------------------------------------
    def visit(self, kind: str, name: str) -> None:
        if not name or (kind, name) in self.seen:
            return
        self.seen.add((kind, name))
        handler = getattr(self, f"_{kind}", None)
        if handler is None:
            self.result.left_out.append((f"{kind} {name}", "this kind cannot be exported yet"))
            return
        handler(name)

    def _item(self, iid: str) -> None:
        entry = self.here.items.get(iid)
        if entry is None:
            self.result.left_out.append((f"item {iid}", "not an item of this project"))
            return
        fields = item_fields(entry)
        for name in ITEM_TEXT_FIELDS:
            if fields[name]:
                self.visit("message", fields[name])
        for name in ITEM_EFFECT_FIELDS:
            if fields[name]:
                self.visit("effect", fields[name])
        self._battle(iid)
        icon_ref = self._icon(iid, entry.icon)
        if icon_ref is not None:
            fields["icon"] = icon_ref
        rule = self.here.rules.get(iid)
        vanilla = self.vanilla.items.get(iid)
        if vanilla is None:
            base_iid, base = self._closest(fields)
            op = {"kind": "item.add", "id": iid, "copy_of": base_iid,
                  "fields": {k: _manifest_value(v) for k, v in _diff(fields, base).items()}}
            if rule is not None:
                op["rule"] = {"mode": rule.mode, "pids": list(rule.pids), "jids": list(rule.jids),
                              "sids": list(rule.sids)}
            self.records.append(op)
            self.result.included.append(f"item {iid} (new, like {base_iid})")
            return
        base = item_fields(vanilla)
        changed = _diff(fields, base)
        if rule is not None and rule != self.vanilla.rules.get(iid):
            self.result.left_out.append((f"item rule {iid}", "rules on vanilla items are not exported yet"))
        if not changed:
            self.result.referenced.append(f"item {iid}")
            return
        self.records.append({"kind": "item.patch", "id": iid,
                             "fields": {k: _manifest_value(v) for k, v in changed.items()},
                             "expect": {k: _manifest_value(base[k]) for k in changed}})
        self.result.included.append(f"item {iid} ({', '.join(changed)} changed)")

    # -- battle tables and cameras ---------------------------------------------------------------------------------
    def _archive(self, archive: str, vanilla: bool) -> dict[str, bytes]:
        key = (archive, vanilla)
        if key not in self._archives:
            data = (self.files.vanilla if vanilla else self.files.read_or_none)(f"files/{archive}")
            if data is None:
                self._archives[key] = {}
            else:
                unpacked = lz10.decompress(data)
                self._archives[key] = {e.name.casefold(): pak.read_pak_file_content(unpacked, e)
                                       for e in pak.read_pak_entries(unpacked)}
        return self._archives[key]

    def _entry(self, archive: str, entry: str, add: Callable[[str], dict[str, Any]]) -> bool:
        """Export one archive entry: ``add(text)`` makes the op for a new one. Returns whether it exists here."""
        here = self._archive(archive, False).get(entry.casefold())
        if here is None:
            return False
        there = self._archive(archive, True).get(entry.casefold())
        if there == here:
            self.result.referenced.append(f"{archive}:{entry}")
        elif there is None:
            self.battle.append(add(here.decode("shift_jis")))
            self.result.included.append(f"{archive}:{entry}")
        else:
            self.battle.append({"kind": "archive.entry", "archive": archive, "entry": entry, "mode": "replace",
                                "text": here.decode("shift_jis"), "base_sha1": sha1(there)})
            self.result.included.append(f"{archive}:{entry} (replaces vanilla)")
        return True

    def _battle(self, iid: str) -> None:
        name = icons.weapon_model_name(iid)
        if name is None:
            return
        table: list[battle_weapons.WeaponTable] = []

        def weapon_op(text: str) -> dict[str, Any]:
            parsed = battle_weapons.read_weapon(text)
            table.append(parsed)
            op = {"kind": "battle_weapon.add", "item": iid, "weapon_kind": parsed.kind, "missile": parsed.missile}
            op.update({k: v for k, v in (("effectId", parsed.effect_id), ("damageEffId", parsed.damage_effect_id),
                                         ("model", parsed.model if parsed.model_folder else None)) if v})
            rebuilt = battle_weapons.read_weapon(ops_battle.BattleWeaponAdd(op, 0).text())
            if parsed.show != 1 or ops_battle._weapon_key(rebuilt) != ops_battle._weapon_key(parsed):
                return {"kind": "archive.entry", "archive": ops_battle.ZDBX, "entry": f"xwp/{name}.dbx",
                        "mode": "add", "text": text}
            return op

        if not self._entry(ops_battle.ZDBX, f"xwp/{name}.dbx", weapon_op):
            return
        text = self._archive(ops_battle.ZDBX, False)[f"xwp/{name}.dbx".casefold()].decode("shift_jis")
        try:
            weapon = battle_weapons.read_weapon(text)
        except Exception:  # noqa: BLE001 - a table the reader refuses is carried as text above
            return
        for eid in (weapon.effect_id, weapon.damage_effect_id):
            if eid:
                self.visit("effect", eid)
        if weapon.model_folder:
            for rel in self.files.glob(f"files/{weapon.model_folder}", recursive=True):
                self.visit("file", rel.removeprefix("files/"))
        if weapon.kind == 4:  # magic: the two spell cameras
            for stage in ("at0", "at1"):
                self._entry(ops_battle.MAGIC_CAMERAS, f"{name}_{stage}.dbx",
                            lambda text, stage=stage: {"kind": "camera.add", "item": iid, "stage": stage,
                                                       "text": text})

    # -- characters, classes, skills ---------------------------------------------------------------------------------
    def _record(self, table: str, name: str, visit_links: bool = True) -> Optional[dict[str, Any]]:
        rk = R.KINDS[table]
        here_index = R.record_index(rk, self.here.game_data, name)
        if here_index is None:
            self.result.left_out.append((f"{table} {name}", f"not a {table} of this project"))
            return None
        fields = R.record_fields(rk, self.here.game_data, here_index)
        if visit_links:
            for field_name, (_offset, target) in rk.label_fields.items():
                if target and fields.get(field_name):
                    self.visit(target, fields[field_name])
        return fields

    def _vanilla_fields(self, table: str, name: str) -> Optional[dict[str, Any]]:
        rk = R.KINDS[table]
        index = R.record_index(rk, self.vanilla.game_data, name)
        if index is None:
            return None
        fields = R.record_fields(rk, self.vanilla.game_data, index)
        return fields

    def _add_or_patch(self, table: str, name: str, fields: dict[str, Any]) -> None:
        vanilla = self._vanilla_fields(table, name)
        if vanilla is None:
            rk = R.KINDS[table]
            best = None
            for entry in R._entries(rk, self.vanilla.fe8):
                candidate = getattr(entry, rk.id_attr)
                if not candidate:
                    continue
                base = self._vanilla_fields(table, candidate)
                score = sum(R._normal(k, v) == R._normal(k, base.get(k)) for k, v in fields.items())
                if best is None or score > best[0]:
                    best = (score, candidate, base)
            _score, base_id, base = best
            changed = {k: v for k, v in fields.items() if R._normal(k, v) != R._normal(k, base.get(k))}
            self.records.append({"kind": f"{table}.add", "id": name, "copy_of": base_id,
                                 "fields": {k: _manifest_value(v) for k, v in changed.items()}})
            self.result.included.append(f"{table} {name} (new, like {base_id})")
            return
        changed = {k: v for k, v in fields.items() if R._normal(k, v) != R._normal(k, vanilla.get(k))}
        if not changed:
            self.result.referenced.append(f"{table} {name}")
            return
        self.records.append({"kind": f"{table}.patch", "id": name,
                             "fields": {k: _manifest_value(v) for k, v in changed.items()},
                             "expect": {k: _manifest_value(vanilla.get(k)) for k in changed}})
        self.result.included.append(f"{table} {name} ({', '.join(changed)} changed)")

    def _character(self, pid: str) -> None:
        fields = self._record("character", pid)
        if fields is None:
            return
        self._add_or_patch("character", pid, fields)
        for aid in (fields.get("aid_unpromoted"), fields.get("aid_promoted")):
            if aid:
                self.visit("job_line", aid)
        if fields.get("jid"):
            self.visit("job_line", f"{fields['jid']}+{pid}")
        self._supports(pid)

    def _class(self, jid: str) -> None:
        fields = self._record("class", jid)
        if fields is None:
            return
        self._add_or_patch("class", jid, fields)
        self.visit("job_line", jid)

    def _skill(self, sid: str) -> None:
        fields = self._record("skill", sid)
        if fields is None:
            return
        icon = fields.get("param0") or 0
        ref = self._picture("skill", icon, sid.removeprefix("SID_"))
        if ref is not None:
            fields["param0"] = ref
        vanilla = self._vanilla_fields("skill", sid)
        if vanilla is None:
            self.result.left_out.append((f"skill {sid}", "new skills cannot be added (the table is fixed)"))
            return
        self._add_or_patch("skill", sid, fields)

    def _supports(self, pid: str) -> None:
        def pairs(data):
            out = {}
            for lst in supports.read_support_lists(data):
                for slot in lst.slots:
                    if not slot.empty and pid in (lst.owner, slot.partner):
                        out[(lst.owner, slot.partner)] = (slot.c, slot.b, slot.a)
            return out
        here, there = pairs(self.here.game_data), pairs(self.vanilla.game_data)
        for (a, b), (c, bb, aa) in sorted(here.items()):
            pair = "+".join(sorted((a, b)))
            if there.get((a, b)) == (c, bb, aa) or ("support", pair) in self.seen:
                continue
            self.seen.add(("support", pair))
            self.records.append({"kind": "support.pair", "pid_a": a, "pid_b": b, "c": c, "b": bb, "a": aa})
            self.result.included.append(f"support {a} + {b}")
        bonds = lambda data: {(x.pid1, x.pid2): (x.kind, x.value) for x in supports.read_bonds(data)
                              if pid in (x.pid1, x.pid2)}
        for (a, b), (kind, value) in sorted(bonds(self.here.game_data).items()):
            if bonds(self.vanilla.game_data).get((a, b)) != (kind, value) and ("bond", f"{a}+{b}") not in self.seen:
                self.seen.add(("bond", f"{a}+{b}"))
                self.records.append({"kind": "bond.add", "pid1": a, "pid2": b, "bond_kind": kind, "value": value})
                self.result.included.append(f"bond {a} + {b}")

    # -- portraits, map models, battle models --------------------------------------------------------------------------
    def _face(self, fid: str) -> None:
        def table(read):
            data = read(R.FACE_TABLE)
            return {} if data is None else fe9_portraits.read_face_table(data)
        here, there = table(self.files.read_or_none), table(self.files.vanilla)
        record = here.get(fid)
        if record is None:
            self.result.left_out.append((f"face {fid}", "not in this project's face table"))
            return
        self.visit("message", record.name_id)
        self.visit("file", f"Face/{record.filename}" if "." in record.filename else f"Face/{record.filename}.cms")
        large = fe9_portraits.large_face_id(fid)
        if large != fid and large in here:
            self.visit("face", large)
        if there.get(fid) == record:
            self.result.referenced.append(f"face {fid}")
        elif fid in there:
            self.result.left_out.append((f"face {fid}", "changed vanilla face records are not exported"))
        else:
            self.faces.append({"kind": "face.add", "fid": fid, **R.face_spec(record)})
            self.result.included.append(f"face {fid}")

    def _map_anim(self, base: str) -> None:
        def records(read):
            data = read(R.ANIM_REGISTRY)
            return {} if data is None else {r.aid_name: r for r in anim_registry.read_anim_registry(data)}
        here, there = records(self.files.read_or_none), records(self.files.vanilla)
        mine = [r for r in here.values() if r.base_aid == base]
        if not mine:
            self.result.left_out.append((f"map model {base}", "no FE8Anim record uses this name"))
            return
        for record in mine:
            for rel in self.files.glob(f"files/ymu/{record.class_folder}", recursive=True):
                self.visit("file", rel.removeprefix("files/"))
            old = there.get(record.aid_name)
            if old is not None and R.anim_spec(old) == R.anim_spec(record):
                self.result.referenced.append(f"map model {record.aid_name}")
            elif old is not None:
                self.result.left_out.append((f"map model {record.aid_name}", "changed vanilla records are not exported"))
            else:
                self.faces.append({"kind": "map_anim.add", "aid": record.aid_name, **R.anim_spec(record)})
                self.result.included.append(f"map model {record.aid_name}")

    def _job_line(self, key: str) -> None:
        def models(vanilla):
            entry = self._archive(ops_battle.ZDBX, vanilla).get(R.JOB_LIST.casefold())
            return {} if entry is None else zdbx.job_list_models(entry.decode("shift_jis"))
        here, there = models(False), models(True)
        code = here.get(key)
        if code is None:
            return
        for entry in (f"zu/{code}.dbx", f"zu/{code}_prm.dbx"):
            self._entry(ops_battle.ZDBX, entry, lambda text, entry=entry: {
                "kind": "archive.entry", "archive": ops_battle.ZDBX, "entry": entry, "mode": "add", "text": text})
        for rel in self.files.glob(f"files/zu/{code}", recursive=True):
            self.visit("file", rel.removeprefix("files/"))
        if there.get(key) == code:
            self.result.referenced.append(f"battle model line {key}")
            return
        op: dict[str, Any] = {"kind": "job_line.set", "code": code}
        if "+" in key:
            op["jid"], op["pid"] = key.split("+", 1)
        elif key.startswith("JID_"):
            op["jid"] = key
        else:
            op["aid"] = key
        if key in there:
            op["expect"] = there[key]
        self.battle.append(op)
        self.result.included.append(f"battle model line {key} -> {code}")

    def _shops(self) -> None:
        items = {name for kind, name in self.seen if kind == "item"}
        for difficulty, rel in R.SHOP_FILES.items():
            here, there = self.files.read_or_none(rel), self.files.vanilla(rel)
            if here is None:
                continue
            vanilla_sections = {} if there is None else {s.name: s for s in shop.parse_shop(there).sections}
            for section in shop.parse_shop(here).sections:
                kind, chapter = shop.parse_section_name(section.name)
                if kind not in ("W", "I") or not isinstance(chapter, int):
                    continue
                old = vanilla_sections.get(section.name)
                listed = set() if old is None else {v for v in old.items if isinstance(v, str)}
                new = [v for v in section.items if isinstance(v, str) and v in items and v not in listed]
                if new:
                    self.battle.append({"kind": "shop.add_items", "difficulty": difficulty, "shop": kind,
                                        "chapter": chapter, "items": new})
                    self.result.included.append(f"shop {section.name} ({difficulty}): {', '.join(new)}")

    def _closest(self, fields: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        best = None
        for entry in self.vanilla.fe8.items:
            if not entry.iid or entry.iid in self.vanilla.rules:
                continue
            base = item_fields(entry)
            score = (sum(_same(k, v, base[k]) for k, v in fields.items()), base["weapon_type"] == fields["weapon_type"],
                     -entry.index)
            if best is None or score > best[0]:
                best = (score, entry.iid, base)
        if best is None:
            raise PackError("The vanilla disc has no items to copy from.")
        return best[1], best[2]

    def _icon(self, iid: str, number: int) -> Optional[str]:
        """``@icon:<key>`` when the item's icon picture is not vanilla's at that number, else None."""
        return self._picture("item", number, iid.removeprefix("IID_"))

    def _picture(self, sheet_name: str, number: int, name: str) -> Optional[str]:
        if self.here.icons is None or not number and sheet_name == "skill":
            return None
        sheet = A.SHEETS[sheet_name]
        here = icons.cell_image(self.here.icons, sheet.image, sheet.to_cell(number), sheet.size)
        there = None if self.vanilla.icons is None else icons.cell_image(self.vanilla.icons, sheet.image,
                                                                         sheet.to_cell(number), sheet.size)
        if here is None or (there is not None and A.same_picture(here, there)):
            return None
        if (sheet_name, number) not in self.icon_ops:
            key = re.sub(r"[^a-z0-9_]", "_", name.lower())
            if sheet_name == "skill":
                key = f"skill_{key}"
            asset = f"icons/{key}.png"
            out = io.BytesIO()
            here.save(out, "PNG")
            self.result.pack.blobs[f"assets/{asset}"] = out.getvalue()
            self.allocating.append({"kind": "icon.add", "key": key, "image": asset, "sheet": sheet_name})
            self.icon_ops[(sheet_name, number)] = key
            self.result.included.append(f"{sheet_name} icon {number} as @icon:{key}")
        return f"@icon:{self.icon_ops[(sheet_name, number)]}"

    def _message(self, key: str) -> None:
        text = self.here.texts.get(key)
        if text is None:
            self.result.left_out.append((f"message {key}", "the project has no text for it"))
            return
        vanilla = self.vanilla.texts.get(key)
        if vanilla == text:
            self.result.referenced.append(f"message {key}")
        elif vanilla is None:
            self.texts.append({"kind": "text.add", "key": key, "text": text})
            self.result.included.append(f"message {key}")
        else:
            self.texts.append({"kind": "text.patch", "key": key, "text": text, "expect": vanilla})
            self.result.included.append(f"message {key} (changed)")

    def _effect(self, name: str) -> None:
        record = self.here.effects.get(name)
        self.visit("file", f"yme/{name}.cmp")
        if record is None:
            self.result.left_out.append((f"effect {name}", "not in this project's effect registry"))
            return
        if record.next_in_chain:
            self.visit("effect", record.next_in_chain)
        vanilla = self.vanilla.effects.get(name)
        if vanilla is not None:
            if (vanilla.flags, vanilla.next_in_chain) == (record.flags, record.next_in_chain):
                self.result.referenced.append(f"effect {name}")
            else:
                self.result.left_out.append((f"effect {name}", "changed flags on a vanilla effect are not exported"))
            return
        like = next((r.eid_name for r in self.vanilla.effects.values() if r.flags == record.flags), None)
        op: dict[str, Any] = {"kind": "effect.register", "name": name}
        op.update({"flags_like": like} if like else {"flags": record.flags})
        if record.next_in_chain:
            op["next"] = record.next_in_chain
        self.effects.append(op)
        self.result.included.append(f"effect {name}")

    def _file(self, path: str) -> None:
        rel = f"files/{path}"
        here = self.files.read_or_none(rel)
        if here is None:
            return
        vanilla = self.files.vanilla(rel)
        if vanilla == here:
            self.result.referenced.append(f"file {path}")
            return
        canonical = self.files.rel(rel).removeprefix("files/")
        if vanilla is None and self._as_recipe(canonical, here):
            return
        self.result.pack.files.append(PackFile(canonical, "add" if vanilla is None else "replace", sha1(here),
                                               None if vanilla is None else sha1(vanilla)))
        self.result.pack.blobs[f"files/{canonical}"] = here
        self.result.included.append(f"file {canonical}" + ("" if vanilla is None else " (replaces vanilla)"))

    def _as_recipe(self, path: str, data: bytes) -> bool:
        """A file that is a Radiant Dawn effect ported as it is becomes ``effect.port_rd`` (the installer rebuilds
        it from its own RD disc), so the pack does not carry the disc's bytes."""
        if not path.startswith("yme/") or not path.endswith(".cmp"):
            return False
        from . import recipes
        try:
            from ..formats import effect_port
        except ImportError:
            return False
        if self._rd_disc is None:
            self._rd_disc = recipes.disc_sources().get("rd") or False
        if not self._rd_disc:
            return False
        source = self._rd_disc(path)
        if source is None:
            return False
        name = path.rsplit("/", 1)[-1].rsplit(".", 1)[0]
        try:
            ported = effect_port.port_fe10_effect_pack(source, name).data
        except Exception:  # noqa: BLE001 - any failure: carry the file instead
            return False
        if ported != data:
            return False
        self.recipes.append({"kind": "effect.port_rd", "source": f"rd:{path}", "path": path})
        self.result.included.append(f"file {path} (rebuilt from the Radiant Dawn disc)")
        return True

    def finish(self) -> ExportResult:
        self._shops()
        # texts, effects, faces and map models before the records that name them; allocations run first anyway
        self.result.pack.ops = (self.allocating + self.recipes + self.texts + self.effects + self.faces + self.records
                                + self.battle)
        return self.result


def export(project, roots: list[tuple[str, str]], pack_id: str, *, title: str = "", version: str = "1.0") -> ExportResult:
    """A pack holding ``roots`` and everything they need that vanilla lacks."""
    if project.game is Game.RADIANT_DAWN:
        from .export_rd import RdExporter
        exporter = RdExporter(project, Pack(pack_id, version, "rd", title))
    else:
        exporter = Exporter(project, Pack(pack_id, version, "por", title))
    for kind, name in roots:
        exporter.visit(kind, name)
    return exporter.finish()
