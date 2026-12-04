"""Content pack operations: one class per ``kind`` of ``[[op]]`` (and :class:`FileOp` for ``[[file]]``).

Every operation names its target (``IID_FLUX``, ``MIID_FLUX``...). :meth:`Op.check` compares it with the project
as it stands after the operations before it, and says what installing it would do:

- ``add``: the target is new; ``change``: an existing target gets the pack's values;
- ``skip``: the project already has exactly this (installing twice changes nothing);
- ``conflict``: the target exists with other content (the installer asks: skip, overwrite or rename);
- ``error``: the operation cannot be applied (a missing template, a bad field).

:meth:`Op.apply` writes to a :class:`State`, an in-memory copy of the files the pack touches; nothing reaches the
project until :mod:`.install` commits the state in one transaction. Phase 1 kinds: ``item.add``, ``item.patch``,
``effect.register``, ``text.add``, ``text.patch`` and whole files.
"""

from __future__ import annotations

import io
from dataclasses import asdict, dataclass
from typing import Any, Optional

from ..formats import effect_registry, fe8data, item_rules, message
from ..game_files import files_of
from ..game_profile import logical_rel_of, profile_of
from .pack import PackError, PackFile, sha1

ADD, CHANGE, SKIP, CONFLICT, ERROR = "add", "change", "skip", "conflict", "error"

EFFECT_REGISTRY = "files/FE8Effect.bin"


@dataclass(frozen=True)
class Outcome:
    status: str
    message: str = ""


class State:
    """The files a pack touches, read from the project on first use and changed in memory."""

    def __init__(self, project):
        self.project = project
        self.files = files_of(project)
        self.before: dict[str, Optional[bytes]] = {}
        self.current: dict[str, Optional[bytes]] = {}
        #: ``icon:flux`` -> {"kind": "item_icon", "number": 192}: what this pack's ``@`` references resolve to.
        self.allocations: dict[str, dict[str, Any]] = {}
        #: The same, from this pack's previous install (reused when still valid).
        self.preferred: dict[str, dict[str, Any]] = {}
        #: Numbers other installed packs allocated, by kind ("item_icon" -> {192, 193}).
        self.reserved: dict[str, set[int]] = {}
        #: Readers of other discs for recipes (game -> read(rel)); None: the vanilla store's, found on first use.
        self.sources: Optional[dict[str, Any]] = None

    @property
    def game(self) -> str:
        from ..games import Game
        return "rd" if self.project.game is Game.RADIANT_DAWN else "por"

    def rel(self, rel: str) -> str:
        return self.files.rel(rel)

    def read(self, rel: str) -> Optional[bytes]:
        rel = self.rel(rel)
        if rel not in self.current:
            data = self.files.read_or_none(rel)
            self.before[rel] = data
            self.current[rel] = data
        return self.current[rel]

    def require(self, rel: str) -> bytes:
        data = self.read(rel)
        if data is None:
            raise PackError(f"The project has no {rel}.")
        return data

    def write(self, rel: str, data: bytes) -> None:
        rel = self.rel(rel)
        self.read(rel)
        self.current[rel] = data

    def delete(self, rel: str) -> None:
        rel = self.rel(rel)
        self.read(rel)
        self.current[rel] = None

    def changes(self) -> dict[str, tuple[Optional[bytes], bytes]]:
        return {rel: (self.before[rel], data) for rel, data in self.current.items()
                if data is not None and data != self.before[rel]}

    def deletions(self) -> list[str]:
        return sorted(rel for rel, data in self.current.items() if data is None and self.before[rel] is not None)

    # shared files
    @property
    def game_data_rel(self) -> str:
        return logical_rel_of(self.project, "game_data")

    @property
    def common_mess_rel(self) -> str:
        return logical_rel_of(self.project, "common_mess")

    def fe8(self) -> fe8data.Fe8Data:
        return fe8data.read_fe8data(self.require(self.game_data_rel))

    def effects(self) -> dict[str, effect_registry.EffectRecord]:
        data = self.read(EFFECT_REGISTRY)
        return {} if data is None else {r.eid_name: r for r in effect_registry.read_effect_registry(data)}

    def message_rel(self, name: Optional[str]) -> str:
        if not name or name == "common":
            return self.common_mess_rel
        return f"files/Mess/{name.removeprefix('Mess/')}"

    def messages(self, rel: str) -> dict[str, str]:
        data = self.read(rel)
        if data is None:
            return {}
        return {_shown(m.speaker): m.text for m in message.read_messages(io.BytesIO(data))}


