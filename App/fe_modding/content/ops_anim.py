"""Operations that give an existing model new animation clips.

- ``clip.add``: a ``.ga`` (asset ``data``) added as ``file`` to an existing clip archive ``container`` (a path under
  ``files/``: a battle set's ``zu/<code>/<code>_<weapon>.pak``, a map model's ``ymu/<folder>/pack.cmp``). The
  archive keeps its other clips, so a user's own edits to them stay.
- ``battle_role.add``: lines added to a battle model's role table ``zu/<code>.dbx`` (in ``zdbx.cmp``), ``roles``
  mapping a role key (``no_攻撃1``) to a clip stem (``leto_at1_no``). Roles the table already maps the same way are
  left alone; one it maps to another clip is a conflict.
- ``map_anim.actions``: map actions (``add``: names from ``anim_registry.MAP_ACTIONS``, e.g. ``atk1``) marked as
  present in an existing ``FE8Anim.bin`` record ``aid``. The game only plays the map clips its record marks; the
  clips themselves are ``clip.add`` entries of ``ymu/<folder>/pack.cmp``.
- ``battle_set.copy``: a battle model's weapon set ``from`` (``no``) copied as set ``to`` (``cr``): the project's own
  ``zu/<code>/<code>_<from>.pak`` (with any clips added before this op) becomes ``<code>_<to>.pak``, and every
  ``<from>_`` role line gets a ``<to>_`` twin with the same clip. A battle loads the set of the equipped weapon's type
  (a strike: ``cr``), and stalls on a black screen when the model has no such archive.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .. import animation_catalog
from ..formats import anim_registry
from . import ops as O
from .ops_battle import ZDBX, find_entry, read_archive, write_archive
from .pack import PackError, sha1


def _container(state: O.State, rel: str) -> tuple[list, dict[str, bytes]]:
    data = state.read(f"files/{rel}")
    if data is None:
        raise PackError(f"The project has no {rel}.")
    try:
        return animation_catalog.unpack(Path(rel), data)
    except Exception as exc:  # noqa: BLE001 - a damaged archive
        raise PackError(f"{rel} could not be read: {exc}") from exc


class ClipAdd(O.Op):
    """``clip.add``: one more clip in an existing archive."""

    kind, target_kind = "clip.add", "archive_entry"

    @property
    def target(self) -> str:
        return f"{self._require('container')}:{self._require('file')}"

    def data(self) -> bytes:
        if self.pack is None:
            raise PackError("clip.add needs the pack's assets.")
        return self.pack.asset(self._require("data"))

    def check(self, state: O.State) -> O.Outcome:
        try:
            data = self.data()
            _entries, files = _container(state, self._require("container"))
        except PackError as exc:
            return O.Outcome(O.ERROR, str(exc))
        old = files.get(self._require("file"))
        if old is None:
            return O.Outcome(O.ADD)
        if old == data:
            return O.Outcome(O.SKIP, "already there")
        return O.Outcome(O.CONFLICT, f"{self.target} already exists")

    def apply(self, state: O.State, *, overwrite: bool = False) -> dict[str, Any]:
        rel, name, data = self.spec["container"], self.spec["file"], self.data()
        entries, files = _container(state, rel)
        old = files.get(name)
        if old is not None and not overwrite:
            raise PackError(f"{self.target} already exists.")
        if old is None:
            entries = list(entries) + [animation_catalog.pak.PakEntry(name, 0, len(data), 0)]
        files[name] = data
        state.write(f"files/{rel}", animation_catalog.pack_container(Path(rel), entries, files))
        return {"action": "added"} if old is None else {"action": "replaced", "before_sha1": sha1(old)}

    def still_ours(self, state: O.State, undo: dict[str, Any]) -> bool:
        return self.check(state).status == O.SKIP

    def revert(self, state: O.State, undo: dict[str, Any]) -> None:
        if undo.get("action") != "added":
            raise PackError("the clip it replaced can only come back with the whole archive")
        rel, name = self.spec["container"], self.spec["file"]
        entries, files = _container(state, rel)
        if name not in files:
            return
        entries = [e for e in entries if e.name != name]
        files.pop(name)
        state.write(f"files/{rel}", animation_catalog.pack_container(Path(rel), entries, files))


def _role_lines(text: str) -> dict[str, str]:
    out = {}
    for line in text.splitlines():
        fields = line.split("#", 1)[0].split()
        if len(fields) == 2 and "_" in fields[0]:
            out[fields[0]] = fields[1]
    return out


class BattleRoleAdd(O.Op):
    """``battle_role.add``: role lines in ``zu/<code>.dbx``."""

    kind, target_kind = "battle_role.add", "archive_entry"

    @property
    def target(self) -> str:
        return f"{ZDBX}:zu/{self._require('code')}.dbx"

    def roles(self) -> dict[str, str]:
        roles = self._require("roles")
        if not isinstance(roles, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in roles.items()):
            raise PackError(f"op {self.index + 1} (battle_role.add): roles must map role keys to clip names.")
        return roles

    def _entry(self, state: O.State):
        entries = read_archive(state, ZDBX)
        entry = find_entry(entries, f"zu/{self._require('code')}.dbx")
        if entry is None:
            raise PackError(f"The project has no zu/{self.spec['code']}.dbx.")
        return entries, entry, entry[1].decode("shift_jis")

    def check(self, state: O.State) -> O.Outcome:
        try:
            roles = self.roles()
            _entries, _entry, text = self._entry(state)
        except (PackError, UnicodeError) as exc:
            return O.Outcome(O.ERROR, str(exc))
        have = _role_lines(text)
        clash = [k for k, v in roles.items() if k in have and have[k] != v]
        if clash:
            return O.Outcome(O.CONFLICT, f"zu/{self.spec['code']}.dbx already maps {', '.join(clash)} to other clips")
        if all(have.get(k) == v for k, v in roles.items()):
            return O.Outcome(O.SKIP, "already there")
        return O.Outcome(O.CHANGE)

    def apply(self, state: O.State, *, overwrite: bool = False) -> dict[str, Any]:
        roles = self.roles()
        entries, entry, text = self._entry(state)
        have = _role_lines(text)
        newline = "\r\n" if "\r\n" in text else "\n"
        added, lines = [], text.split(newline)
        close = next((i for i in range(len(lines) - 1, -1, -1) if lines[i].strip() == "}"), None)
        if close is None:
            raise PackError(f"zu/{self.spec['code']}.dbx has no closing brace.")
        for key, stem in roles.items():
            if have.get(key) == stem:
                continue
            if key in have:
                if not overwrite:
                    raise PackError(f"zu/{self.spec['code']}.dbx already maps {key} to {have[key]}.")
                lines = [ln for ln in lines if (ln.split("#", 1)[0].split()[:1] or [""])[0] != key]
                close = next(i for i in range(len(lines) - 1, -1, -1) if lines[i].strip() == "}")
            lines.insert(close, f"\t{key}\t{stem}")
            close += 1
            added.append(key)
        new = newline.join(lines).encode("shift_jis")
        write_archive(state, ZDBX, [(n, new if n == entry[0] else d, r) for n, d, r in entries])
        return {"action": "added", "keys": added}

    def still_ours(self, state: O.State, undo: dict[str, Any]) -> bool:
        return self.check(state).status == O.SKIP

    def revert(self, state: O.State, undo: dict[str, Any]) -> None:
        keys = set(undo.get("keys", ()))
        if not keys:
            return
        roles = self.roles()
        entries, entry, text = self._entry(state)
        newline = "\r\n" if "\r\n" in text else "\n"
        kept = []
        for line in text.split(newline):
            fields = line.split("#", 1)[0].split()
            if len(fields) == 2 and fields[0] in keys and roles.get(fields[0]) == fields[1]:
                continue
            kept.append(line)
        new = newline.join(kept).encode("shift_jis")
        write_archive(state, ZDBX, [(n, new if n == entry[0] else d, r) for n, d, r in entries])


class BattleSetCopy(O.Op):
    """``battle_set.copy``: a new weapon set archive and its role lines, copied from another set of the model."""

    kind, target_kind = "battle_set.copy", "file"

    def _names(self) -> tuple[str, str, str]:
        code, src, dst = self._require("code"), self._require("from"), self._require("to")
        return code, f"files/zu/{code}/{code}_{src}.pak", f"files/zu/{code}/{code}_{dst}.pak"

    @property
    def target(self) -> str:
        return self._names()[2][len("files/"):]

    def _roles(self, state: O.State) -> dict[str, str]:
        src, dst = self._require("from"), self._require("to")
        text = BattleRoleAdd({"code": self._require("code"), "roles": {}}, self.index)._entry(state)[2]
        return {f"{dst}_{k[len(src) + 1:]}": v for k, v in _role_lines(text).items() if k.startswith(f"{src}_")}

    def _role_op(self, state: O.State) -> BattleRoleAdd:
        return BattleRoleAdd({"code": self._require("code"), "roles": self._roles(state)}, self.index)

    def check(self, state: O.State) -> O.Outcome:
        try:
            _code, src, dst = self._names()
            source = state.read(src)
            if source is None:
                return O.Outcome(O.ERROR, f"The project has no {src[len('files/'):]}.")
            roles = self._role_op(state).check(state)
        except (PackError, UnicodeError) as exc:
            return O.Outcome(O.ERROR, str(exc))
        current = state.read(dst)
        if roles.status in (O.CONFLICT, O.ERROR):
            return roles
        if current is None:
            return O.Outcome(O.ADD)
        if current == source and roles.status == O.SKIP:
            return O.Outcome(O.SKIP, "already there")
        return O.Outcome(O.CONFLICT, f"{self.target} already exists")

    def apply(self, state: O.State, *, overwrite: bool = False) -> dict[str, Any]:
        _code, src, dst = self._names()
        if state.read(dst) is not None and not overwrite:
            raise PackError(f"{self.target} already exists.")
        data = state.require(src)
        state.write(dst, data)
        role_op = self._role_op(state)
        undo = role_op.apply(state, overwrite=overwrite)
        return {"action": "added", "sha1": sha1(data), "keys": undo.get("keys", []), "roles": role_op.spec["roles"]}

    def still_ours(self, state: O.State, undo: dict[str, Any]) -> bool:
        current = state.read(self._names()[2])
        return current is not None and sha1(current) == undo.get("sha1")

    def revert(self, state: O.State, undo: dict[str, Any]) -> None:
        state.delete(self._names()[2])
        roles = {k: v for k, v in undo.get("roles", {}).items() if k in set(undo.get("keys", ()))}
        if roles:
            BattleRoleAdd({"code": self._require("code"), "roles": roles}, self.index).revert(
                state, {"keys": list(roles)})


ANIM_REGISTRY = "files/FE8Anim.bin"


class MapAnimActions(O.Op):
    """``map_anim.actions``: action bits set in an ``FE8Anim.bin`` record."""

    kind, target_kind = "map_anim.actions", "map_anim"

    @property
    def target(self) -> str:
        return self._require("aid")

    def bits(self) -> int:
        names = self._require("add")
        unknown = [n for n in names if n not in anim_registry.MAP_ACTIONS]
        if unknown:
            raise PackError(f"{self.target}: unknown map actions {', '.join(unknown)}.")
        return sum(1 << anim_registry.MAP_ACTIONS.index(n) for n in names)

    def _records(self, state: O.State):
        data = state.read(ANIM_REGISTRY)
        if data is None:
            raise PackError("the project has no FE8Anim.bin")
        records = anim_registry.read_anim_registry(data)
        record = next((r for r in records if r.aid_name == self.target), None)
        if record is None:
            raise PackError(f"FE8Anim.bin has no {self.target}.")
        return records, record

    def check(self, state: O.State) -> O.Outcome:
        try:
            bits = self.bits()
            _records, record = self._records(state)
        except PackError as exc:
            return O.Outcome(O.ERROR, str(exc))
        return O.Outcome(O.SKIP, "already there") if record.animation_mask & bits == bits else O.Outcome(O.CHANGE)

    def _write(self, state: O.State, records, record, mask: int) -> None:
        from dataclasses import replace
        state.write(ANIM_REGISTRY, anim_registry.build_anim_registry(
            [replace(r, animation_mask=mask) if r is record else r for r in records]))

    def apply(self, state: O.State, *, overwrite: bool = False) -> dict[str, Any]:
        bits = self.bits()
        records, record = self._records(state)
        added = bits & ~record.animation_mask
        if added:
            self._write(state, records, record, record.animation_mask | bits)
        return {"action": "added", "bits": added}

    def still_ours(self, state: O.State, undo: dict[str, Any]) -> bool:
        return self.check(state).status == O.SKIP

    def revert(self, state: O.State, undo: dict[str, Any]) -> None:
        bits = int(undo.get("bits", 0))
        if not bits:
            return
        records, record = self._records(state)
        self._write(state, records, record, record.animation_mask & ~bits)


O.register(ClipAdd, BattleRoleAdd, BattleSetCopy, MapAnimActions)
