"""Carried ballistae (phase 0 of research/BALLISTA_PACK_PLAN.md): can a unit fire a ballista from its inventory?

Vanilla ballistae only exist as placed tile objects (``SetShooter``) that a ``SID_SHOOT`` unit fires with the
Shoot command; their ``sh`` property plays the shot on the map (``E_MuShoot`` / ``E_Shooter``). No unit ever
carries one. Chapter 2, vanilla files: Ike becomes a Sniper (bow S) holding ``IID_LONGARCH`` (hit 255) and the
bandit north of him stands 3 tiles away (the ballista's minimum range).

* BA1: Sniper (class skill SID_SHOOT) attacks with the carried ballista: menu, shot, damage, uses.
* BA2: the same with SID_SHOOT removed from the class: does the engine itself gate carried ``sh`` weapons?
* BA3: an enemy Sniper carrying a ballista (Might 1, so Ike survives) 3 tiles west of Ike: does the AI fire it?
* BA5: control, an enemy Sniper with a Steel Bow 2 tiles from Ike.
"""
from __future__ import annotations


from .checks_code import BATTLE, attack_play
from .core import Check, Jump
from .ram_view import GameRam

IKE_START = (12, 17)
BANDIT_START = (7, 16)
SHOT = ("E_MuShoot", "E_Shooter", "E_OnBt", "E_AttackSeq", "E_MuTraject")
ITEMS = 0x1CC
#: the battle context's attacker actor (CP_DATA_NOTES 3.4)
BATTLE_ATTACKER = 0x80330EAC

CHECKS: list = []


def _uses(raw_hex: str) -> list[int]:
    raw = bytes.fromhex(raw_hex)
    return [raw[ITEMS + 8 * slot + 4] for slot in range(8)]


def fixture_for(tile, *, shoot: bool = True, enemy: bool = False, sh: bool = True,
                item: str = "IID_LONGARCH", edits: dict | None = None):
    def fixture(ctx):
        from fe_modding.formats import dispo, fe8data
        arch = next(i for i in ctx.data.items if i.iid == "IID_LONGARCH")
        ctx.fe8 = fe8data.patch_item_field(ctx.fe8, arch.index, "hit", 255)
        if enemy:
            ctx.fe8 = fe8data.patch_item_field(ctx.fe8, arch.index, "might", 1)
        if edits:       # field edits on the carried item (range experiments)
            held = next(i for i in ctx.data.items if i.iid == item)
            for key, value in edits.items():
                ctx.fe8 = fe8data.patch_item_field(ctx.fe8, held.index, key, value)
        if not sh:      # keep longfar only: the siege-tome path
            props = [p for p in arch.properties if p and p != "sh"]
            ctx.fe8 = fe8data.patch_item_field(ctx.fe8, arch.index, "properties", props)
        ctx.set_class("JID_SNIPER", weapon_ranks="---S-----")
        if not shoot:
            ctx.set_class("JID_SNIPER", skill1=None)
        if enemy:       # an enemy's weapon rank comes from its person record too
            ctx.set_character("PID_BANDIT_MOU", weapon_ranks="---S-----")
        else:
            ctx.set_character("PID_IKE", jid="JID_SNIPER", aid_unpromoted="AID_ARCHER2",
                              aid_promoted="AID_ARCHER2", weapon_ranks="---S-----")
        docs = {n: d for n, d in ctx.dispos("bmap02").items() if n == "dispos_h.bin"}
        field = dispo.FIELD
        for doc in docs.values():
            units = [u for s in doc.sections if s.name.endswith("_first_h") for u in s.units]
            bandit = next(u for u in units if u[field["pid"]] == "PID_BANDIT_MOU"
                          and (u[field["pos_x"]], u[field["pos_y"]]) == BANDIT_START)
            for key in ("pos", "pos2"):
                bandit[field[f"{key}_x"]], bandit[field[f"{key}_y"]] = tile
            if enemy:
                bandit[field["jid"]] = "JID_SNIPER"
                for slot in range(8):
                    bandit[field[f"item{slot}"]] = item if slot == 0 else 0
            else:
                ike = next(u for s in doc.sections for u in s.units if u[field["pid"]] == "PID_IKE")
                if ike[field["jid"]]:
                    ike[field["jid"]] = "JID_SNIPER"
                for slot in range(8):
                    ike[field[f"item{slot}"]] = "IID_LONGARCH" if slot == 0 else (
                        ike[field[f"item{slot}"]] if slot > 1 else 0)
        ctx.write_dispos("bmap02", docs)
        ctx.facts.update(tile=list(tile), shoot=shoot, enemy=enemy, sh=sh, item=item, edits=edits or {})
    return fixture