class Op:
    kind = ""
    pack = None  # the Pack, for ops that read its assets (set by the installer)
    #: The category of name the target lives in, for renames and the installed-pack record.
    target_kind = ""

    def __init__(self, spec: dict[str, Any], index: int):
        self.spec = spec
        self.index = index

    @property
    def target(self) -> str:
        raise NotImplementedError

    def check(self, state: State) -> Outcome:
        raise NotImplementedError

    def apply(self, state: State, *, overwrite: bool = False) -> dict[str, Any]:
        """Change ``state``; returns what removing the change later needs (the before values)."""
        raise NotImplementedError

    def describe(self) -> str:
        return f"{self.kind} {self.target}"

    def still_ours(self, state: State, undo: dict[str, Any]) -> bool:
        """True when the target still holds exactly what this operation installed (nobody edited it since)."""
        return self.check(state).status == SKIP

    def revert(self, state: State, undo: dict[str, Any]) -> None:
        """Undo :meth:`apply` in ``state`` from its ``undo`` values (used to remove a pack from a file that was
        edited since). Raises :class:`PackError` saying why when the operation cannot be undone on its own."""
        raise PackError("cannot be undone on its own once the file was edited")

    def references(self) -> list[tuple[str, str]]:
        """(kind, name) of every record this operation points at, checked after the whole pack is applied."""
        return []

    def _require(self, key: str) -> Any:
        if key not in self.spec or self.spec[key] in (None, ""):
            raise PackError(f"op {self.index + 1} ({self.kind}) needs {key}.")
        return self.spec[key]


# --- items -----------------------------------------------------------------------------------------------------

#: Item fields that name a label resolved outside FE8Data (added to the string pool when new), and what they name.
ITEM_LABEL_FIELDS = {"miid": (0x04, "message"), "help_key": (0x08, "message"), "effect": (0x38, "effect"),
                     "weapon_effect": (0x3C, "effect")}
_ITEM_SKIP = ("index", "offset", "iid")


def _item_value(entry: fe8data.ItemEntry, name: str) -> Any:
    for prefix in ("stat_bonus", "growth_bonus"):
        if name.startswith(prefix) and name[len(prefix):].isdigit():
            return getattr(entry, prefix)[int(name[len(prefix):])]
    if name in ("properties", "categories"):
        return sorted(t for t in getattr(entry, name) if t)
    if not hasattr(entry, name) or name in _ITEM_SKIP:
        raise PackError(f"Unknown item field {name!r}.")
    return getattr(entry, name)


def _normal(name: str, value: Any) -> Any:
    if name in ("properties", "categories"):
        return sorted(t for t in value or [] if t)
    return value if value != "" else None


def _patch_item(data: bytes, index: int, fields: dict[str, Any]) -> bytes:
    off = fe8data.table_start(data, "item") + index * fe8data.ITEM_RECORD_SIZE
    for name, value in fields.items():
        if isinstance(value, str) and value.startswith("@"):
            raise PackError(f"{name} = {value}: no operation of this pack allocates it.")
        if name in ITEM_LABEL_FIELDS:
            data = fe8data._patch_label_field(data, off + ITEM_LABEL_FIELDS[name][0], (value or "").strip() or None,
                                              append=True)
        else:
            try:
                data = fe8data.patch_item_field(data, index, name, value)
            except ValueError as exc:
                raise PackError(f"{name}: {exc}") from exc
    return data


def _item_index(fe8: fe8data.Fe8Data, iid: str) -> Optional[int]:
    return next((i.index for i in fe8.items if i.iid == iid), None)


def _entry_dict(entry: fe8data.ItemEntry) -> dict[str, Any]:
    out = {k: v for k, v in asdict(entry).items() if k not in _ITEM_SKIP}
    out["properties"] = sorted(t for t in entry.properties if t)
    out["categories"] = sorted(t for t in entry.categories if t)
    return out


def _rule_of(spec: Any, iid: str) -> Optional[item_rules.ItemRule]:
    if spec is None:
        return None
    if not isinstance(spec, dict):
        raise PackError("rule is a table: { mode, pids, jids, sids }.")
    return item_rules.ItemRule(iid, spec.get("mode", "any"), tuple(spec.get("pids", ())), tuple(spec.get("jids", ())),
                               tuple(spec.get("sids", ())))


