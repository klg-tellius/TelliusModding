"""Radiant Dawn operations (``game = "rd"``): the same op kinds as Path of Radiance where RD has the data.

- ``item.add/patch``, ``character.add/patch``, ``class.add/patch``, ``skill.patch``: records of ``FE10Data.cms``
  (LZ10). ``fields`` use :mod:`..formats.fe10data` keys (``might``, ``mpid``, ``growth_HP``...); a list (``skills``,
  ``attributes``, ``effective``, skill ``conditions``) is given whole; an item's ``bonuses`` is its stat-bonus block
  (or empty). A new record always copies one (``copy_of``): Radiant Dawn has no empty record.
- ``effect.register``: an ``FE10Effect.cms`` row cloned from ``flags_like`` (numeric aliases are not copied).
- ``text.add/patch``, ``archive.entry`` and whole files are shared with Path of Radiance.

Kinds RD does not have yet (battle tables, cameras, faces, map models, supports, shops, icons) are refused by name.
"""

from __future__ import annotations

from typing import Any, Optional

from ..formats import fe10_effect_registry as fx
from ..formats import fe10data, lz10
from . import ops as O
from .pack import PackError

EFFECT_DATA = "effect_data"


# --- logical (compressed) files in the state ---------------------------------------------------------------------


def read_logical(state: O.State, name: str) -> Optional[bytes]:
    from ..game_profile import logical_rel_of, profile_of
    data = state.read(logical_rel_of(state.project, name))
    if data is not None and profile_of(state.project).logical(name).compressed:
        data = lz10.decompress(data)
    return data


def require_logical(state: O.State, name: str) -> bytes:
    data = read_logical(state, name)
    if data is None:
        raise PackError(f"The project has no {name.replace('_', ' ')} file.")
    return data


def write_logical(state: O.State, name: str, data: bytes) -> None:
    from ..game_profile import logical_rel_of, profile_of
    if profile_of(state.project).logical(name).compressed:
        data = lz10.compress(data)
    state.write(logical_rel_of(state.project, name), data)


def game_data(state: O.State) -> bytes:
    return require_logical(state, "game_data")


# --- records -----------------------------------------------------------------------------------------------------


def _plain(value: Any) -> Any:
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if isinstance(value, bytes):
        return value.hex()
    if isinstance(value, float):
        return round(value, 6)
    return value


def record_index(data: bytes, kind: str, name: str) -> Optional[int]:
    return next((r.index for r in fe10data.read_table(data, kind) if r.id == name), None)


def record_values(data: bytes, kind: str, index: int) -> dict[str, Any]:
    """Every field and list of a record (not its ID), in the form a pack writes them."""
    rec = fe10data.record(data, kind, index)
    out = {k: _plain(v) for k, v in rec.values.items()
           if k != fe10data.ID_FIELD[kind] and not k.endswith("_count")}  # counts follow their lists
    out.update({k: _plain(v) for k, v in rec.lists.items()})
    if kind == "item":
        out["bonuses"] = _plain(rec.bonuses) if rec.bonuses is not None else []
    return out


def patch_record(data: bytes, kind: str, index: int, fields: dict[str, Any]) -> bytes:
    rec = fe10data.record(data, kind, index)
    for key, value in fields.items():
        if isinstance(value, str) and value.startswith("@"):
            raise PackError(f"{key} = {value}: no operation of this pack allocates it.")
        try:
            if key == "bonuses" and kind == "item":
                data = fe10data.set_item_bonuses(data, index, list(value) or None)
            elif key in rec.lists:
                values = [tuple(v) if isinstance(v, list) else v for v in value]
                data = fe10data.set_list(data, kind, index, key, values)
            elif key in rec.values:
                data = fe10data.patch_field(data, kind, index, key, value)
            else:
                raise PackError(f"A Radiant Dawn {kind} has no field {key!r}.")
        except (ValueError, KeyError) as exc:
            raise PackError(f"{key}: {exc}") from exc
        rec = fe10data.record(data, kind, index)
    return data