def judge_carried(mod, _retail, facts):
    procs = mod.get("battle_processes", [])
    shot = sorted(n for n in procs if n.startswith(SHOT))
    scene = sorted(n for n in procs if n.startswith(BATTLE))
    lost = mod["before"]["target_hp"] - mod["target_hp_after"]
    before, after = _uses(mod["before"]["raw"]), _uses(mod["after"]["raw"])
    invalid = mod.get("invalid_accesses") or []
    ok = bool(shot) and lost > 0 and not invalid
    return ok, (f"SID_SHOOT {'kept' if facts.get('shoot') else 'removed'}: on-map shot processes {shot or 'none'}, "
                f"battle scene {scene or 'none'}, bandit lost {lost} HP, ballista uses {before[0]} -> {after[0]}, "
                f"{len(invalid)} invalid accesses (menu_*.png show the Attack menu)")


def judge_no_shoot(mod, retail, facts):
    ok, text = judge_carried(mod, retail, facts)
    return True, f"INFO (fires without SID_SHOOT: {ok}); {text}"


def play_no_shoot(driver, facts):
    try:
        return attack_play("PID_IKE", tuple(facts["tile"]), battle=BATTLE + SHOT, menu_shots=True)(driver, facts)
    except RuntimeError as exc:     # no shot is an answer here, not a crash
        return {"before": {"target_hp": 0, "raw": "00" * 0x280}, "target_hp_after": 0, "battle_processes": [],
                "after": {"raw": "00" * 0x280}, "no_attack": str(exc), "shot": str(driver.snap("after"))}


def judge_no_shoot_safe(mod, retail, facts):
    if "no_attack" in mod:
        return True, f"INFO: without SID_SHOOT the carried ballista did not fire ({mod['no_attack'][:200]})"
    return judge_no_shoot(mod, retail, facts)


def play_enemy(driver, facts):
    game = GameRam(driver.ram, driver.build.game_id)
    driver.to_player_phase(8)
    tile = tuple(facts["tile"])
    shooter = next(u for u in game.units() if (u.x, u.y) == tile)
    ike = game.unit("PID_IKE")
    before = {"ike_hp": ike.hp, "raw": game.record(shooter.address, game.layout.stride).hex()}
    driver.snap("before")
    seen: set = set()
    state = {"frame": 0, "left": False}
    attackers: set = set()

    def back_to_player(st) -> bool:
        seen.update(st.names)
        if any(n.startswith(("E_BattleSubProc", "E_OnBt", "E_AttackSeq")) for n in st.names):
            raw = driver.ram.read(BATTLE_ATTACKER + 0x198, 8)      # handle byte, ..., tile x/y at +6/+7
            attackers.add((raw[0], raw[6], raw[7]))
        state["left"] |= st.phase != 0
        if any(n.startswith(SHOT) for n in st.names) and state["frame"] < 20:
            driver.snap(f"battle_{state['frame']:03d}")
            state["frame"] += 1
        return state["left"] and st.phase == 0 and "E_BMapPlph" in st.names

    driver.end_turns = True
    try:
        driver.until(back_to_player, 6, label="enemy phase over")
    finally:
        driver.end_turns = False
    units = {u.handle: u for u in game.units()}
    me = units.get(shooter.handle)
    return {"before": before, "shooter_handle": shooter.handle, "attackers": sorted(attackers),
            "ike_hp_after": game.unit("PID_IKE").hp, "processes": sorted(seen),
            "shooter_after": me and [me.x, me.y],
            "after_raw": me and game.record(me.address, game.layout.stride).hex(),
            "shot": str(driver.snap("after"))}