class ItemAdd(Op):
    """``item.add``: a new item, a copy of ``copy_of`` (a vanilla item or one added earlier) with ``fields``."""

    kind, target_kind = "item.add", "item"

    @property
    def target(self) -> str:
        return self._require("id")

    def _build(self, data: bytes, new_id: str) -> tuple[bytes, int]:
        fe8 = fe8data.read_fe8data(data)
        copy_of = self.spec.get("copy_of")
        source = None
        if copy_of:
            source = _item_index(fe8, copy_of)
            if source is None:
                raise PackError(f"{self.target}: copy_of {copy_of} is not an item of this project.")
        data, index = fe8data.add_record(data, "item", new_id, copy_from=source)
        data = _patch_item(data, index, self.spec.get("fields", {}))
        rule = _rule_of(self.spec.get("rule"), new_id)
        if rule is not None:
            rules = item_rules.read_item_rules(data)
            rules[new_id] = rule
            data = item_rules.write_item_rules(data, rules)
        return data, index

    def _expected(self, data: bytes) -> tuple[dict[str, Any], Optional[item_rules.ItemRule]]:
        probe = "IID__CONTENT_PACK_PROBE"
        built, index = self._build(data, probe)
        entry = fe8data.read_fe8data(built).items[index]
        rule = item_rules.read_item_rules(built).get(probe)
        return _entry_dict(entry), rule

    def check(self, state: State) -> Outcome:
        data = state.require(state.game_data_rel)
        try:
            expected, rule = self._expected(data)
        except (PackError, ValueError) as exc:
            return Outcome(ERROR, str(exc))
        fe8 = fe8data.read_fe8data(data)
        index = _item_index(fe8, self.target)
        if index is None:
            return Outcome(ADD)
        have_rule = item_rules.read_item_rules(data).get(self.target)
        same_rule = (rule is None and have_rule is None) or (
            rule is not None and have_rule is not None and (rule.mode, rule.pids, rule.jids, rule.sids)
            == (have_rule.mode, have_rule.pids, have_rule.jids, have_rule.sids))
        if _entry_dict(fe8.items[index]) == expected and same_rule:
            return Outcome(SKIP, "already there")
        return Outcome(CONFLICT, f"{self.target} exists with other values")

    def apply(self, state: State, *, overwrite: bool = False) -> dict[str, Any]:
        data = state.require(state.game_data_rel)
        index = _item_index(fe8data.read_fe8data(data), self.target)
        if index is None:
            data, index = self._build(data, self.target)
            state.write(state.game_data_rel, data)
            return {"action": "added", "index": index}
        if not overwrite:
            raise PackError(f"{self.target} already exists.")
        before = _entry_dict(fe8data.read_fe8data(data).items[index])
        built, probe = self._build(data, "IID__CONTENT_PACK_PROBE")
        rows = fe8data.read_table(built, "item")
        rows[index] = rows[probe]
        data = fe8data.write_table(built, "item", rows[:probe] + rows[probe + 1:])
        data = fe8data._patch_id(data, "item", index, self.target)
        rules = item_rules.read_item_rules(data)
        probe_rule = rules.pop("IID__CONTENT_PACK_PROBE", None)
        rules.pop(self.target, None)
        if probe_rule is not None:
            from dataclasses import replace
            rules[self.target] = replace(probe_rule, iid=self.target)
        data = item_rules.write_item_rules(data, rules)
        state.write(state.game_data_rel, data)
        return {"action": "overwritten", "index": index, "before": before}

    def revert(self, state: State, undo: dict[str, Any]) -> None:
        if undo.get("action") != "added":
            raise PackError("the item it replaced can only come back with the whole file")
        data = state.require(state.game_data_rel)
        fe8 = fe8data.read_fe8data(data)
        index = _item_index(fe8, self.target)
        if index != len(fe8.items) - 1:
            raise PackError("other items were added after it; removing it would renumber them")
        state.write(state.game_data_rel, fe8data.remove_record(data, "item", index))

    def references(self) -> list[tuple[str, str]]:
        fields = self.spec.get("fields", {})
        refs = [(ITEM_LABEL_FIELDS[k][1], v) for k, v in fields.items() if k in ITEM_LABEL_FIELDS and v]
        if self.spec.get("copy_of"):
            refs.append(("item", self.spec["copy_of"]))
        return refs


