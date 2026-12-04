"""Laguz attack in human form (research/LAGUZ_HUMAN_ATTACK_PLAN.md): the laguz-human-attack.tcontent pack.

Chapter 2. The retail run of a check has the same units without the pack; the mod run installs the pack (the Game
Code row ``laguz.untransformed_attack`` and the ported battle and map clips).

* LH1: Ike in Lethe's human-form class (JID_BEAST_C/F, the leto model) attacks the bandit north of him.
* LH2: the same with the Animation option off: the attack plays on the map (the ported map clip).
* LH3: an enemy cat in human form attacks Ike on its phase.
* LH4: Ike attacks an enemy cat in human form, which counters.
* LH5: the same unit starts with a full gauge (transformed): the beast strike still works with the patch on.
* LH6: Ike (beorc) holding a Cat Nail still cannot attack with it.
"""
from __future__ import annotations

from .checks_ballista import BATTLE_ATTACKER, SHOT, play_enemy, play_safe  # noqa: F401
from .checks_code import BATTLE, attack_play
from .core import Check, Jump
from .ram_view import GameRam

PACK = "G:/ROM/por_work/Test/laguz-human-attack.tcontent"
START = (12, 17)            # Ike's start in bmap02
NORTH = (12, 16)            # the bandit moved next to him
WEST = (9, 17)              # open ground 3 tiles west: an enemy there walks in on its phase
BANDIT_START = (7, 16)
#: game option byte 0 (save options byte 0, unpack_battle_config_to_globals 0x801AB004): bits 0xC0 = Animation
#: (0 on, 1 off, 2 individual)
OPTIONS0 = 0x803307A4
MAP_BATTLE = BATTLE + SHOT + ("E_MuBattle", "E_MuAttack", "E_MapBattle", "E_MuBt")

CHECKS: list = []


def _install_pack(ctx):
    import shutil
    from pathlib import Path
    from fe_modding.content import install as I
    from fe_modding.content.pack import read_pack
    plan = I.prepare(ctx.project, read_pack(Path(PACK).read_bytes()))
    if plan.problems:
        raise RuntimeError(f"pack problems: {plan.problems}")
    I.install(ctx.project, plan)
    ctx._fe8 = None
    root = Path(ctx.project.directory) if hasattr(ctx.project, "directory") else Path(ctx.project.root)
    (root / "installed_packs.json").unlink(missing_ok=True)     # project records: the work tree is reused
    shutil.rmtree(root / "content_packs", ignore_errors=True)


def _sure_hits(ctx):
    """Every strike and the Iron Sword hit (a miss would hide whether the attack happened)."""
    from fe_modding.formats import fe8data
    data = ctx.fe8
    for item in ctx.data.items:
        if item.iid in ("IID_IRONSWORD", "IID_CATNAIL", "IID_TIGERNAIL", "IID_LIONNAIL"):
            data = fe8data.patch_item_field(data, item.index, "hit", 255)
    ctx.fe8 = data


def _edit_dispos(ctx, edit):
    from fe_modding.formats import dispo
    field = dispo.FIELD
    docs = {n: d for n, d in ctx.dispos("bmap02").items() if n == "dispos_h.bin"}
    for doc in docs.values():
        units = [u for s in doc.sections for u in s.units]
        ike = next(u for u in units if u[field["pid"]] == "PID_IKE")
        bandit = next(u for s in doc.sections if s.name.endswith("_first_h") for u in s.units
                      if u[field["pid"]] == "PID_BANDIT_MOU" and (u[field["pos_x"]], u[field["pos_y"]]) == BANDIT_START)
        edit(field, ike, bandit)
    ctx.write_dispos("bmap02", docs)


def _place(field, unit, tile):
    for key in ("pos", "pos2"):
        unit[field[f"{key}_x"]], unit[field[f"{key}_y"]] = tile


