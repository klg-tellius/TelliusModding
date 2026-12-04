"""Phase 4 operations on the battle engine's archives: ``zdbx.cmp`` and the ``xcam/*/cam.cmp`` script packs, both
LZ10-compressed pak archives of named text entries.

- ``battle_weapon.add``: ``xwp/<NAME>.dbx`` for an item (``NAME`` is the item ID without ``IID_``, so a renamed
  item takes its table with it).
- ``camera.add``: a magic camera script ``<NAME>_at0`` / ``<NAME>_at1`` in ``xcam/magic/cam.cmp``.
- ``archive.entry``: any other entry, whole (battle-model tables ``zu/<code>.dbx``, scenery ``zbg/...``), ``add`` or
  ``replace`` like a ``[[file]]``.
"""

from __future__ import annotations

import io
from typing import Any

from ..formats import battle_weapons, dbx, lz10, pak
from . import ops as O
from .pack import PackError, sha1

MAGIC_CAMERAS = "xcam/magic/cam.cmp"
ZDBX = "zdbx.cmp"


def read_archive(state: O.State, archive: str) -> list[tuple[str, bytes, int]]:
    data = state.read(f"files/{archive}")
    if data is None:
        raise PackError(f"The project has no {archive}.")
    unpacked = lz10.decompress(data)
    return [(e.name, pak.read_pak_file_content(unpacked, e), e.reserved) for e in pak.read_pak_entries(unpacked)]


def write_archive(state: O.State, archive: str, entries: list[tuple[str, bytes, int]]) -> None:
    packed = pak.pack_pak([(name, data) for name, data, _ in entries], [reserved for _, _, reserved in entries])
    state.write(f"files/{archive}", lz10.compress(packed))


def find_entry(entries, name: str):
    return next((e for e in entries if e[0].casefold() == name.casefold()), None)


def put_entry(state: O.State, archive: str, name: str, data: bytes) -> dict[str, Any]:
    entries = read_archive(state, archive)
    old = find_entry(entries, name)
    if old is None:
        entries.append((name, data, 0))
    else:
        entries = [(n, data if n == old[0] else d, r) for n, d, r in entries]
    write_archive(state, archive, entries)
    return {"action": "added"} if old is None else {"action": "replaced", "before_sha1": sha1(old[1])}


def drop_entry(state: O.State, archive: str, name: str, undo: dict[str, Any]) -> None:
    """Undo :func:`put_entry`: an added entry goes; a replaced one needs the whole archive back."""
    if undo.get("action") != "added":
        raise PackError("the entry it replaced can only come back with the whole archive")
    entries = read_archive(state, archive)
    old = find_entry(entries, name)
    write_archive(state, archive, [e for e in entries if e is not old])


def _text(data: bytes) -> str:
    return data.decode("shift_jis")


class ArchiveEntry(O.Op):
    """``archive.entry``: ``entry`` of ``archive`` (a path under ``files/``) with ``text`` (Shift-JIS) or the bytes
    of asset ``data``. ``mode`` is ``add`` (must not exist) or ``replace`` (``base_sha1`` of the entry it replaces)."""

    kind, target_kind = "archive.entry", "archive_entry"

    @property
    def target(self) -> str:
        return f"{self._require('archive')}:{self._require('entry')}"

    def data(self) -> bytes:
        if "text" in self.spec:
            return str(self.spec["text"]).encode("shift_jis")
        if self.pack is None:
            raise PackError("archive.entry needs the pack's assets.")
        return self.pack.asset(self._require("data"))

    def check(self, state: O.State) -> O.Outcome:
        try:
            data, entries = self.data(), read_archive(state, self._require("archive"))
        except (PackError, UnicodeError) as exc:
            return O.Outcome(O.ERROR, str(exc))
        old = find_entry(entries, self._require("entry"))
        if old is not None and old[1] == data:
            return O.Outcome(O.SKIP, "already there")
        if self.spec.get("mode", "add") == "add":
            return O.Outcome(O.ADD) if old is None else O.Outcome(O.CONFLICT, f"{self.target} already exists")
        if old is None:
            return O.Outcome(O.ERROR, f"there is no {self.target} to replace")
        if sha1(old[1]) != self.spec.get("base_sha1"):
            return O.Outcome(O.CONFLICT, f"{self.target} is not the entry the pack replaces")
        return O.Outcome(O.CHANGE)

    def apply(self, state: O.State, *, overwrite: bool = False) -> dict[str, Any]:
        return put_entry(state, self.spec["archive"], self.spec["entry"], self.data())

    def revert(self, state: O.State, undo: dict[str, Any]) -> None:
        drop_entry(state, self.spec["archive"], self.spec["entry"], undo)