class ItemPatch(Op):
    """``item.patch``: change named fields of an existing item. ``expect`` holds the values the pack was made
    against; a project whose values differ (and are not already the pack's) is a conflict."""

    kind, target_kind = "item.patch", "item"

    @property
    def target(self) -> str:
        return self._require("id")

    def check(self, state: State) -> Outcome:
        fe8 = state.fe8()
        index = _item_index(fe8, self.target)
        if index is None:
            return Outcome(ERROR, f"{self.target} is not an item of this project")
        entry = fe8.items[index]
        fields, expect = self.spec.get("fields", {}), self.spec.get("expect", {})
        try:
            have = {k: _item_value(entry, k) for k in fields}
        except PackError as exc:
            return Outcome(ERROR, str(exc))
        if all(have[k] == _normal(k, v) for k, v in fields.items()):
            return Outcome(SKIP, "already there")
        stale = [k for k in fields if k in expect and have[k] != _normal(k, expect[k]) and have[k] != _normal(k, fields[k])]
        if stale:
            return Outcome(CONFLICT, f"{self.target}: {', '.join(stale)} changed in this project")
        return Outcome(CHANGE)

    def apply(self, state: State, *, overwrite: bool = False) -> dict[str, Any]:
        data = state.require(state.game_data_rel)
        index = _item_index(fe8data.read_fe8data(data), self.target)
        entry = fe8data.read_fe8data(data).items[index]
        fields = self.spec.get("fields", {})
        before = {k: _item_value(entry, k) for k in fields}
        state.write(state.game_data_rel, _patch_item(data, index, fields))
        return {"action": "changed", "before": before}

    def revert(self, state: State, undo: dict[str, Any]) -> None:
        data = state.require(state.game_data_rel)
        index = _item_index(fe8data.read_fe8data(data), self.target)
        state.write(state.game_data_rel, _patch_item(data, index, undo["before"]))

    def references(self) -> list[tuple[str, str]]:
        return [(ITEM_LABEL_FIELDS[k][1], v) for k, v in self.spec.get("fields", {}).items()
                if k in ITEM_LABEL_FIELDS and v]


# --- effects ---------------------------------------------------------------------------------------------------


class EffectRegister(Op):
    """``effect.register``: an ``EID_`` registry record, its flags copied from ``flags_like`` (or given as
    ``flags``), optionally chained to ``next``."""

    kind, target_kind = "effect.register", "effect"

    @property
    def target(self) -> str:
        return self._require("name")

    def _flags(self, effects: dict[str, effect_registry.EffectRecord]) -> int:
        if "flags" in self.spec:
            return int(self.spec["flags"])
        like = self._require("flags_like")
        if like not in effects:
            raise PackError(f"{self.target}: flags_like {like} is not in the effect registry.")
        return effects[like].flags

    def check(self, state: State) -> Outcome:
        if state.read(EFFECT_REGISTRY) is None:
            return Outcome(ERROR, "the project has no FE8Effect.bin")
        effects = state.effects()
        try:
            flags = self._flags(effects)
        except PackError as exc:
            return Outcome(ERROR, str(exc))
        have = effects.get(self.target)
        if have is None:
            return Outcome(ADD)
        if have.flags == flags and have.next_in_chain == (self.spec.get("next") or None):
            return Outcome(SKIP, "already there")
        return Outcome(CONFLICT, f"{self.target} is registered with other flags")

    def apply(self, state: State, *, overwrite: bool = False) -> dict[str, Any]:
        records = effect_registry.read_effect_registry(state.require(EFFECT_REGISTRY))
        by_name = {r.eid_name: r for r in records}
        record = effect_registry.make_record(self.target, self._flags(by_name), self.spec.get("next") or None)
        old = by_name.get(self.target)
        if old is None:
            records.append(record)
            result = {"action": "added"}
        else:
            if not overwrite:
                raise PackError(f"{self.target} is already registered.")
            records = [record if r.eid_name == self.target else r for r in records]
            result = {"action": "overwritten", "before": {"flags": old.flags, "next": old.next_in_chain}}
        state.write(EFFECT_REGISTRY, effect_registry.build_effect_registry(records))
        return result

    def revert(self, state: State, undo: dict[str, Any]) -> None:
        records = effect_registry.read_effect_registry(state.require(EFFECT_REGISTRY))
        if undo.get("action") == "added":
            records = [r for r in records if r.eid_name != self.target]
        else:
            before = undo["before"]
            old = effect_registry.make_record(self.target, before["flags"], before.get("next") or None)
            records = [old if r.eid_name == self.target else r for r in records]
        state.write(EFFECT_REGISTRY, effect_registry.build_effect_registry(records))

    def references(self) -> list[tuple[str, str]]:
        refs = [("effect", self.spec["next"])] if self.spec.get("next") else []
        if self.spec.get("flags_like"):
            refs.append(("effect", self.spec["flags_like"]))
        return refs