def setup_lethe(gauge: int = 0):
    """Ike in Lethe's human-form class (jobList gives JID_BEAST_C/F the ``leto`` battle model; no items: deployment
    creates the strike), the bandit north. A chapter without preparations deploys the army into the player slots, so
    a PID edit in the dispo is not what plays: Ike is, and the map cursor starts on him."""
    def setup(ctx):
        _sure_hits(ctx)
        ctx.set_character("PID_IKE", jid="JID_BEAST_C/F", aid_unpromoted=None, aid_promoted=None,
                          start_transform_gauge=gauge)

        def edit(field, ike, bandit):
            if ike[field["jid"]]:
                ike[field["jid"]] = "JID_BEAST_C/F"
            for slot in range(8):
                ike[field[f"item{slot}"]] = 0
            ike[field["laguz_gauge"]] = gauge
            ike[field["bonus_str"]] = 6         # a visible hit through the bandit's defence
            _place(field, bandit, NORTH)
        _edit_dispos(ctx, edit)
        ctx.facts.update(attacker="PID_IKE", tile=list(NORTH), gauge=gauge)
    return setup


def setup_enemy_cat(tile):
    """The bandit becomes a human-form cat (JID_BEAST_C, no items) on ``tile``; Ike keeps his sword."""
    def setup(ctx):
        _sure_hits(ctx)

        def edit(field, _ike, bandit):
            bandit[field["jid"]] = "JID_BEAST_C"
            for slot in range(8):
                bandit[field[f"item{slot}"]] = 0
            bandit[field["laguz_gauge"]] = 0
            bandit[field["bonus_str"]] = 6
            _place(field, bandit, tile)
        _edit_dispos(ctx, edit)
        ctx.facts.update(tile=list(tile))
    return setup


def setup_beorc_nail(ctx):
    _sure_hits(ctx)

    def edit(field, ike, bandit):
        for slot in range(8):
            ike[field[f"item{slot}"]] = "IID_CATNAIL" if slot == 0 else 0
        _place(field, bandit, NORTH)
    _edit_dispos(ctx, edit)
    ctx.facts.update(attacker="PID_IKE", tile=list(NORTH))


def play_attack(*, animations: bool = True):
    def play(driver, facts):
        game = GameRam(driver.ram, driver.build.game_id)
        driver.to_player_phase(8)
        me = game.unit(facts.get("attacker", "PID_IKE"))
        options = driver.ram.read(OPTIONS0, 1)[0]
        if not animations:
            driver.ram.write(OPTIONS0, bytes([(options & 0x3F) | 0x40]))
        info = {"attacker_jid": me.jid, "attacker_items": [i[:2] for i in me.items], "options0": options,
                "options0_now": driver.ram.read(OPTIONS0, 1)[0]}
        try:
            obs = attack_play(me.pid, tuple(facts["tile"]), battle=MAP_BATTLE, menu_shots=True)(driver, facts)
        except RuntimeError as exc:     # no battle is an answer here, not a crash
            obs = {"no_attack": str(exc)[:300], "battle_processes": [], "shot": str(driver.snap("after"))}
        obs.update(info)
        after = next((u for u in game.units() if u.handle == me.handle), None)
        obs["attacker_jid_after"] = after.jid if after else None
        # equipping a weapon moves it to slot 0: the item there afterwards is the one that fought
        obs["attacker_items_after"] = [i[:2] for i in after.items] if after else []
        return obs
    return play


def _lost(obs) -> int:
    return obs["before"]["target_hp"] - obs["target_hp_after"] if "before" in obs else 0


def _describe(obs) -> str:
    if "no_attack" in obs:
        return f"no attack ({obs['no_attack'][:140]})"
    scene = sorted(n for n in obs.get("battle_processes", []) if n.startswith(MAP_BATTLE))
    return (f"{obs.get('attacker_jid')} {obs.get('attacker_items')}: battle processes {scene}, target lost "
            f"{_lost(obs)} HP, attacker {obs['before']['attacker_hp']} -> {obs['after']['attacker_hp']} HP")


def judge_attacks(mod, retail, facts):
    attacked = "no_attack" not in mod and _lost(mod) > 0
    blocked = retail is None or "no_attack" in retail
    return attacked and blocked, f"pack: {_describe(mod)}; vanilla: {_describe(retail) if retail else 'not run'}"


