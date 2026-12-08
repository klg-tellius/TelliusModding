"""Remove or update an installed content pack (``installed_packs.json`` and ``content_packs/<id>/``).

Removing works file by file. A file nobody changed since the install (its SHA-1 is still the one recorded) gets its
saved before-bytes back, or goes when the pack added it. In a file that was edited since, each of the pack's
operations is undone on its own (:meth:`.ops.Op.revert`) when its target still holds exactly what the pack put there;
otherwise it is kept and reported. Nothing is written until :func:`remove` commits the plan in one transaction.

A Game Code patch (``game_code.patch``) that another installed pack also lists stays on: the other pack inherits
it (its record's ``inherited`` list, with the undo of the pack that turned it on) and turns it off when it goes in
turn, unless yet another pack still lists it. A file such a patch touched is not given its before-bytes back
(those would turn the patch off); the pack's other operations in it are undone one by one instead.

Updating removes the installed version in memory and plans the new version on top (:func:`prepare_update`), so the
new version reuses the old one's allocated numbers (an icon keeps its number) and the result is one transaction.
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from ..game_files import files_of
from . import install as I
from . import ops as O
from . import ops_code
from .pack import Pack, PackError, read_pack, sha1

RESTORED, REVERTED, KEPT = "restored", "reverted", "kept"


@dataclass
class RemovedOp:
    kind: str
    target: str
    status: str
    message: str = ""

    def line(self) -> str:
        return f"{self.status:8} {self.kind} {self.target}" + (f": {self.message}" if self.message else "")


@dataclass
class RemovalPlan:
    pack_id: str
    items: list[RemovedOp]
    problems: list[str]
    state: O.State
    #: Every file the pack changed -> its bytes once the pack is out (None: the file goes).
    bases: dict[str, Optional[bytes]] = field(default_factory=dict)
    #: Installed pack id -> Game Code patch records it inherits from this one (written to its ``inherited``).
    handover: dict[str, list[dict[str, Any]]] = field(default_factory=dict)

    @property
    def changes(self) -> dict[str, tuple[Optional[bytes], bytes]]:
        return self.state.changes()

    @property
    def deletions(self) -> list[str]:
        return self.state.deletions()

    @property
    def kept(self) -> list[RemovedOp]:
        return [i for i in self.items if i.status == KEPT]

    @property
    def ok(self) -> bool:
        return not self.problems

    def summary(self) -> str:
        lines = [f"Remove {self.pack_id}"] + ["  " + i.line() for i in self.items]
        lines += [f"  problem: {p}" for p in self.problems]
        return "\n".join(lines)

    def finish(self, project, files, *, keep: set[str] = frozenset()) -> None:
        """After the commit: delete the files the pack added, put files that are back to the disc's bytes back
        under the disc (overlay projects keep no copy), and drop the saved before-bytes (except ``keep``)."""
        for rel in self.deletions:
            if rel not in keep:
                files.remove(rel)
        for rel, (_before, after) in self.changes.items():
            if rel not in keep and files.vanilla(rel) == after and files.is_modified(rel):
                files.revert(rel)
        root = I.backup_root(project, self.pack_id)
        for rel in self.bases:
            if rel not in keep:
                path = root / "before" / rel
                if path.is_file():
                    path.unlink()
        if not keep:
            _remove_folder(root)


def _remove_folder(root: Path) -> None:
    """Delete our own ``content_packs/<id>`` folder (never follow a link out of it)."""
    if not root.exists():
        return
    for path in root.rglob("*"):
        if path.is_symlink() or (path.is_dir() and _is_junction(path)):
            raise PackError(f"{path} is a link; not deleting {root}.")
    shutil.rmtree(root)
    parent = root.parent
    if parent.is_dir() and not any(parent.iterdir()):
        parent.rmdir()


def _is_junction(path: Path) -> bool:
    try:
        return path.is_junction()  # Python 3.12+
    except AttributeError:
        return False


def _sha(data: Optional[bytes]) -> Optional[str]:
    return None if data is None else sha1(data)


def _op_of(pack: Pack, record: dict[str, Any], entry: dict[str, Any]) -> O.Op:
    index = entry.get("index")
    ops = ops_code.effective_ops(pack)
    if index is None or not 0 <= index < len(ops):
        raise PackError("the pack's copy has no such operation")
    spec = O.rename_values(ops[index], record.get("renames", {})) if record.get("renames") else ops[index]
    op = O.build_op(O.resolve_refs(spec, record.get("allocations", {})), index, pack.game)
    op.pack = pack
    if op.kind != entry["kind"] or op.target != entry["target"]:
        raise PackError("the pack's copy does not match what was installed")
    return op


def _patch_users(project, installed: dict[str, Any], pack_id: str) -> dict[str, tuple[str, Pack, int]]:
    """Game Code patch id -> (pack id, its saved pack, the op's index) for the other installed packs that list
    it, the first in install order."""
    users: dict[str, tuple[str, Pack, int]] = {}
    for other in installed:
        if other == pack_id:
            continue
        try:
            copy = read_pack(I.backup_root(project, other) / "pack.tcontent")
        except (OSError, PackError):
            continue
        for index, spec in enumerate(ops_code.effective_ops(copy)):
            if spec.get("kind") == ops_code.PATCH_KIND and spec.get("id"):
                users.setdefault(spec["id"], (other, copy, index))
    return users


def _hand_over(entry: dict[str, Any], users: dict[str, tuple[str, Pack, int]], handover: dict[str, list]) -> Optional[str]:
    """Give ``entry`` (a patch this pack owns) to the first other pack that lists it; returns that pack's id."""
    user = users.get(entry["target"])
    if user is None:
        return None
    other, _copy, index = user
    handover.setdefault(other, []).append({"kind": entry["kind"], "target": entry["target"], "index": index,
                                           "undo": entry.get("undo", {})})
    return other


def prepare_remove(project, pack_id: str, *, state: Optional[O.State] = None,
                   updating: bool = False) -> RemovalPlan:
    installed = I.installed_packs(project)
    record = installed.get(pack_id)
    if record is None:
        raise PackError(f"{pack_id} is not installed in this project.")
    state = state or O.State(project)
    problems = [] if updating else [f"{other} needs {pack_id}: remove it first."
                                    for other, r in installed.items() if pack_id in r.get("requires", [])]
    root = I.backup_root(project, pack_id)
    try:
        pack = read_pack(root / "pack.tcontent") if (root / "pack.tcontent").is_file() else None
    except PackError:
        pack = None
    files_record = record.get("files", {})
    unchanged = {rel for rel, f in files_record.items() if _sha(state.read(rel)) == f["after_sha1"]}
    users = _patch_users(project, installed, pack_id)
    handover: dict[str, list[dict[str, Any]]] = {}
    shared = [e for e in record.get("ops", []) if e["kind"] == ops_code.PATCH_KIND and e["target"] in users
              and e.get("undo", {}).get("action") == "applied"]
    for entry in shared:     # restoring these files' before-bytes would turn the shared patch off
        unchanged -= set(entry.get("files", []))

    items: list[RemovedOp] = []
    for entry in reversed(record.get("ops", [])):
        kind, target, touched = entry["kind"], entry["target"], entry.get("files", [])
        if entry in shared:
            other = _hand_over(entry, users, handover)
            items.append(RemovedOp(kind, target, KEPT, f"{other} uses it too"))
            continue
        if all(rel in unchanged for rel in touched):
            items.append(RemovedOp(kind, target, RESTORED))
            continue
        if kind == "file":
            items.append(RemovedOp(kind, target, KEPT, "the file was edited since the install"))
            continue
        if pack is None:
            items.append(RemovedOp(kind, target, KEPT, "the saved copy of the pack is missing"))
            continue
        try:
            op = _op_of(pack, record, entry)
            if not op.still_ours(state, entry.get("undo", {})):
                items.append(RemovedOp(kind, target, KEPT, "edited since the install"))
                continue
            op.revert(state, entry.get("undo", {}))
        except (PackError, ValueError, KeyError, IndexError) as exc:
            items.append(RemovedOp(kind, target, KEPT, str(exc)))
            continue
        items.append(RemovedOp(kind, target, REVERTED, "undone in a file edited since"))

    for rel in sorted(unchanged):
        before_sha = files_record[rel]["before_sha1"]
        if before_sha is None:
            state.delete(rel)
            continue
        saved = root / "before" / rel
        data = saved.read_bytes() if saved.is_file() else None
        if _sha(data) != before_sha:
            problems.append(f"The saved copy of {rel} from before the install is missing or damaged.")
            continue
        state.write(rel, data)
    for entry in record.get("inherited", []):     # patches this pack took over from packs removed earlier
        other = _hand_over(entry, users, handover)
        if other is not None:
            items.append(RemovedOp(entry["kind"], entry["target"], KEPT, f"{other} uses it too"))
            continue
        try:
            op = O.build_op({"kind": entry["kind"], "id": entry["target"]}, entry.get("index", 0), record.get("game", "por"))
            op.revert(state, entry.get("undo", {}))
        except (PackError, ValueError, KeyError) as exc:
            items.append(RemovedOp(entry["kind"], entry["target"], KEPT, str(exc)))
            continue
        items.append(RemovedOp(entry["kind"], entry["target"], REVERTED, "inherited from a pack removed earlier"))
    bases = {rel: state.read(rel) for rel in files_record}
    return RemovalPlan(pack_id, items, problems, state, bases, handover)


def give_over(records: dict[str, Any], plan: RemovalPlan) -> None:
    """Write ``plan``'s handed-over Game Code patches into the inheriting packs' records."""
    for other, entries in plan.handover.items():
        if other in records:
            mine = records[other].setdefault("inherited", [])
            mine += [e for e in entries if e["target"] not in {m["target"] for m in mine}]


def remove(project, plan: RemovalPlan) -> list[str]:
    """Commit ``plan``: write the restored files, drop the pack from ``installed_packs.json``. Returns the game
    files written or deleted."""
    if not plan.ok:
        raise PackError("The pack cannot be removed as planned:\n" + plan.summary())
    from ..project_transaction import commit

    files = files_of(project)
    changes = []
    for rel, (_before, after) in plan.changes.items():
        target = files.target(rel)
        changes.append(I._Change(target, I._existing(target), after))
    records = I.installed_packs(project)
    records.pop(plan.pack_id, None)
    give_over(records, plan)
    record = Path(project.directory) / I.RECORD_FILE
    changes.append(I._Change(record, I._existing(record), I.records_bytes(records)))
    commit(project.directory, changes)
    for rel in plan.changes:
        files.note_written(rel)
    plan.finish(project, files)
    return sorted(set(plan.changes) | set(plan.deletions))


def prepare_update(project, pack: Pack, resolutions: Optional[dict[str, str]] = None) -> I.InstallPlan:
    """Plan replacing the installed version of ``pack.id`` with ``pack``: the old version is removed in memory,
    then ``pack`` is planned on top. :func:`.install.install` commits both."""
    state = O.State(project)
    removal = prepare_remove(project, pack.id, state=state, updating=True)
    plan = I.prepare(project, pack, resolutions, state=state)
    plan.removal = removal
    plan.problems[:0] = removal.problems
    plan.deletions = state.deletions()
    return plan