# --- text ------------------------------------------------------------------------------------------------------


def _shown(raw: str) -> str:
    try:
        return raw.encode(message.ENCODING).decode("shift_jis")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return raw


def _raw(shown: str) -> str:
    return shown.encode("shift_jis").decode(message.ENCODING)


class TextAdd(Op):
    """``text.add``: a new message ``key`` with ``text`` in ``file`` (default ``common``: ``Mess/common.m``)."""

    kind, target_kind = "text.add", "message"

    @property
    def target(self) -> str:
        return self._require("key")

    def _rel(self, state: State) -> str:
        return state.message_rel(self.spec.get("file"))

    def check(self, state: State) -> Outcome:
        rel, text = self._rel(state), self._require("text")
        data = state.read(rel)
        if data is None:
            return Outcome(ERROR, f"the project has no {rel}")
        messages = message.read_messages(io.BytesIO(data))
        texts = {_shown(m.speaker): m.text for m in messages}
        if self.target in texts:
            return Outcome(SKIP, "already there") if texts[self.target] == text else Outcome(
                CONFLICT, f"{self.target} has other text")
        try:
            raw = _raw(self.target)
            text.encode(message.ENCODING)
        except UnicodeError as exc:
            return Outcome(ERROR, f"cannot be encoded for this game: {exc}")
        buckets = profile_of(state.project).name_hash_buckets
        new_hash = message.engine_name_hash(raw, buckets)
        clash = next((m.speaker for m in messages if message.engine_name_hash(m.speaker, buckets) == new_hash), None)
        if clash is not None:
            return Outcome(CONFLICT, f"{self.target} has the same lookup hash as {_shown(clash)}: rename it")
        return Outcome(ADD)

    def apply(self, state: State, *, overwrite: bool = False) -> dict[str, Any]:
        rel = self._rel(state)
        data = state.require(rel)
        messages = message.read_messages(io.BytesIO(data))
        order = message.read_text_order(io.BytesIO(data))
        raw = _raw(self.target)
        old = next((m for m in messages if m.speaker == raw), None)
        if old is not None and not overwrite:
            raise PackError(f"{self.target} already exists.")
        messages = [m for m in messages if m.speaker != raw] + [message.Message(raw, self.spec["text"])]
        messages.sort(key=lambda m: m.speaker.encode(message.ENCODING))
        state.write(rel, message.write_messages(messages, order))
        return {"action": "overwritten", "before": old.text} if old is not None else {"action": "added"}

    def revert(self, state: State, undo: dict[str, Any]) -> None:
        rel = self._rel(state)
        data = state.require(rel)
        messages = message.read_messages(io.BytesIO(data))
        order = message.read_text_order(io.BytesIO(data))
        raw = _raw(self.target)
        if undo.get("before") is None:
            messages = [m for m in messages if m.speaker != raw]
        else:
            messages = [message.Message(raw, undo["before"]) if m.speaker == raw else m for m in messages]
        state.write(rel, message.write_messages(messages, order))


class TextPatch(TextAdd):
    """``text.patch``: new text for an existing key; ``expect`` is the text the pack was made against."""

    kind = "text.patch"

    def check(self, state: State) -> Outcome:
        texts = state.messages(self._rel(state))
        if self.target not in texts:
            return Outcome(ERROR, f"{self.target} is not a message of this project")
        if texts[self.target] == self._require("text"):
            return Outcome(SKIP, "already there")
        expect = self.spec.get("expect")
        if expect is not None and texts[self.target] != expect:
            return Outcome(CONFLICT, f"{self.target} was changed in this project")
        return Outcome(CHANGE)

    def apply(self, state: State, *, overwrite: bool = False) -> dict[str, Any]:
        result = super().apply(state, overwrite=True)
        return {"action": "changed", "before": result.get("before")}


# --- whole files -----------------------------------------------------------------------------------------------