class RdRecordAdd(O.Op):
    """``<kind>.add`` on Radiant Dawn: a copy of ``copy_of`` named ``id`` with ``fields`` changed."""

    record_kind = ""

    @property
    def target(self) -> str:
        return self._require("id")

    def _build(self, data: bytes, new_id: str) -> tuple[bytes, int]:
        source = record_index(data, self.record_kind, self._require("copy_of"))
        if source is None:
            raise PackError(f"{self.target}: copy_of {self.spec['copy_of']} is not a {self.record_kind} here.")
        try:
            data, index = fe10data.add_record(data, self.record_kind, source, new_id)
        except ValueError as exc:
            raise PackError(str(exc)) from exc
        return patch_record(data, self.record_kind, index, self.spec.get("fields", {})), index

    def check(self, state: O.State) -> O.Outcome:
        try:
            data = game_data(state)
            built, probe = self._build(data, f"{fe10data.ID_PREFIX[self.record_kind]}_CONTENT_PACK_PROBE")
        except PackError as exc:
            return O.Outcome(O.ERROR, str(exc))
        index = record_index(data, self.record_kind, self.target)
        if index is None:
            return O.Outcome(O.ADD)
        if record_values(built, self.record_kind, probe) == record_values(data, self.record_kind, index):
            return O.Outcome(O.SKIP, "already there")
        return O.Outcome(O.CONFLICT, f"{self.target} exists with other values")

    def apply(self, state: O.State, *, overwrite: bool = False) -> dict[str, Any]:
        data = game_data(state)
        index = record_index(data, self.record_kind, self.target)
        if index is None:
            data, index = self._build(data, self.target)
            write_logical(state, "game_data", data)
            return {"action": "added", "index": index}
        if not overwrite:
            raise PackError(f"{self.target} already exists.")
        before = record_values(data, self.record_kind, index)
        built, probe = self._build(data, f"{fe10data.ID_PREFIX[self.record_kind]}_CONTENT_PACK_PROBE")
        wanted = record_values(built, self.record_kind, probe)
        changed = {k: v for k, v in wanted.items() if before.get(k) != v}
        write_logical(state, "game_data", patch_record(data, self.record_kind, index, changed))
        return {"action": "overwritten", "index": index, "before": {k: before.get(k) for k in changed}}

    def revert(self, state: O.State, undo: dict[str, Any]) -> None:
        data = game_data(state)
        index = record_index(data, self.record_kind, self.target)
        if undo.get("action") != "added":
            write_logical(state, "game_data", patch_record(data, self.record_kind, index, undo["before"]))
            return
        if index != len(fe10data.read_table(data, self.record_kind)) - 1:
            raise PackError(f"other {self.record_kind} records were added after it; removing it would renumber them")
        write_logical(state, "game_data", fe10data.remove_record(data, self.record_kind, index))

    def references(self) -> list[tuple[str, str]]:
        return [(self.record_kind, self.spec["copy_of"])] if self.spec.get("copy_of") else []


class RdRecordPatch(O.Op):
    """``<kind>.patch`` on Radiant Dawn: ``fields`` of record ``id``; ``expect`` as on Path of Radiance."""

    record_kind = ""

    @property
    def target(self) -> str:
        return self._require("id")

    def check(self, state: O.State) -> O.Outcome:
        try:
            data = game_data(state)
        except PackError as exc:
            return O.Outcome(O.ERROR, str(exc))
        index = record_index(data, self.record_kind, self.target)
        if index is None:
            return O.Outcome(O.ERROR, f"{self.target} is not a {self.record_kind} of this project")
        have = record_values(data, self.record_kind, index)
        fields, expect = self.spec.get("fields", {}), self.spec.get("expect", {})
        try:
            wanted = record_values(patch_record(data, self.record_kind, index, fields), self.record_kind, index)
        except PackError as exc:
            return O.Outcome(O.ERROR, str(exc))
        if wanted == have:
            return O.Outcome(O.SKIP, "already there")
        stale = [k for k in fields if k in expect and have.get(k) != _plain(expect[k]) and have.get(k) != wanted.get(k)]
        if stale:
            return O.Outcome(O.CONFLICT, f"{self.target}: {', '.join(stale)} changed in this project")
        return O.Outcome(O.CHANGE)

    def apply(self, state: O.State, *, overwrite: bool = False) -> dict[str, Any]:
        data = game_data(state)
        index = record_index(data, self.record_kind, self.target)
        have = record_values(data, self.record_kind, index)
        write_logical(state, "game_data", patch_record(data, self.record_kind, index, self.spec.get("fields", {})))
        return {"action": "changed", "before": {k: have.get(k) for k in self.spec.get("fields", {})}}

    def revert(self, state: O.State, undo: dict[str, Any]) -> None:
        data = game_data(state)
        index = record_index(data, self.record_kind, self.target)
        write_logical(state, "game_data", patch_record(data, self.record_kind, index, undo["before"]))