def judge_enemy(mod, _retail, facts):
    shot = sorted(n for n in mod["processes"] if n.startswith(SHOT))
    uses_before = _uses(mod["before"]["raw"])[0]
    uses_after = _uses(mod["after_raw"])[0] if mod.get("after_raw") else None
    fired = any(a[0] == mod.get("shooter_handle") for a in mod.get("attackers", []))
    return fired, (f"attackers (handle, x, y) {mod.get('attackers')}, Sniper handle {mod.get('shooter_handle')}; enemy Sniper with a carried ballista on {facts['tile']}: shot processes {shot or 'none'}, "
                   f"its ballista uses {uses_before} -> {uses_after}, it ended on {mod.get('shooter_after')}, "
                   f"Ike {mod['before']['ike_hp']} -> {mod['ike_hp_after']} HP")


CHECKS.append(Check("BA1", "por", "A Sniper fires a ballista it carries", [],
                    play=attack_play("PID_IKE", (12, 14), battle=BATTLE + SHOT, menu_shots=True),
                    judge=judge_carried, fixture=fixture_for((12, 14)), start=Jump(2), retail=False, minutes=8.0))
CHECKS.append(Check("BA2", "por", "A Sniper without SID_SHOOT and a carried ballista", [],
                    play=play_no_shoot, judge=judge_no_shoot_safe, fixture=fixture_for((12, 14), shoot=False),
                    start=Jump(2), retail=False, minutes=8.0))
#: (12, 14) is Ruins (move cost 255 for every class): an enemy placed there never acts, so BA3 uses (9, 17)
CHECKS.append(Check("BA3", "por", "An enemy Sniper fires a carried ballista on its phase", [],
                    play=play_enemy, judge=judge_enemy, fixture=fixture_for((9, 17), enemy=True),
                    start=Jump(2), retail=False, minutes=10.0))
CHECKS.append(Check("BA5", "por", "Control: an enemy Sniper with a Steel Bow 2 tiles from Ike attacks", [],
                    play=play_enemy, judge=judge_enemy, fixture=fixture_for((12, 15), enemy=True, item="IID_STEELBOW"),
                    start=Jump(2), retail=False, minutes=10.0))



# -- placed ballistae for everyone (Game Code patch map.placed_ballista_anyone) ------------------------------------
#: a placed ballista on Ike's own tile (the turn-1 player-phase event adds it), the bandit 3 tiles north. Ike is a
#: Lord without SID_SHOOT. Retail run: patch off; mod run: patch on.
PLACED = (12, 17)
PLACED_TARGET = (9, 17)   # open ground; (12, 14) is Ruins, outside a placed ballista's range search
#: an enemy Fighter on a placed ballista 3 tiles west of Ike, with the shoot AI the Daein crews use
ENEMY_PLACED = (9, 17)
SHOOT_AI = "SEQ_ALLUNITATTACK100_SHOOT100"
PACK = "G:/ROM/por_work/Test/ballista.tcontent"


def _place_shooter(ctx, tile):
    from .checks_lessons import on_turn_one
    ctx.append_chapter_script(2, on_turn_one(f'SetShooter({tile[0]}, {tile[1]}, 4, "IID_LONGARCH")', "CheckShooter"))


def _move_bandit(ctx, tile, *, ai: str | None = None):
    from fe_modding.formats import dispo
    field = dispo.FIELD
    docs = {n: d for n, d in ctx.dispos("bmap02").items() if n == "dispos_h.bin"}
    for doc in docs.values():
        units = [u for s in doc.sections if s.name.endswith("_first_h") for u in s.units]
        bandit = next(u for u in units if u[field["pid"]] == "PID_BANDIT_MOU"
                      and (u[field["pos_x"]], u[field["pos_y"]]) == BANDIT_START)
        for key in ("pos", "pos2"):
            bandit[field[f"{key}_x"]], bandit[field[f"{key}_y"]] = tile
        if ai:
            bandit[field["seq_attack"]] = ai
    ctx.write_dispos("bmap02", docs)


def setup_placed_player(ctx):
    from fe_modding.formats import fe8data
    arch = next(i for i in ctx.data.items if i.iid == "IID_LONGARCH")
    ctx.fe8 = fe8data.patch_item_field(ctx.fe8, arch.index, "hit", 255)
    _place_shooter(ctx, PLACED)
    _move_bandit(ctx, PLACED_TARGET)
    ctx.facts.update(tile=list(PLACED_TARGET))