def weapon_name(iid: str) -> str:
    if not iid.startswith("IID_") or len(iid) <= 4:
        raise PackError(f"{iid} is not an item ID.")
    return iid[4:]


def _weapon_key(table: battle_weapons.WeaponTable) -> tuple:
    return (table.kind, table.missile, table.effect_id, table.damage_effect_id, table.model_folder and table.model)


class BattleWeaponAdd(O.Op):
    """``battle_weapon.add``: the battle table of item ``item`` (``kind``, ``missile``, optional ``effectId``,
    ``damageEffId`` and ``model``, a ``.cmp`` under ``files/xwp/<NAME>/``)."""

    kind, target_kind = "battle_weapon.add", "battle_weapon"

    @property
    def target(self) -> str:
        return f"xwp/{weapon_name(self._require('item'))}.dbx"

    def text(self) -> str:
        return battle_weapons.new_weapon_dbx(
            weapon_name(self._require("item")), kind=int(self._require("weapon_kind")),
            missile=int(self.spec.get("missile", 0)), model=self.spec.get("model") or None,
            effect_id=self.spec.get("effectId") or None, damage_effect_id=self.spec.get("damageEffId") or None)

    def check(self, state: O.State) -> O.Outcome:
        try:
            wanted = battle_weapons.read_weapon(self.text())
            old = find_entry(read_archive(state, ZDBX), self.target)
        except (PackError, dbx.DbxError) as exc:
            return O.Outcome(O.ERROR, str(exc))
        if old is None:
            return O.Outcome(O.ADD)
        try:
            same = _weapon_key(battle_weapons.read_weapon(_text(old[1]))) == _weapon_key(wanted)
        except (dbx.DbxError, UnicodeError):
            same = False
        return O.Outcome(O.SKIP, "already there") if same else O.Outcome(O.CONFLICT, f"{self.target} differs")

    def apply(self, state: O.State, *, overwrite: bool = False) -> dict[str, Any]:
        return put_entry(state, ZDBX, self.target, self.text().encode("shift_jis"))

    def revert(self, state: O.State, undo: dict[str, Any]) -> None:
        drop_entry(state, ZDBX, self.target, undo)

    def references(self) -> list[tuple[str, str]]:
        return [("effect", self.spec[k]) for k in ("effectId", "damageEffId") if self.spec.get(k)] + [
            ("item", self.spec["item"])]



def _rename_script(text: str, name: str) -> str:
    doc = dbx.parse(text)
    block = doc.find("CameraAnime")
    if block is None:
        raise PackError("A camera script has one CameraAnime block.")
    field = next((f for f in block.fields if f.key == "name"), None)
    if field is None:
        doc.add_field(block, "name", name)
    else:
        doc.set_value(field, name)
    return doc.text


class CameraAdd(O.Op):
    """``camera.add``: magic camera ``<NAME>_<stage>`` (``stage`` ``at0``: the spell leaves; ``at1``: it hits) for
    item ``item``, with the script ``text``; its ``name`` field is set to the entry name."""

    kind, target_kind = "camera.add", "camera"

    @property
    def target(self) -> str:
        stage = self._require("stage")
        if stage not in ("at0", "at1"):
            raise PackError(f"A magic camera stage is at0 or at1, not {stage!r}.")
        return f"{weapon_name(self._require('item'))}_{stage}"

    def text(self) -> str:
        return _rename_script(str(self._require("text")), self.target)

    def check(self, state: O.State) -> O.Outcome:
        try:
            text = self.text()
            old = find_entry(read_archive(state, MAGIC_CAMERAS), f"{self.target}.dbx")
        except (PackError, dbx.DbxError) as exc:
            return O.Outcome(O.ERROR, str(exc))
        if old is None:
            return O.Outcome(O.ADD)
        return O.Outcome(O.SKIP, "already there") if _text(old[1]) == text else O.Outcome(
            O.CONFLICT, f"{self.target} differs")

    def apply(self, state: O.State, *, overwrite: bool = False) -> dict[str, Any]:
        return put_entry(state, MAGIC_CAMERAS, f"{self.target}.dbx", self.text().encode("shift_jis"))

    def revert(self, state: O.State, undo: dict[str, Any]) -> None:
        drop_entry(state, MAGIC_CAMERAS, f"{self.target}.dbx", undo)


O.register(ArchiveEntry, BattleWeaponAdd, CameraAdd)
