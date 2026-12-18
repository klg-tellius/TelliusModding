"""Martial-arts pack (martial-arts.tcontent): gauntlets and the Brawler / Grappler classes.

Chapter 2, Ike as a Brawler next to the bandit moved north of him.

* MA0 (control): the same fight with the pack as shipped (no Model block: bare hands).
* MA1 (probe for gauntlet models): the Iron Gauntlets' battle table (kind 10, the claw set) is given a Model
  block naming the Steel Sword. Does the battle draw a weapon actor for a claw-kind table, in the Brawler's right
  hand (``_r_hand_``), and which way does it point? The pack itself ships no model (bare hands).

Result (Dolphin US, 2026-12-08): MA0 PASS (bandit 24 -> 2, bare-handed Brawler drawn, 0 invalid accesses); MA1
freezes on a black screen as the battle starts: a kind-10 table must not have a Model block.
"""
from __future__ import annotations

from .checks_code import attack_play
from .checks_laguz import NORTH, _edit_dispos, _place
from .core import Check, Jump

PACK = "G:/ROM/por_work/Test/laguz-weapons/martial-arts.tcontent"
PROBE_ITEM = "IID_IRONGAUNTLET"
PROBE_MODEL = "STEELSWORD"

CHECKS: list = []


def _install(ctx, model_for: dict[str, str] | None = None):
    import shutil
    from pathlib import Path
    from fe_modding.content import install as I
    from fe_modding.content.pack import read_pack
    pack = read_pack(Path(PACK).read_bytes())
    for op in pack.ops:
        if op.get("kind") == "battle_weapon.add" and op.get("item") in (model_for or {}):
            op["model"] = model_for[op["item"]]
    plan = I.prepare(ctx.project, pack)
    if plan.problems:
        raise RuntimeError(f"pack problems: {plan.problems}")
    I.install(ctx.project, plan)
    ctx._fe8 = None
    root = Path(ctx.project.directory) if hasattr(ctx.project, "directory") else Path(ctx.project.root)
    (root / "installed_packs.json").unlink(missing_ok=True)
    shutil.rmtree(root / "content_packs", ignore_errors=True)


def fixture_probe(ctx, models=None):
    from fe_modding.formats import fe8data
    _install(ctx, {PROBE_ITEM: PROBE_MODEL} if models is None else models)
    item = next(i for i in ctx.data.items if i.iid == PROBE_ITEM)
    ctx.fe8 = fe8data.patch_item_field(ctx.fe8, item.index, "hit", 255)
    ctx.set_character("PID_IKE", jid="JID_BRAWLER", aid_unpromoted=None, aid_promoted=None)

    def edit(field, ike, bandit):
        if ike[field["jid"]]:
            ike[field["jid"]] = "JID_BRAWLER"
        for slot in range(8):
            ike[field[f"item{slot}"]] = PROBE_ITEM if slot == 0 else 0
        _place(field, bandit, NORTH)
    _edit_dispos(ctx, edit)
    ctx.facts.update(attacker="PID_IKE", tile=list(NORTH), items=[PROBE_ITEM],
                     model=(PROBE_MODEL if models is None else models.get(PROBE_ITEM)))


def judge_probe(mod, _retail, facts):
    model = facts.get("model") or "none"
    before = mod.get("before", {}).get("target_hp", 0)
    after = mod.get("target_hp_after", 0)
    fought = "error" not in mod and after < before
    return fought, (f"Brawler struck with {PROBE_ITEM} (table model {model}): bandit {before} -> {after} HP, "
                    f"{len(mod.get('invalid_accesses') or [])} invalid accesses; look at battle_*.png for a sword "
                    f"in the right fist")


CHECKS.append(Check("MA0", "por", "Control: a Brawler strikes with Iron Gauntlets as the pack ships them (bare hands)",
                    [], play=attack_play("PID_IKE", NORTH, menu_shots=True), judge=judge_probe,
                    fixture=lambda ctx: fixture_probe(ctx, {}), start=Jump(2), retail=False, minutes=8.0))
CHECKS.append(Check("MA1", "por", "Probe: a claw-kind gauntlet table with a Model block draws a weapon in the fist",
                    [], play=attack_play("PID_IKE", NORTH, menu_shots=True), judge=judge_probe,
                    fixture=fixture_probe, start=Jump(2), retail=False, minutes=8.0))