def setup_placed_enemy(ctx):
    from fe_modding.formats import fe8data
    arch = next(i for i in ctx.data.items if i.iid == "IID_LONGARCH")
    ctx.fe8 = fe8data.patch_item_field(ctx.fe8, arch.index, "might", 1)
    _place_shooter(ctx, ENEMY_PLACED)
    _move_bandit(ctx, ENEMY_PLACED, ai=SHOOT_AI)
    ctx.facts.update(tile=list(ENEMY_PLACED))


def fixture_patch(ctx):
    ctx.set_code("map.placed_ballista_anyone")


def play_safe(attack):
    def play(driver, facts):
        try:
            return attack(driver, facts)
        except RuntimeError as exc:
            return {"no_attack": str(exc)[:300], "battle_processes": [], "shot": str(driver.snap("after"))}
    return play


def _fired(obs) -> tuple[bool, list]:
    shot = sorted(n for n in obs.get("battle_processes", obs.get("processes", [])) if n.startswith(SHOT))
    return bool(shot), shot


def judge_placed_player(mod, retail, facts):
    fired, shot = _fired(mod)
    r_fired, r_shot = _fired(retail or {})
    lost = (mod["before"]["target_hp"] - mod["target_hp_after"]) if "before" in mod else 0
    ok = fired and not r_fired and lost > 0
    return ok, (f"patch on: shot processes {shot or 'none'}, bandit lost {lost} HP"
                f"{'' if 'no_attack' not in mod else ', ' + mod['no_attack']}; patch off: shot processes "
                f"{r_shot or 'none'}{'' if 'no_attack' not in (retail or {}) else ' (' + retail['no_attack'][:120] + ')'}")


def judge_placed_enemy(mod, retail, facts):
    def shooter_fired(obs):
        return any(a[0] == obs.get("shooter_handle") for a in obs.get("attackers", [])) and _fired(obs)[0]
    ok = shooter_fired(mod) and not shooter_fired(retail)
    return ok, (f"patch on: Fighter fired the placed ballista {shooter_fired(mod)}, shot {_fired(mod)[1] or 'none'}, "
                f"ended on {mod.get('shooter_after')}, Ike {mod['before']['ike_hp']} -> {mod['ike_hp_after']}; "
                f"patch off: fired {shooter_fired(retail)}, shot {_fired(retail)[1] or 'none'}, ended on "
                f"{retail.get('shooter_after')}, Ike {retail['before']['ike_hp']} -> {retail['ike_hp_after']}")


CHECKS.append(Check("BP1", "por", "Patch: Ike (no SID_SHOOT) fires a placed ballista he stands on", [],
                    play=play_safe(attack_play("PID_IKE", PLACED_TARGET, battle=BATTLE + SHOT, menu_shots=True)),
                    judge=judge_placed_player, setup=setup_placed_player, fixture=fixture_patch,
                    start=Jump(2), minutes=8.0))
CHECKS.append(Check("BP2", "por", "Patch: an enemy Fighter (no SID_SHOOT) with the shoot AI fires a placed ballista", [],
                    play=play_enemy, judge=judge_placed_enemy, setup=setup_placed_enemy, fixture=fixture_patch,
                    start=Jump(2), minutes=10.0))


# -- the pack's own ballistae (ballista.tcontent) ------------------------------------------------------------------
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


def fixture_pack(jid: str, *, keep_shoot: bool = True):
    def fixture(ctx):
        from fe_modding.formats import dispo
        _install_pack(ctx)
        if not keep_shoot:
            ctx.set_class(jid, skill1=None)
        ctx.set_character("PID_IKE", jid=jid, aid_unpromoted="AID_ARCHER2", aid_promoted="AID_ARCHER2",
                          weapon_ranks="---S-----")
        _move_bandit(ctx, PLACED_TARGET)
        field = dispo.FIELD
        docs = {n: d for n, d in ctx.dispos("bmap02").items() if n == "dispos_h.bin"}
        for doc in docs.values():
            ike = next(u for s in doc.sections for u in s.units if u[field["pid"]] == "PID_IKE")
            if ike[field["jid"]]:
                ike[field["jid"]] = jid
            for slot in range(8):
                ike[field[f"item{slot}"]] = "IID_HANDBALLISTA" if slot == 0 else (
                    ike[field[f"item{slot}"]] if slot > 1 else 0)
        ctx.write_dispos("bmap02", docs)
        ctx.facts.update(tile=list(PLACED_TARGET), jid=jid, shoot=keep_shoot)
    return fixture


