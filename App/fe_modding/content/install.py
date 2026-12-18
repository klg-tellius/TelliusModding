"""Install a content pack into a project: check, preview, apply in one transaction, record.

:func:`prepare` runs the pack against an in-memory copy of the files it touches and returns an
:class:`InstallPlan`: one line per operation (add / change / skip / conflict / error), the problems that block the
install, and the resulting file changes. Conflicts are settled with ``resolutions`` (target name -> ``"skip"``,
``"overwrite"`` or ``"rename:<new name>"``; a rename also renames the pack's own references to the target) and
:func:`prepare` is run again. :func:`install` commits the plan through :mod:`..project_transaction` and records it
in ``installed_packs.json`` beside ``project.json`` (in the same transaction), which later installs, removal and
updates read. Beside it, ``content_packs/<id>/`` keeps a copy of the pack and the bytes of every file before the
pack changed it (:mod:`.remove` puts them back).

Only references the pack *adds* are checked (an added item's name key and effects must exist once the pack is in):
vanilla itself has dead keys (:data:`.graph.VANILLA_GAPS`).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from ..game_files import LegacyFiles, files_of
from ..games import Game
from . import ops as O
from . import ops_anim, ops_battle, ops_code, ops_rd, ops_records, recipes  # noqa: F401 - register their operations
from .pack import Pack, PackError, sha1, write_pack

RECORD_FILE = "installed_packs.json"
BACKUP_DIR = "content_packs"
GAME_OF = {"por": Game.PATH_OF_RADIANCE, "rd": Game.RADIANT_DAWN}
RESOLUTIONS = ("skip", "overwrite", "rename:")


@dataclass
class PlannedOp:
    op: O.Op
    status: str
    message: str = ""
    resolution: Optional[str] = None
    undo: dict[str, Any] = field(default_factory=dict)
    renamed_from: Optional[str] = None
    files: list[str] = field(default_factory=list)  # the files apply() changed

    def line(self) -> str:
        how = f" [{self.resolution}]" if self.resolution else ""
        how += f" (renamed from {self.renamed_from})" if self.renamed_from else ""
        return f"{self.status:8} {self.op.describe()}{how}" + (f": {self.message}" if self.message else "")


@dataclass
class InstallPlan:
    pack: Pack
    items: list[PlannedOp]
    problems: list[str]
    changes: dict[str, tuple[Optional[bytes], bytes]]
    renames: dict[str, str]
    allocations: dict[str, dict[str, Any]] = field(default_factory=dict)
    #: For an update: the removal of the installed version this plan starts from (see :func:`.remove.prepare_update`).
    removal: Any = None
    #: Files the plan deletes (an update whose new version no longer adds a file the old one added).
    deletions: list[str] = field(default_factory=list)
    #: Things that do not block the install but will likely go wrong in game.
    warnings: list[str] = field(default_factory=list)

    @property
    def conflicts(self) -> list[PlannedOp]:
        return [i for i in self.items if i.status == O.CONFLICT and i.resolution is None]

    @property
    def ok(self) -> bool:
        return not self.problems and not self.conflicts and all(i.status != O.ERROR for i in self.items)

    def summary(self) -> str:
        lines = [f"{self.pack.title or self.pack.id} {self.pack.version}"]
        lines += ["  " + item.line() for item in self.items]
        lines += [f"  allocated @{ref}: {a['kind']} {a['number']}" for ref, a in self.allocations.items()]
        lines += [f"  problem: {p}" for p in self.problems]
        lines += [f"  warning: {w}" for w in self.warnings]
        return "\n".join(lines)


def missing_battle_models(state: O.State, items: list[PlannedOp]) -> list[str]:
    """Warnings for classes the plan adds with no ``zdbx/jobList.dbx`` line of their own. The battle engine picks
    the model code by AID, then class + character, then class; a unit that matches none gets an empty code, opens
    ``zu/.dbx`` and its first battle stays on a black screen."""
    from ..formats import zdbx
    added = [i.op.target for i in items if i.op.kind == "class.add" and i.undo]
    if not added:
        return []
    try:
        entry = ops_battle.find_entry(ops_battle.read_archive(state, ops_battle.ZDBX), "zdbx/jobList.dbx")
    except (PackError, OSError, ValueError):
        return []
    if entry is None:           # Radiant Dawn: no zdbx job list
        return []
    models = zdbx.job_list_models(entry[1].decode("shift_jis"))
    out = []
    for jid in added:
        if models.get(jid):
            continue
        own = sorted(k.split("+", 1)[1] for k in models if k.startswith(jid + "+"))
        only = f" Only {', '.join(own)} have a line of their own." if own else ""
        out.append(f"Class {jid} has no battle model: zdbx/jobList.dbx has no {jid} line, so a unit of this class "
                   f"freezes on a black screen in its first battle (the game opens zu/.dbx).{only} Add a "
                   f'job_line.set operation, e.g. {{"kind": "job_line.set", "jid": "{jid}", "code": "fig1"}}.')
    return out


def backup_root(project, pack_id: str) -> Path:
    return Path(project.directory) / BACKUP_DIR / pack_id


def installed_packs(project) -> dict[str, Any]:
    path = Path(project.directory) / RECORD_FILE
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _parse_resolution(value: str) -> str:
    if value in ("skip", "overwrite") or (value.startswith("rename:") and len(value) > len("rename:")):
        return value
    raise PackError(f"A resolution is skip, overwrite or rename:<new name>, not {value!r}.")


def prepare(project, pack: Pack, resolutions: Optional[dict[str, str]] = None, *,
            state: Optional[O.State] = None) -> InstallPlan:
    """Plan installing ``pack``. ``state`` continues from earlier changes (an update removes the old version
    first); by default it is the project as it is."""
    resolutions = {k: _parse_resolution(v) for k, v in (resolutions or {}).items()}
    problems: list[str] = []
    if GAME_OF[pack.game] is not project.game:
        problems.append(f"This pack is for {GAME_OF[pack.game].value}, the project is {project.game.value}.")
    installed = installed_packs(project)
    for required in pack.requires:
        if required not in installed:
            problems.append(f"Install {required} first.")
    renames = {old: how.removeprefix("rename:") for old, how in resolutions.items() if how.startswith("rename:")}
    state = state or O.State(project)
    state.preferred = dict(installed.get(pack.id, {}).get("allocations", {}))
    for other_id, other in installed.items():
        if other_id != pack.id:
            for allocation in other.get("allocations", {}).values():
                state.reserved.setdefault(allocation["kind"], set()).add(allocation["number"])
    items: list[PlannedOp] = []
    if problems:
        return InstallPlan(pack, items, problems, {}, renames)

    ops = ops_code.effective_ops(pack)      # + the main.dol hook a rule needs to do anything in game
    specs = [(i, O.rename_values(spec, renames) if renames else spec) for i, spec in enumerate(ops)]
    specs.sort(key=lambda item: item[1].get("kind") not in O.ALLOCATING)  # stable: allocations first
    try:
        for i, spec in specs:
            O.build_op(spec, i, pack.game)
    except PackError as exc:
        return InstallPlan(pack, items, [str(exc)], {}, renames)
    built: list = [O.FileOp(entry, pack.file_bytes(entry), i) for i, entry in enumerate(pack.files)] + specs

    for entry in built:
        if isinstance(entry, tuple):  # resolve @kind:key with what the ops before it allocated
            op = O.build_op(O.resolve_refs(entry[1], state.allocations), entry[0], pack.game)
            op.pack = pack
        else:
            op = entry
        try:
            outcome = op.check(state)
        except PackError as exc:
            outcome = O.Outcome(O.ERROR, str(exc))
        resolution = resolutions.get(op.target) if outcome.status == O.CONFLICT else None
        renamed_from = next((old for old, new in renames.items() if new == op.target), None)
        planned = PlannedOp(op, outcome.status, outcome.message, resolution, renamed_from=renamed_from)
        items.append(planned)
        snapshot = dict(state.current)
        try:
            if outcome.status in (O.ADD, O.CHANGE):
                planned.undo = op.apply(state)
            elif outcome.status == O.CONFLICT and resolution == "overwrite":
                planned.undo = op.apply(state, overwrite=True)
        except (PackError, ValueError) as exc:
            planned.status, planned.message = O.ERROR, str(exc)
        planned.files = sorted(rel for rel, data in state.current.items() if data is not snapshot.get(rel))

    applied = [i for i in items if i.undo]
    for item in applied:
        for kind, name in item.op.references():
            try:
                found = O.exists(state, kind, name)
            except PackError:
                continue
            if not found:
                problems.append(f"{item.op.describe()} names {kind} {name}, which neither the project nor the pack has.")
    return InstallPlan(pack, items, problems, state.changes(), renames, dict(state.allocations),
                       warnings=missing_battle_models(state, items))


@dataclass
class _Change:
    path: Path
    before: Optional[bytes]
    after: bytes


def _op_record(item: PlannedOp) -> dict[str, Any]:
    out = {"kind": item.op.kind, "target": item.op.target, "status": item.status, "index": item.op.index,
           "files": item.files}
    if item.undo:
        out["undo"] = item.undo
    return out


def _bases(plan: InstallPlan) -> dict[str, Optional[bytes]]:
    """The bytes each changed file had before this pack: for an update, before the old version."""
    bases = {rel: before for rel, (before, _after) in plan.changes.items()}
    if plan.removal is not None:
        for rel in plan.changes:
            if rel in plan.removal.bases:
                bases[rel] = plan.removal.bases[rel]
    return bases


def _record(project, plan: InstallPlan, previous: Optional[dict[str, Any]],
            replaced: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    """The pack's entry in ``installed_packs.json``. Installing a pack again over itself keeps what the first
    install recorded for the operations and files this one leaves alone. ``replaced`` is the entry of the
    version an update removes: a file it owned that the new version writes back byte for byte is no change on
    disk, but it stays the pack's, with the old version's before-bytes."""
    previous = previous or {}
    applied = [i for i in plan.items if i.undo]
    done = {(i.op.kind, i.op.target) for i in applied}
    ops = [o for o in previous.get("ops", []) if (o["kind"], o["target"]) not in done and o.get("undo")]
    ops += [_op_record(i) for i in applied]
    files = dict(previous.get("files", {}))
    for rel, base in _bases(plan).items():
        kept = files.get(rel)
        if kept is None or kept["after_sha1"] != (None if base is None else sha1(base)):
            kept = {"before_sha1": None if base is None else sha1(base)}
        files[rel] = {"before_sha1": kept["before_sha1"], "after_sha1": sha1(plan.changes[rel][1])}
    if replaced is not None and plan.removal is not None:
        touched = {rel for i in applied for rel in i.files}
        for rel, old in replaced.get("files", {}).items():
            if rel in touched and rel not in files:
                after = plan.removal.state.read(rel)
                if after is not None and sha1(after) == old["after_sha1"]:
                    files[rel] = {"before_sha1": old["before_sha1"], "after_sha1": old["after_sha1"]}
    return {
        "version": plan.pack.version,
        "title": plan.pack.title,
        "game": plan.pack.game,
        "requires": list(plan.pack.requires),
        "installed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "renames": {**previous.get("renames", {}), **plan.renames},
        "ops": ops,
        "files": dict(sorted(files.items())),
        "allocations": {**previous.get("allocations", {}), **plan.allocations},
        **({"inherited": previous["inherited"]} if previous.get("inherited") else {}),
    }


def records_bytes(records: dict[str, Any]) -> bytes:
    return (json.dumps(records, indent=2, ensure_ascii=False, default=str) + "\n").encode("utf-8")


def _existing(path: Path) -> Optional[bytes]:
    return path.read_bytes() if path.is_file() else None


def install(project, plan: InstallPlan) -> list[str]:
    """Commit ``plan`` (from :func:`prepare` on the same project) and record it. Returns the game files written."""
    if not plan.ok:
        raise PackError("The pack cannot be installed as planned:\n" + plan.summary())
    from ..project_transaction import commit

    files = files_of(project)
    changes: list[_Change] = []
    dependencies: list[tuple[Path, Optional[bytes]]] = []
    for rel, (before, after) in plan.changes.items():
        target = files.target(rel)
        current = target.read_bytes() if target.exists() else None
        changes.append(_Change(target, current, after))
        if isinstance(files, LegacyFiles) and before is not None:
            original = files.originals / rel
            kept = original.read_bytes() if original.exists() else None
            dependencies.append((original, kept))
            if kept is None:
                changes.insert(0, _Change(original, None, before))

    records = installed_packs(project)
    removal = plan.removal
    previous = None if removal is not None else records.get(plan.pack.id)
    entry = _record(project, plan, previous, records.get(plan.pack.id) if removal is not None else None)
    records[plan.pack.id] = entry
    if removal is not None:         # an update: patches the old version shared go to the other packs using them
        from .remove import give_over
        give_over(records, removal)
    backups = backup_root(project, plan.pack.id)
    bases = _bases(plan)
    for rel in plan.changes:
        base = bases[rel]
        path = backups / "before" / rel
        kept = (previous or {}).get("files", {}).get(rel)
        if base is not None and (kept is None or entry["files"][rel]["before_sha1"] == sha1(base)):
            if _existing(path) != base:
                changes.append(_Change(path, _existing(path), base))
    pack_copy = write_pack(None, plan.pack)
    changes.append(_Change(backups / "pack.tcontent", _existing(backups / "pack.tcontent"), pack_copy))
    record = Path(project.directory) / RECORD_FILE
    changes.append(_Change(record, _existing(record), records_bytes(records)))
    commit(project.directory, changes, dependencies)
    for rel in plan.changes:
        files.note_written(rel)
    if removal is not None:
        removal.finish(project, files, keep=set(plan.changes) | set(entry["files"]))  # carried-over files too
    return sorted(plan.changes)