class FileOp(Op):
    """A ``[[file]]`` entry: the pack's bytes for one disc path (``add``: a file the project must not have;
    ``replace``: the project's file must be the one the pack was made against)."""

    kind, target_kind = "file", "file"

    def __init__(self, entry: PackFile, data: bytes, index: int):
        super().__init__({"path": entry.path, "mode": entry.mode}, index)
        self.entry, self.data = entry, data

    @property
    def target(self) -> str:
        return self.entry.path

    @property
    def rel(self) -> str:
        return f"files/{self.entry.path}"

    def describe(self) -> str:
        return f"file {self.entry.mode} {self.entry.path}"

    def check(self, state: State) -> Outcome:
        current = state.read(self.rel)
        if current is not None and sha1(current) == self.entry.sha1:
            return Outcome(SKIP, "already there")
        if self.entry.mode == "add":
            return Outcome(ADD) if current is None else Outcome(CONFLICT, f"{self.entry.path} already exists")
        if current is None:
            return Outcome(ERROR, f"the project has no {self.entry.path} to replace")
        if sha1(current) != self.entry.base_sha1:
            return Outcome(CONFLICT, f"{self.entry.path} is not the file the pack replaces")
        return Outcome(CHANGE)

    def apply(self, state: State, *, overwrite: bool = False) -> dict[str, Any]:
        current = state.read(self.rel)
        state.write(self.rel, self.data)
        return {"action": "added" if current is None else "replaced",
                "before_sha1": None if current is None else sha1(current), "sha1": sha1(self.data)}


# --- icons (allocated) ------------------------------------------------------------------------------------------


class IconAdd(Op):
    """``icon.add``: a picture (``image``, a PNG under ``assets/``) for the ``item`` or ``skill`` sheet
    (``sheet``). Its number is allocated: other operations write ``@icon:<key>``.

    The number is, in order: the one this pack had last time if that cell still shows the picture (reinstall);
    any cell that already shows the picture (two packs drawing the same icon share it); the previous number if it
    is still free; the lowest free number (:mod:`.allocations`), past the end of the sheet if need be."""

    kind, target_kind = "icon.add", "icon"

    @property
    def target(self) -> str:
        return self._require("key")

    @property
    def ref(self) -> str:
        return f"icon:{self.target}"

    def _sheet(self):
        from . import allocations as A
        return A.sheet_of(self.spec.get("sheet", "item"))

    def picture(self):
        from PIL import Image
        if self.pack is None:
            raise PackError("icon.add needs the pack's assets.")
        return Image.open(io.BytesIO(self.pack.asset(self._require("image")))).convert("RGBA")

    def check(self, state: State) -> Outcome:
        from . import allocations as A
        try:
            sheet, picture = self._sheet(), self.picture()
        except (PackError, OSError) as exc:
            return Outcome(ERROR, str(exc))
        if picture.size != (sheet.size, sheet.size):
            return Outcome(ERROR, f"{self.target}: a {sheet.name} icon is {sheet.size} x {sheet.size}, "
                                  f"not {picture.size[0]} x {picture.size[1]}")
        tpl_data, game_data = state.read(A.ICON_TPL), state.require(state.game_data_rel)
        if tpl_data is None:
            return Outcome(ERROR, "the project has no window/icon.tpl")
        kind = f"{sheet.name}_icon"
        previous = state.preferred.get(self.ref, {})
        number = previous.get("number") if previous.get("kind") == kind else None
        if number is not None:
            shown = A.cell_picture(tpl_data, sheet, number)
            if shown is not None and A.same_picture(shown, picture):
                self._allocate(state, kind, number)
                return Outcome(SKIP, f"already there as icon {number}")
        found = A.find_picture(sheet, tpl_data, picture)
        if found is not None:
            self._allocate(state, kind, found)
            return Outcome(SKIP, f"the sheet already shows it as icon {found}")
        reserved = state.reserved.get(kind, set()) | {
            a["number"] for a in state.allocations.values() if a["kind"] == kind}
        taken = A.used_icons(sheet, tpl_data, game_data) | reserved
        if number is None or number in taken:
            number = A.free_icon(sheet, tpl_data, game_data, reserved)
        self._allocate(state, kind, number)
        return Outcome(ADD, f"icon {number}")

    def _allocate(self, state: State, kind: str, number: int) -> None:
        state.allocations[self.ref] = {"kind": kind, "number": number}

    def apply(self, state: State, *, overwrite: bool = False) -> dict[str, Any]:
        from . import allocations as A
        number = state.allocations[self.ref]["number"]
        state.write(A.ICON_TPL, A.draw_icon(state.require(A.ICON_TPL), self._sheet(), number, self.picture()))
        return {"action": "added", "number": number}

    def still_ours(self, state: State, undo: dict[str, Any]) -> bool:
        from . import allocations as A
        data = state.read(A.ICON_TPL)
        shown = None if data is None else A.cell_picture(data, self._sheet(), undo["number"])
        return shown is not None and A.same_picture(shown, self.picture())

    def revert(self, state: State, undo: dict[str, Any]) -> None:
        """Clear the cell (the sheet keeps any row the install added)."""
        from PIL import Image
        from . import allocations as A
        sheet = self._sheet()
        blank = Image.new("RGBA", (sheet.size, sheet.size), (0, 0, 0, 0))
        state.write(A.ICON_TPL, A.draw_icon(state.require(A.ICON_TPL), sheet, undo["number"], blank))