def judge_pack_fires(mod, _retail, facts):
    if "no_attack" in mod:
        return False, f"{facts['jid']} with the Hand Ballista did not attack: {mod['no_attack']}"
    return judge_carried(mod, _retail, facts)


def judge_pack_blocked(mod, _retail, facts):
    if "no_attack" in mod:
        return True, f"{facts['jid']} without SID_SHOOT cannot attack with the Hand Ballista (shootonly): {mod['no_attack'][:160]}"
    fired, shot = _fired(mod)
    return not fired, f"{facts['jid']} without SID_SHOOT: shot processes {shot or 'none'} (expected none)"


CHECKS.append(Check("PK1", "por", "Pack: a Ballistician fires the Hand Ballista", [],
                    play=play_safe(attack_play("PID_IKE", PLACED_TARGET, battle=BATTLE + SHOT, menu_shots=True)),
                    judge=judge_pack_fires, fixture=fixture_pack("JID_BALLISTICIAN"),
                    start=Jump(2), retail=False, minutes=8.0))
CHECKS.append(Check("PK2", "por", "Pack: a Sniper without SID_SHOOT cannot use the Hand Ballista", [],
                    play=play_safe(attack_play("PID_IKE", PLACED_TARGET, battle=BATTLE + SHOT, menu_shots=True)),
                    judge=judge_pack_blocked, fixture=fixture_pack("JID_SNIPER", keep_shoot=False),
                    start=Jump(2), retail=False, minutes=8.0))


# -- is a bow rank the remaining gate? (BP1/BP2 failed with the patch: no Shoot command, the AI found the shooter
#    but never fired) ----------------------------------------------------------------------------------------------
def fixture_patch_bow(jid: str, pid: str):
    def fixture(ctx):
        fixture_patch(ctx)
        ctx.set_class(jid, weapon_ranks=("D" if jid == "JID_RANGER" else "-") + "-" + (
            "D" if jid == "JID_FIGHTER" else "-") + "E-----")
        ctx.set_character(pid, weapon_ranks="---E-----" if pid != "PID_IKE" else "D--E-----")
    return fixture


CHECKS.append(Check("BP3", "por", "Patch + bow rank: Ike (Ranger with bow E, no SID_SHOOT) fires a placed ballista", [],
                    play=play_safe(attack_play("PID_IKE", PLACED_TARGET, battle=BATTLE + SHOT, menu_shots=True)),
                    judge=judge_placed_player, setup=setup_placed_player,
                    fixture=fixture_patch_bow("JID_RANGER", "PID_IKE"), start=Jump(2), minutes=8.0))
CHECKS.append(Check("BP4", "por", "Patch + bow rank: an enemy Fighter with bow E fires a placed ballista", [],
                    play=play_enemy, judge=judge_placed_enemy, setup=setup_placed_enemy,
                    fixture=fixture_patch_bow("JID_FIGHTER", "PID_BANDIT_MOU"), start=Jump(2), minutes=10.0))


# -- controls without the patch: does a SID_SHOOT unit fire the script-placed ballista at all? ------------------
def fixture_sniper_ike(ctx):
    from fe_modding.formats import dispo
    ctx.set_class("JID_SNIPER", weapon_ranks="---S-----")
    ctx.set_character("PID_IKE", jid="JID_SNIPER", aid_unpromoted="AID_ARCHER2", aid_promoted="AID_ARCHER2",
                      weapon_ranks="---S-----")
    field = dispo.FIELD
    docs = {n: d for n, d in ctx.dispos("bmap02").items() if n == "dispos_h.bin"}
    for doc in docs.values():
        ike = next(u for s in doc.sections for u in s.units if u[field["pid"]] == "PID_IKE")
        if ike[field["jid"]]:
            ike[field["jid"]] = "JID_SNIPER"
        for slot in range(8):
            ike[field[f"item{slot}"]] = 0 if slot < 2 else ike[field[f"item{slot}"]]   # no sword or bow
    ctx.write_dispos("bmap02", docs)


