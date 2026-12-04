"""Radiant Dawn content packs from a project: :class:`RdExporter` for :func:`.export.export`.

The walk is the same as on Path of Radiance: each record's label values say what they point at by their prefix
(``MIID_``/``MH_``... a message, ``JID_`` a class, ``IID_`` an item, ``SID_`` a skill, ``EID_`` an effect), lists
included. New records become ``*.add`` copying the vanilla record they share the most values with; changed vanilla
records become ``*.patch`` with ``expect``. Portraits, animations and other assets are not carried yet: a new one
is listed in ``left_out``.
"""

from __future__ import annotations

import io
from typing import Any, Optional

from ..formats import fe10_effect_registry as fx
from ..formats import fe10data, lz10, message
from ..game_files import files_of
from ..game_profile import logical_rel_of
from . import ops as O
from . import ops_rd as RD
from .export import ExportResult, Exporter, _manifest_value
from .pack import Pack, PackError

MESSAGE_PREFIXES = ("MIID_", "MPID_", "MNPID_", "MJID_", "MSID_", "MH_", "MDID_", "MCID_")
LINK_PREFIXES = {"JID_": "class", "IID_": "item", "SID_": "skill", "PID_": "character", "EID_": "effect"}
ASSET_PREFIXES = {"FID_": "portrait", "AID_": "animation"}
RECORD_KINDS = ("character", "class", "item", "skill")


class _RdSide:
    def __init__(self, project, read):
        def logical(name: str) -> Optional[bytes]:
            data = read(logical_rel_of(project, name))
            if data is not None and project.profile.logical(name).compressed:
                data = lz10.decompress(data)
            return data

        data = logical("game_data")
        if data is None:
            raise PackError("FE10Data.cms is missing.")
        self.game_data = data
        effects = logical("effect_data")
        self.registry = None if effects is None else fx.read_fe10_effect_registry(effects)
        self.effects = {} if self.registry is None else {r.eid_name: r for r in self.registry.records}
        mess = read(logical_rel_of(project, "common_mess"))
        self.texts = {} if mess is None else {O._shown(m.speaker): m.text
                                             for m in message.read_messages(io.BytesIO(mess))}

    def values(self, kind: str, name: str) -> Optional[dict[str, Any]]:
        index = RD.record_index(self.game_data, kind, name)
        return None if index is None else RD.record_values(self.game_data, kind, index)


def _links(value: Any):
    values = value if isinstance(value, list) else [value]
    for v in values:
        if isinstance(v, list):  # skill conditions: (mode, label)
            v = v[-1] if v else None
        if not isinstance(v, str):
            continue
        if v.startswith(MESSAGE_PREFIXES):
            yield "message", v
        for prefix, kind in {**LINK_PREFIXES, **ASSET_PREFIXES}.items():
            if v.startswith(prefix):
                yield kind, v


class RdExporter(Exporter):
    def __init__(self, project, pack: Pack):  # noqa: super().__init__ reads PoR files
        self.project = project
        self.files = files_of(project)
        self.here = _RdSide(project, self.files.read_or_none)
        self.vanilla = _RdSide(project, self.files.vanilla)
        self.result = ExportResult(pack)
        self.seen: set[tuple[str, str]] = set()
        self.texts: list[dict[str, Any]] = []
        self.effects: list[dict[str, Any]] = []
        self.records: list[dict[str, Any]] = []

    def _rd_record(self, kind: str, name: str) -> None:
        fields = self.here.values(kind, name)
        if fields is None:
            self.result.left_out.append((f"{kind} {name}", f"not a {kind} of this project"))
            return
        for value in fields.values():
            for link_kind, link in _links(value):
                if link != name:
                    self.visit(link_kind, link)
        vanilla = self.vanilla.values(kind, name)
        if vanilla is None:
            if kind not in fe10data.ADDABLE_KINDS:
                self.result.left_out.append((f"{kind} {name}", f"Radiant Dawn {kind} records cannot be added"))
                return
            best = None
            for record in fe10data.read_table(self.vanilla.game_data, kind):
                if not record.id:
                    continue
                base = self.vanilla.values(kind, record.id)
                score = sum(base.get(k) == v for k, v in fields.items())
                if best is None or score > best[0]:
                    best = (score, record.id, base)
            _score, base_id, base = best
            changed = {k: _manifest_value(v) for k, v in fields.items() if base.get(k) != v}
            self.records.append({"kind": f"{kind}.add", "id": name, "copy_of": base_id, "fields": changed})
            self.result.included.append(f"{kind} {name} (new, like {base_id})")
            return
        changed = {k: v for k, v in fields.items() if vanilla.get(k) != v}
        if not changed:
            self.result.referenced.append(f"{kind} {name}")
            return
        self.records.append({"kind": f"{kind}.patch", "id": name,
                             "fields": {k: _manifest_value(v) for k, v in changed.items()},
                             "expect": {k: _manifest_value(vanilla.get(k)) for k in changed}})
        self.result.included.append(f"{kind} {name} ({', '.join(changed)} changed)")

    def _item(self, name: str) -> None:
        self._rd_record("item", name)

    def _character(self, name: str) -> None:
        self._rd_record("character", name)

    def _class(self, name: str) -> None:
        self._rd_record("class", name)

    def _skill(self, name: str) -> None:
        self._rd_record("skill", name)

    def _asset(self, kind: str, name: str) -> None:
        # whether vanilla has it is not looked up per table yet: name it, the install checks nothing about it
        self.result.referenced.append(f"{kind} {name}")

    def _portrait(self, name: str) -> None:
        self._asset("portrait", name)

    def _animation(self, name: str) -> None:
        self._asset("animation", name)

    def _effect(self, name: str) -> None:
        record = self.here.effects.get(name)
        if record is None:
            self.result.left_out.append((f"effect {name}", "not in this project's FE10Effect.cms"))
            return
        if name in self.vanilla.effects:
            vanilla = self.vanilla.effects[name]
            if RD._effect_key(self.vanilla.registry, vanilla) == RD._effect_key(self.here.registry, record):
                self.result.referenced.append(f"effect {name}")
            else:
                self.result.left_out.append((f"effect {name}", "changed vanilla effects are not exported"))
            return
        key = RD._effect_key(self.here.registry, record)
        like = next((r.eid_name for r in self.vanilla.registry.records
                     if RD._effect_key(self.vanilla.registry, r) == key), None)
        if like is None:
            self.result.left_out.append((f"effect {name}", "no vanilla effect has the same flags and children"))
            return
        self.effects.append({"kind": "effect.register", "name": name, "flags_like": like})
        self.result.included.append(f"effect {name} (like {like})")

    def finish(self) -> ExportResult:
        self.result.pack.ops = self.texts + self.effects + self.records
        return self.result