OPS: dict[str, type[Op]] = {cls.kind: cls for cls in (IconAdd, ItemAdd, ItemPatch, EffectRegister, TextAdd,
                                                       TextPatch)}


def register(*classes: type[Op]) -> None:
    """Add operation kinds defined in other modules (:mod:`.ops_battle`...)."""
    for cls in classes:
        OPS[cls.kind] = cls


#: Kinds that allocate numbers: run before the rest so their ``@`` references resolve.
ALLOCATING = ("icon.add",)


#: game -> a function returning that game's {kind: class} (Radiant Dawn: :mod:`.ops_rd`); Path of Radiance uses
#: :data:`OPS`.
GAME_OPS: dict[str, Any] = {}
#: game -> exists(state, kind, name) for that game's records (None: not a kind it knows).
GAME_LOOKUPS: dict[str, Any] = {}


def ops_of(game: str) -> dict[str, type[Op]]:
    return GAME_OPS[game]() if game in GAME_OPS else OPS


def build_op(spec: dict[str, Any], index: int, game: str = "por") -> Op:
    table = ops_of(game)
    cls = table.get(spec.get("kind", ""))
    if cls is None:
        if spec.get("kind") in OPS:
            raise PackError(f"op {index + 1}: {spec['kind']} is not available for {GAME_NAMES.get(game, game)} "
                            f"packs yet.")
        raise PackError(f"op {index + 1}: unknown kind {spec.get('kind')!r} (known: {', '.join(sorted(table))}).")
    return cls(spec, index)


GAME_NAMES = {"por": "Path of Radiance", "rd": "Radiant Dawn"}


def resolve_refs(value: Any, allocations: dict[str, dict[str, Any]]) -> Any:
    """``value`` with every ``"@kind:key"`` string replaced by its allocated number; unknown ones stay as they are
    (the operation then refuses them)."""
    if isinstance(value, str) and value.startswith("@") and value[1:] in allocations:
        return allocations[value[1:]]["number"]
    if isinstance(value, list):
        return [resolve_refs(v, allocations) for v in value]
    if isinstance(value, dict):
        return {k: resolve_refs(v, allocations) for k, v in value.items()}
    return value


def rename_values(value: Any, renames: dict[str, str]) -> Any:
    """``value`` with every string equal to a renamed target replaced, recursively (the pack's own references)."""
    if isinstance(value, str):
        return renames.get(value, value)
    if isinstance(value, list):
        return [rename_values(v, renames) for v in value]
    if isinstance(value, dict):
        return {k: rename_values(v, renames) for k, v in value.items()}
    return value


def exists(state: State, kind: str, name: str) -> bool:
    """Whether the project (as ``state`` has it) has record ``name`` of ``kind``."""
    if state.game in GAME_LOOKUPS:
        found = GAME_LOOKUPS[state.game](state, kind, name)
        if found is not None:
            return found
        if kind not in ("message", "file", "archive_entry"):
            raise PackError(f"Cannot look up {kind} records.")
    if kind == "item":
        return _item_index(state.fe8(), name) is not None
    if kind == "effect":
        return name in state.effects()
    if kind == "message":
        return name in state.messages(state.common_mess_rel)
    if kind == "file":
        return state.read(f"files/{name}") is not None
    for lookup in LOOKUPS:
        found = lookup(state, kind, name)
        if found is not None:
            return found
    raise PackError(f"Cannot look up {kind} records.")


#: Lookups other modules add: ``(state, kind, name) -> bool``, or None for a kind they do not know.
LOOKUPS: list = []