def fixture_sniper_bandit(ctx):
    from fe_modding.formats import dispo
    ctx.set_character("PID_BANDIT_MOU", weapon_ranks="---S-----")
    field = dispo.FIELD
    docs = {n: d for n, d in ctx.dispos("bmap02").items() if n == "dispos_h.bin"}
    for doc in docs.values():
        for s in doc.sections:
            for u in s.units:
                if u[field["pid"]] == "PID_BANDIT_MOU" and (u[field["pos_x"]], u[field["pos_y"]]) == ENEMY_PLACED:
                    u[field["jid"]] = "JID_SNIPER"
                    for slot in range(8):
                        u[field[f"item{slot}"]] = 0
    ctx.write_dispos("bmap02", docs)


def judge_control_player(mod, _retail, facts):
    fired, shot = _fired(mod)
    return fired, f"Sniper Ike on the placed ballista, no patch: shot {shot or 'none'}{'; ' + mod['no_attack'][:150] if 'no_attack' in mod else ''}"


def judge_control_enemy(mod, _retail, facts):
    fired = any(a[0] == mod.get("shooter_handle") for a in mod.get("attackers", []))
    return fired, (f"enemy Sniper (no weapon) on the placed ballista, shoot AI, no patch: fired {fired}, "
                   f"attackers {mod.get('attackers')}, ended on {mod.get('shooter_after')}, Ike {mod['before']['ike_hp']} -> {mod['ike_hp_after']}")


def _setup_then(setup, fixture):
    def both(ctx):
        setup(ctx)
        fixture(ctx)
    return both


CHECKS.append(Check("BC1", "por", "Control: Sniper Ike (SID_SHOOT) fires the script-placed ballista, no patch", [],
                    play=play_safe(attack_play("PID_IKE", PLACED_TARGET, battle=BATTLE + SHOT, menu_shots=True)),
                    judge=judge_control_player, fixture=_setup_then(setup_placed_player, fixture_sniper_ike),
                    start=Jump(2), retail=False, minutes=8.0))
CHECKS.append(Check("BC2", "por", "Control: an enemy Sniper with the shoot AI fires the script-placed ballista, no patch", [],
                    play=play_enemy, judge=judge_control_enemy, fixture=_setup_then(setup_placed_enemy, fixture_sniper_bandit),
                    start=Jump(2), retail=False, minutes=10.0))


# -- second round: judge by the placed ballista's own uses (tile objects at 0x8032BB58, 8 bytes each: x, y, type 7,
#    ?, item number, uses) and the target's HP. A placed shot runs under other process names, which the first
#    round missed even when the shot happened (BC1's screenshots show the forecast and the greyed-out shooter).
TILE_OBJECTS = 0x8032BB58


def shooter_uses(driver, tile) -> int | None:
    raw = driver.ram.read(TILE_OBJECTS, 8 * 64)
    for i in range(64):
        rec = raw[8 * i:8 * i + 8]
        if rec[2] == 7 and (rec[0], rec[1]) == tuple(tile):
            return rec[5]
    return None


def play_player_shot(shooter_tile, target_tile):
    def play(driver, facts):
        import time
        game = GameRam(driver.ram, driver.build.game_id)
        driver.to_player_phase(8)
        target = next(u for u in game.units() if (u.x, u.y) == tuple(target_tile))
        before = {"target_hp": target.hp, "uses": shooter_uses(driver, shooter_tile)}
        driver.snap("before")
        for press in range(5):              # select Ike, stay, first command, weapon, target
            driver.press("A", gap=1.5)
            driver.snap(f"menu_{press}")
        time.sleep(15)
        units = {u.handle: u for u in game.units()}
        after_target = units.get(target.handle)
        return {"before": before, "target_hp_after": after_target.hp if after_target else 0,
                "uses_after": shooter_uses(driver, shooter_tile), "shot": str(driver.snap("after"))}
    return play