def judge_map_attack(mod, retail, facts):
    ok, text = judge_attacks(mod, retail, facts)
    scene = any(n.startswith(("E_Battle", "E_BtlMain", "BattleProc")) for n in mod.get("battle_processes", []))
    return ok and not scene, (f"Animation option {mod.get('options0'):#x} -> {mod.get('options0_now'):#x}, "
                              f"battle scene {'played' if scene else 'not played'}; {text} (battle_*.png: the map clip)")


def judge_transformed(mod, _retail, facts):
    attacked = "no_attack" not in mod and _lost(mod) > 0
    return attacked, f"gauge {facts['gauge']}: class on the map {mod.get('attacker_jid')}; {_describe(mod)}"


def judge_beorc(mod, _retail, facts):
    if "no_attack" in mod:
        return True, f"Ike with a Cat Nail cannot attack ({mod['no_attack'][:160]})"
    # the jump gives Ike Iron Swords: he may still attack, but not with the strike (menu_2.png: Claw greyed out)
    fought = (mod.get("attacker_items_after") or [[None]])[0][0]
    return fought != "IID_CATNAIL", (f"Ike fought with {fought} (items after {mod.get('attacker_items_after')}); "
                                     f"{_describe(mod)}")


def judge_enemy_attacks(mod, retail, facts):
    def attacked(obs):
        return any(a[0] == obs.get("shooter_handle") for a in obs.get("attackers", []))

    def text(obs):
        return (f"cat attacked {attacked(obs)}, attackers {obs.get('attackers')}, ended on {obs.get('shooter_after')}, "
                f"Ike {obs['before']['ike_hp']} -> {obs['ike_hp_after']} HP")
    ok = attacked(mod) and mod["ike_hp_after"] < mod["before"]["ike_hp"] and (retail is None or not attacked(retail))
    return ok, f"pack: {text(mod)}; vanilla: {text(retail) if retail else 'not run'}"


def judge_counter(mod, retail, facts):
    def countered(obs):
        return "before" in obs and obs["after"]["attacker_hp"] < obs["before"]["attacker_hp"]

    def text(obs):
        if "before" not in obs:
            return f"no battle ({obs.get('no_attack', '')[:120]})"
        return (f"cat lost {_lost(obs)} HP, Ike {obs['before']['attacker_hp']} -> {obs['after']['attacker_hp']} HP")
    ok = countered(mod) and (retail is None or not countered(retail))
    return ok, f"pack: {text(mod)}; vanilla: {text(retail) if retail else 'not run'}"


CHECKS.append(Check("LH1", "por", "Pack: a human-form cat (Lethe's class) attacks (battle scene)", [],
                    play=play_attack(), judge=judge_attacks, setup=setup_lethe(), fixture=_install_pack,
                    start=Jump(2), minutes=8.0))
CHECKS.append(Check("LH2", "por", "Pack: a human-form cat attacks with animations off (map clip)", [],
                    play=play_attack(animations=False), judge=judge_map_attack, setup=setup_lethe(),
                    fixture=_install_pack, start=Jump(2), retail=False, minutes=8.0))
CHECKS.append(Check("LH3", "por", "Pack: an enemy cat in human form attacks on its phase", [],
                    play=play_enemy, judge=judge_enemy_attacks, setup=setup_enemy_cat(WEST),
                    fixture=_install_pack, start=Jump(2), minutes=10.0))
CHECKS.append(Check("LH4", "por", "Pack: an enemy cat in human form counters Ike", [],
                    play=play_safe(attack_play("PID_IKE", NORTH, battle=MAP_BATTLE, menu_shots=True)),
                    judge=judge_counter, setup=setup_enemy_cat(NORTH), fixture=_install_pack,
                    start=Jump(2), minutes=8.0))
CHECKS.append(Check("LH5", "por", "Pack: a transformed cat still attacks with its strike", [],
                    play=play_attack(), judge=judge_transformed, setup=setup_lethe(gauge=30),
                    fixture=_install_pack, start=Jump(2), retail=False, minutes=8.0))
CHECKS.append(Check("LH6", "por", "Pack: Ike (beorc) holding a Cat Nail still cannot attack", [],
                    play=play_attack(), judge=judge_beorc, setup=setup_beorc_nail, fixture=_install_pack,
                    start=Jump(2), retail=False, minutes=8.0))