def _record_ops(kind: str, addable: bool) -> list[type[O.Op]]:
    out = [type(f"Rd{kind.title()}Patch", (RdRecordPatch,),
                {"kind": f"{kind}.patch", "target_kind": kind, "record_kind": kind})]
    if addable:
        out.append(type(f"Rd{kind.title()}Add", (RdRecordAdd,),
                        {"kind": f"{kind}.add", "target_kind": kind, "record_kind": kind}))
    return out


# --- effects -----------------------------------------------------------------------------------------------------


def _effect_key(registry: fx.Fe10EffectRegistry, record: fx.Fe10EffectRecord) -> tuple:
    return (record.flags, record.parameter_bytes, registry.child_eids(record), record.sound_group)


class RdEffectRegister(O.Op):
    """``effect.register`` on Radiant Dawn: ``name`` as a copy of the ``flags_like`` row (flags, parameters,
    children, sound group)."""

    kind, target_kind = "effect.register", "effect"

    @property
    def target(self) -> str:
        return self._require("name")

    def _registry(self, state: O.State) -> fx.Fe10EffectRegistry:
        try:
            return fx.read_fe10_effect_registry(require_logical(state, EFFECT_DATA))
        except ValueError as exc:
            raise PackError(str(exc)) from exc

    def _like(self, registry: fx.Fe10EffectRegistry) -> tuple[int, fx.Fe10EffectRecord]:
        like = self._require("flags_like")
        found = next(((i, r) for i, r in enumerate(registry.records) if r.eid_name == like), None)
        if found is None:
            raise PackError(f"{self.target}: flags_like {like} is not in FE10Effect.cms.")
        return found

    def check(self, state: O.State) -> O.Outcome:
        try:
            registry = self._registry(state)
            _, like = self._like(registry)
        except PackError as exc:
            return O.Outcome(O.ERROR, str(exc))
        have = next((r for r in registry.records if r.eid_name == self.target), None)
        if have is None:
            return O.Outcome(O.ADD)
        if _effect_key(registry, have) == _effect_key(registry, like):
            return O.Outcome(O.SKIP, "already there")
        return O.Outcome(O.CONFLICT, f"{self.target} is registered with other values")

    def apply(self, state: O.State, *, overwrite: bool = False) -> dict[str, Any]:
        data = require_logical(state, EFFECT_DATA)
        registry = self._registry(state)
        index, _like = self._like(registry)
        if any(r.eid_name == self.target for r in registry.records):
            raise PackError(f"{self.target} is already registered.")  # overwriting a row: not offered on RD
        write_logical(state, EFFECT_DATA, fx.clone_effect_record(data, index, self.target))
        return {"action": "added"}

    def revert(self, state: O.State, undo: dict[str, Any]) -> None:
        data = require_logical(state, EFFECT_DATA)
        registry = fx.read_fe10_effect_registry(data)
        index = next(i for i, r in enumerate(registry.records) if r.eid_name == self.target)
        write_logical(state, EFFECT_DATA, fx.remove_effect_record(data, index))

    def references(self) -> list[tuple[str, str]]:
        return [("effect", self.spec["flags_like"])] if self.spec.get("flags_like") else []


#: Shared with Path of Radiance (they only touch generic files).
SHARED = ("text.add", "text.patch", "archive.entry", "effect.recolor")


def ops_for_rd() -> dict[str, type[O.Op]]:
    table = {kind: O.OPS[kind] for kind in SHARED if kind in O.OPS}
    for kind in ("character", "class", "item"):
        table.update({cls.kind: cls for cls in _record_ops(kind, True)})
    table.update({cls.kind: cls for cls in _record_ops("skill", False)})
    table["effect.register"] = RdEffectRegister
    return table


def exists(state: O.State, kind: str, name: str) -> Optional[bool]:
    if kind in ("character", "class", "item", "skill"):
        return record_index(game_data(state), kind, name) is not None
    if kind == "effect":
        return any(r.eid_name == name for r in fx.read_fe10_effect_registry(
            require_logical(state, EFFECT_DATA)).records)
    return None


O.GAME_OPS["rd"] = ops_for_rd
O.GAME_LOOKUPS["rd"] = exists