def judge_player_shot(mod, retail, facts):
    def fired(o):
        return o["before"]["uses"] is not None and o["uses_after"] is not None and o["uses_after"] < o["before"]["uses"]
    text = lambda o: (f"placed ballista uses {o['before']['uses']} -> {o['uses_after']}, "
                      f"target HP {o['before']['target_hp']} -> {o['target_hp_after']}")
    if retail is None:
        return fired(mod), text(mod)
    return fired(mod) and not fired(retail), f"patch on: {text(mod)}; patch off: {text(retail)}"


def play_enemy_shot(driver, facts):
    tile = tuple(facts["tile"])
    driver.to_player_phase(8)
    uses = shooter_uses(driver, tile)
    obs = play_enemy(driver, facts)
    obs["uses_before"], obs["uses_after"] = uses, shooter_uses(driver, tile)
    return obs


def judge_enemy_shot(mod, retail, facts):
    def fired(o):
        return o.get("uses_before") is not None and o.get("uses_after") is not None and o["uses_after"] < o["uses_before"]
    text = lambda o: (f"placed ballista uses {o.get('uses_before')} -> {o.get('uses_after')}, shooter ended on "
                      f"{o.get('shooter_after')}, Ike {o['before']['ike_hp']} -> {o['ike_hp_after']}")
    if retail is None:
        return fired(mod), text(mod)
    return fired(mod) and not fired(retail), f"patch on: {text(mod)}; patch off: {text(retail)}"


CHECKS.append(Check("BP1b", "por", "Patch: Ike (Lord, no SID_SHOOT) fires a placed ballista (uses and HP)", [],
                    play=play_player_shot(PLACED, PLACED_TARGET), judge=judge_player_shot,
                    setup=setup_placed_player, fixture=fixture_patch, start=Jump(2), minutes=8.0))
CHECKS.append(Check("BP2b", "por", "Patch: an enemy Fighter (no SID_SHOOT) with the shoot AI fires a placed ballista (uses)", [],
                    play=play_enemy_shot, judge=judge_enemy_shot, setup=setup_placed_enemy, fixture=fixture_patch,
                    start=Jump(2), minutes=10.0))
CHECKS.append(Check("BC1b", "por", "Control: Sniper Ike fires the placed ballista, no patch (uses and HP)", [],
                    play=play_player_shot(PLACED, PLACED_TARGET), judge=judge_player_shot,
                    fixture=_setup_then(setup_placed_player, fixture_sniper_ike), start=Jump(2), retail=False, minutes=8.0))
CHECKS.append(Check("BC2b", "por", "Control: an enemy Sniper fires the placed ballista, no patch (uses)", [],
                    play=play_enemy_shot, judge=judge_enemy_shot,
                    fixture=_setup_then(setup_placed_enemy, fixture_sniper_bandit), start=Jump(2), retail=False, minutes=10.0))

#: The first-round placed-ballista checks judged by battle process names, which a placed shot does not use, and the
#: bow-rank variants answered a question that turned out not to exist. BP1b/BP2b/BC1b/BC2b replace them.
CHECKS[:] = [c for c in CHECKS if c.id not in {"BP1", "BP2", "BP3", "BP4", "BC1", "BC2"}]


# -- pack v0.2 map models: archer / sniper manning the ballista prop (ymu/ballistician, ymu/siegemaster) ----------
def fixture_map_models(jid: str, enemy_jid: str | None = None):
    """Ike in ``jid`` with the class's own map model (no character AIDs), the bandit 3 tiles away; with
    ``enemy_jid`` the bandit takes that class, so the other model shows in enemy colours on the same map."""
    def fixture(ctx):
        from fe_modding.formats import dispo
        fixture_pack(jid)(ctx)
        ctx.set_character("PID_IKE", jid=jid, aid_unpromoted=None, aid_promoted=None, weapon_ranks="---S-----")
        if enemy_jid:
            ctx.set_character("PID_BANDIT_MOU", aid_unpromoted=None, aid_promoted=None)
            field = dispo.FIELD
            docs = {n: d for n, d in ctx.dispos("bmap02").items() if n == "dispos_h.bin"}
            for doc in docs.values():
                bandit = next(u for s in doc.sections if s.name.endswith("_first_h") for u in s.units
                              if u[field["pid"]] == "PID_BANDIT_MOU"
                              and (u[field["pos_x"]], u[field["pos_y"]]) == tuple(PLACED_TARGET))
                bandit[field["jid"]] = enemy_jid
            ctx.write_dispos("bmap02", docs)
        ctx.facts.update(enemy_jid=enemy_jid)
    return fixture


