"""Operations on ``sys/main.dol``.

- ``game_code.item_rules``: installs the item-rules hook (:mod:`..game_code.item_restrictions`), which makes the
  game enforce the ``ItemRestrictionData`` rules an ``item.add`` / ``item.patch`` writes. Without it an unpatched
  game ignores the rules (anyone may wield the item). The installer adds this operation by itself to a Path of
  Radiance pack that writes a rule, so pack makers rarely list it. Removing the pack takes the hook out again only
  when no other rule is left in the project.
"""

from __future__ import annotations

from typing import Any

from ..formats import item_rules
from ..game_code import item_restrictions, versions
from ..game_code.dol import Dol, DolError
from . import ops as O
from .pack import PackError

MAIN_DOL = "sys/main.dol"
BOOT = "sys/boot.bin"
KIND = "game_code.item_rules"


def _boot_code(state: O.State) -> str | None:
    from ..games import retail_disc_id
    boot = state.read(BOOT)
    if not boot or len(boot) < 6:
        return None
    return retail_disc_id(boot[:6].decode("ascii", "replace"))


def _open(state: O.State) -> tuple[Dol, str]:
    data = state.require(MAIN_DOL)
    dol = Dol(data)
    ident = versions.identify(dol, _boot_code(state))
    if ident.version is None:
        raise PackError(ident.note or "This main.dol is not a supported Path of Radiance build.")
    return dol, ident.version.code


def _installed(dol: Dol) -> bool:
    try:
        return item_restrictions._section(dol) is not None
    except DolError:
        return False


class ItemRulesHook(O.Op):
    """``game_code.item_rules``: the main.dol hook that enforces item rules."""

    kind, target_kind = KIND, "game_code"

    @property
    def target(self) -> str:
        return "item_rules"

    def check(self, state: O.State) -> O.Outcome:
        try:
            dol, _version = _open(state)
        except (PackError, DolError) as exc:
            return O.Outcome(O.ERROR, str(exc))
        return O.Outcome(O.SKIP, "already installed") if _installed(dol) else O.Outcome(O.ADD)

    def apply(self, state: O.State, *, overwrite: bool = False) -> dict[str, Any]:
        dol, version = _open(state)
        if _installed(dol):
            return {}
        try:
            item_restrictions.install(dol, version)
        except DolError as exc:
            raise PackError(f"item-rules hook: {exc}") from exc
        state.write(MAIN_DOL, bytes(dol.data))
        return {"action": "added"}

    def still_ours(self, state: O.State, undo: dict[str, Any]) -> bool:
        try:
            return _installed(_open(state)[0])
        except (PackError, DolError):
            return False

    def revert(self, state: O.State, undo: dict[str, Any]) -> None:
        if undo.get("action") != "added":
            return
        ours = {spec.get("id") for spec in (self.pack.ops if self.pack else ())
                if spec.get("kind") in ("item.add", "item.patch") and spec.get("rule") is not None}
        rules = item_rules.read_item_rules(state.require(state.game_data_rel))
        if any(not rule.empty for iid, rule in rules.items() if iid not in ours):
            return      # another pack's or the user's rules still need it
        dol, version = _open(state)
        try:
            item_restrictions.uninstall(dol, version)
        except DolError as exc:
            raise PackError(f"item-rules hook: {exc}") from exc
        state.write(MAIN_DOL, bytes(dol.data))


def needs_hook(ops: list[dict[str, Any]], game: str) -> bool:
    """True for a Path of Radiance pack that writes an item rule but does not list the hook."""
    return (game == "por" and not any(spec.get("kind") == KIND for spec in ops)
            and any(spec.get("kind") in ("item.add", "item.patch") and spec.get("rule") is not None for spec in ops))


def effective_ops(pack) -> list[dict[str, Any]]:
    """The operations installing ``pack`` runs: its own, plus the item-rules hook when it needs one. Install and
    remove both index into this list."""
    ops = list(pack.ops)
    if needs_hook(ops, pack.game):
        ops.append({"kind": KIND})
    return ops


O.register(ItemRulesHook)