def judge_map_model(mod, retail, facts):
    ok, detail = judge_pack_fires(mod, retail, facts)
    return ok, detail + "; look at before.png / menu_*.png / battle_*.png for the map models"


CHECKS.append(Check("MM1", "por", "Pack v0.2: Ballistician map model (player) fires at an enemy Siege Master map model", [],
                    play=play_safe(attack_play("PID_IKE", PLACED_TARGET, battle=BATTLE + SHOT, menu_shots=True)),
                    judge=judge_map_model, fixture=fixture_map_models("JID_BALLISTICIAN", "JID_SIEGEMASTER"),
                    start=Jump(2), retail=False, minutes=8.0))
CHECKS.append(Check("MM2", "por", "Pack v0.2: Siege Master map model (player) fires the Hand Ballista", [],
                    play=play_safe(attack_play("PID_IKE", PLACED_TARGET, battle=BATTLE + SHOT, menu_shots=True)),
                    judge=judge_map_model, fixture=fixture_map_models("JID_SIEGEMASTER"),
                    start=Jump(2), retail=False, minutes=8.0))


# -- pack v0.3 battle models: bal1 / bal2 (archer / sniper bodies without the bow, arrow and quiver) -----------------
#: a ballista shot plays on the map (``sh``), so the battle scene only shows the body in a bow fight: Ike in the class
#: (its own battle model, no character AIDs) shoots a Steel Bow at the bandit two tiles west; the scene's frames must
#: show one bow (the weapon model in hand) and no quiver on the back.
BOW_TARGET = (10, 17)


def fixture_battle_models(jid: str):
    def fixture(ctx):
        from fe_modding.formats import dispo, fe8data
        _install_pack(ctx)
        bow = next(i for i in ctx.data.items if i.iid == "IID_STEELBOW")
        ctx.fe8 = fe8data.patch_item_field(ctx.fe8, bow.index, "hit", 255)
        ctx.set_class(jid, weapon_ranks="---S-----")
        ctx.set_character("PID_IKE", jid=jid, aid_unpromoted=None, aid_promoted=None, weapon_ranks="---S-----")
        _move_bandit(ctx, BOW_TARGET)
        field = dispo.FIELD
        docs = {n: d for n, d in ctx.dispos("bmap02").items() if n == "dispos_h.bin"}
        for doc in docs.values():
            ike = next(u for s in doc.sections for u in s.units if u[field["pid"]] == "PID_IKE")
            if ike[field["jid"]]:
                ike[field["jid"]] = jid
            for slot in range(8):
                ike[field[f"item{slot}"]] = (["IID_STEELBOW"] + [0] * 8)[slot]
        ctx.write_dispos("bmap02", docs)
        ctx.facts.update(tile=list(BOW_TARGET), jid=jid)
    return fixture


def judge_battle_model(mod, _retail, facts):
    hit = mod.get("target_hp_after", 0) < mod.get("before", {}).get("target_hp", 0)
    return hit, (f"{facts['jid']} shot the bandit ({mod.get('before', {}).get('target_hp')} -> "
                 f"{mod.get('target_hp_after')} HP); look at battle_*.png: one bow, no quiver")


for _cid, _jid in (("BM1", "JID_BALLISTICIAN"), ("BM2", "JID_SIEGEMASTER")):
    CHECKS.append(Check(_cid, "por", f"Pack v0.3: {_jid[4:].title()} battle model shoots a bow (no quiver, one bow)",
                        [], play=attack_play("PID_IKE", BOW_TARGET, menu_shots=True), judge=judge_battle_model,
                        fixture=fixture_battle_models(_jid), start=Jump(2), retail=False, minutes=8.0))
