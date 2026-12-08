"""Summon spike (research/SUMMONER_PACK_PLAN.md, phase 0 S1/S2): Game Code ``unit.summon`` with test data.

Chapter 2, Hard. Ike gets SID_EVILEYE (skill 71, the Summon gate) and IID_SUMMON in his first slot. The test data
come from a small pack built here: IID_SUMMON (a Laguz Stone copy, so the item is usable), IID_PHANTOM (an Iron Axe
copy), JID_PHANTOM (a Fighter copy) and PID_PHANTOM (an Oscar copy of that class, named "Phantom").

* SU1: Ike uses Summon from the Item menu (A on Ike, A to stay, A Item, A on the first item, A Use). A
  PID_PHANTOM unit must appear in the player list next to him, at his level, in JID_PHANTOM, holding IID_PHANTOM,
  with no invalid memory access. The Phantom's state flags are recorded next to Ike's and another player
  unit's (does it come in able to act?).
"""
from __future__ import annotations

from .core import Check, Jump
from .ram_view import GameRam

CHECKS: list = []
UNIT_LIST, UNIT_STATE = 0x190, 0x1A0
UNIT_EXP = 0x19B           # after the level byte, as in the save (unit bytes 9/10)


def _pack():
    from fe_modding.content.pack import Pack
    ops = [
        {"kind": "game_code.patch", "id": "unit.summon"},
        {"kind": "text.add", "key": "MIID_SUMMON", "text": "Summon"},
        {"kind": "text.add", "key": "MH_I_SUMMON", "text": "Calls a Phantom to fight at your side."},
        {"kind": "item.add", "id": "IID_SUMMON", "copy_of": "IID_CHANGESTONE",
         "fields": {"miid": "MIID_SUMMON", "help_key": "MH_I_SUMMON", "uses": 1}},
        {"kind": "text.add", "key": "MIID_PHANTOM", "text": "Phantom Axe"},
        {"kind": "item.add", "id": "IID_PHANTOM", "copy_of": "IID_IRONAXE", "fields": {"miid": "MIID_PHANTOM"}},
        {"kind": "text.add", "key": "MJID_PHANTOM", "text": "Phantom"},
        {"kind": "class.add", "id": "JID_PHANTOM", "copy_of": "JID_FIGHTER", "fields": {"mjid": "MJID_PHANTOM"}},
        # a new class has no line in zdbx/jobList.dbx: without one the battle scene opens zu/.dbx and hangs
        {"kind": "job_line.set", "jid": "JID_PHANTOM", "code": "fig1"},
        {"kind": "text.add", "key": "MPID_PHANTOM", "text": "Phantom"},
        {"kind": "character.add", "id": "PID_PHANTOM", "copy_of": "PID_OSCAR",
         "fields": {"mpid": "MPID_PHANTOM", "jid": "JID_PHANTOM", "level": 1,
                    "aid_unpromoted": "", "aid_promoted": ""}},
    ]
    return Pack("summon-spike", "0.1", "por", "Summon spike test data", [], ops, [], {})


def fixture_summon(ctx):
    import shutil
    from pathlib import Path
    from fe_modding.content import install as I
    from fe_modding.formats import dispo
    plan = I.prepare(ctx.project, _pack())
    if plan.problems:
        raise RuntimeError(f"pack problems: {plan.problems}")
    I.install(ctx.project, plan)
    ctx._fe8 = None
    root = Path(ctx.project.directory) if hasattr(ctx.project, "directory") else Path(ctx.project.root)
    (root / "installed_packs.json").unlink(missing_ok=True)
    shutil.rmtree(root / "content_packs", ignore_errors=True)
    ctx.add_character_skill("PID_IKE", "SID_EVILEYE")
    field = dispo.FIELD
    docs = {n: d for n, d in ctx.dispos("bmap02").items() if n == "dispos_h.bin"}
    for doc in docs.values():
        ike = next(u for s in doc.sections for u in s.units if u[field["pid"]] == "PID_IKE")
        items = [ike[field[f"item{slot}"]] for slot in range(8)]
        kept = [i for i in items if i and i != "IID_SUMMON"][:7]
        for slot in range(8):
            ike[field[f"item{slot}"]] = (["IID_SUMMON"] + kept + [0] * 8)[slot]
    ctx.write_dispos("bmap02", docs)
    ctx.facts.update(summoner="PID_IKE")


def _unit_info(driver, game, unit):
    raw = driver.ram.read(unit.address + UNIT_LIST, 4)
    head = int.from_bytes(raw, "big")
    list_id = driver.ram.read(head + 8, 1)[0] if head else None
    state = int.from_bytes(driver.ram.read(unit.address + UNIT_STATE, 4), "big")
    exp = driver.ram.read(unit.address + UNIT_EXP, 1)[0]
    return {"pid": unit.pid, "jid": unit.jid, "tile": [unit.x, unit.y], "hp": unit.hp, "level": unit.level,
            "exp": exp, "items": [i[:2] for i in unit.items], "list": list_id, "state": hex(state)}


def play_summon(driver, facts):
    game = GameRam(driver.ram, driver.build.game_id)
    driver.to_player_phase(8)
    me = game.unit("PID_IKE")
    before = _unit_info(driver, game, me)
    others = [u for u in game.units() if u.pid != "PID_IKE" and not u.pid.startswith("PID_PHANTOM")]
    driver.snap("before")
    # A on Ike, A to stay, A on Items: the list opens on slot 0 (weapons first, as in RAM), so Down to the
    # Summon slot, then A on it and A on Use
    item, pid = facts.get("summon_item", "IID_SUMMON"), facts.get("phantom_pid", "PID_PHANTOM")
    slot = next(n for n, it in enumerate(me.items) if it[0] == item)
    steps = ["A", "A", "A"] + ["Down"] * slot + ["A", "A", "A"]
    phantom, presses = None, 0
    for press, button in enumerate(steps):
        driver.press(button, gap=2.0 if button == "A" else 0.6)
        presses += 1
        driver.snap(f"menu_{press}")
        phantom = next((u for u in game.units() if u.pid == pid), None)
        if phantom is not None:
            break
    # the Phantom warps in (deploy mode 3): snapshots and process names through the effect
    arrival = set()
    for n in range(8):
        driver.wait(0.5)
        driver.snap(f"arrive_{n}")
        arrival.update(driver.state().names)
    driver.snap("after")
    obs = {"ike_before": before, "presses": presses, "processes": sorted(driver.state().names),
           "arrival_processes": sorted(arrival)}
    phantom = next((u for u in game.units() if u.pid == pid), None)
    if phantom is not None:
        # can it act this turn? cursor from Ike's tile onto the Phantom, A (select), A (stay): a command menu
        # (E_Menu*) opens only for a unit that has not acted; B twice backs out
        dx, dy = phantom.x - me.x, phantom.y - me.y
        for button, count in (("Right" if dx > 0 else "Left", abs(dx)), ("Down" if dy > 0 else "Up", abs(dy))):
            for _ in range(count):
                driver.press(button, gap=0.6)
        driver.snap("on_phantom")
        driver.press("A", gap=2.0)
        driver.snap("phantom_selected")
        selected = sorted(driver.state().names)
        driver.press("A", gap=2.0)
        driver.snap("phantom_menu")
        obs["phantom_select_processes"] = selected
        obs["phantom_menu_processes"] = sorted(driver.state().names)
        driver.press("B", gap=1.0)
        driver.press("B", gap=1.0)
    obs["ike_after"] = _unit_info(driver, game, game.unit("PID_IKE"))
    obs["phantom"] = _unit_info(driver, game, phantom) if phantom else None
    mate = next((u for u in others if u.pid in ("PID_OSCAR", "PID_BOLE", "PID_BOYD", "PID_RHYS", "PID_TITANIA")), None)
    obs["mate"] = _unit_info(driver, game, mate) if mate else None
    return obs


def judge_summon(mod, _retail, facts):
    p = mod.get("phantom")
    if not p:
        return False, f"no Phantom after {mod.get('presses')} A presses; Ike {mod.get('ike_after')}"
    ike = mod["ike_before"]
    near = abs(p["tile"][0] - ike["tile"][0]) + abs(p["tile"][1] - ike["tile"][1])
    menu = [n for n in mod.get("phantom_menu_processes") or [] if n.startswith("E_Menu")]
    ok = (p["list"] == 0 and p["jid"] == "JID_PHANTOM" and p["level"] == ike["level"] and 1 <= near <= 2 and menu
          and (p["items"] or [[None]])[0][0] == "IID_PHANTOM" and not mod.get("invalid_accesses"))
    return bool(ok), (f"Phantom {p} ({near} tiles from Ike), command menu {menu}; Ike before {ike}, after {mod.get('ike_after')}; mate {mod.get('mate')}; "
                f"{len(mod.get('invalid_accesses') or [])} invalid accesses")


CHECKS.append(Check("SU1", "por", "Summon: Ike calls a Phantom next to him from the Item menu", [],
                    play=play_summon, judge=judge_summon, fixture=fixture_summon,
                    start=Jump(2), retail=False, minutes=8.0))


# -- SU2: enemy phase, death, a second Summon, chapter end ----------------------------------------------------------
#
# Turn 1: Ike summons; the Phantom is set to 1 HP in RAM and a bandit waits 3 tiles west (it walks in on its
# phase). The enemy phase plays. Turn 2: the Phantom, killed or not, must not be in the dead list (6); Ike
# summons again (a dead Phantom is created anew, a living one moves). A test event wins the chapter as turn 2's
# player phase ends; once chapter 3 is reached, no unit may be PID_PHANTOM.

LISTS = 0x802CA264          # eight 12-byte list heads (US): +0 first unit, units chained by +0x184
UNIT_HP = 0x1A8
WEST = (9, 17)


def fixture_lifecycle(ctx):
    from fe_modding import script_sources
    from tools.prepare_extended_flag_playtest import victory_source
    from .checks_laguz import _edit_dispos, _place, _sure_hits
    fixture_summon(ctx)
    _sure_hits(ctx)
    _edit_dispos(ctx, lambda field, _ike, bandit: _place(field, bandit, WEST))
    source = script_sources.load(ctx.project, script_sources.chapter_script(ctx.project, "02")).source
    # before_phase(turn 2) fires as turn 2 starts; on_phase(enemy) is polled once the enemies have moved
    win = victory_source(source, 2).replace('@on_phase(turn_from=1, turn_to=1, phase="enemy")',
                                            '@on_phase(turn_from=2, turn_to=2, phase="enemy")')
    assert "turn_from=2" in win, win
    ctx.append_chapter_script("02", win.replace("XftFinishAfterPlayerTurnOne", "SummonCheckWinTurnTwo"))


def _list_pids(driver, game, list_id: int) -> list:
    by_address = {u.address: u.pid for u in game.units()}
    head = int.from_bytes(driver.ram.read(LISTS + 12 * list_id, 4), "big")
    out, seen = [], set()
    while head and head not in seen and len(out) < 160:
        seen.add(head)
        out.append(by_address.get(head, hex(head)))
        head = int.from_bytes(driver.ram.read(head + 0x184, 4), "big")
    return out


TOMES = ("IID_FIRE", "IID_THUNDER", "IID_WIND", "IID_LIGHT")


def _use_summon(driver, game, label: str, obs: dict, pid: str = "PID_IKE", item: str = "IID_SUMMON",
                phantom: str = "PID_PHANTOM"):
    """A on ``pid`` (the cursor must be on it), A to stay, then Item, the Summon slot and Use. An enemy next to the
    unit (or in a tome's reach) puts Attack above Item."""
    me = game.unit(pid)
    slot = next(n for n, it in enumerate(me.items) if it[0] == item)
    reach = 2 if any(i[0] in TOMES for i in me.items) else 1       # a tome also strikes two tiles away
    enemies = [u for u in game.units() if u.hp and abs(u.x - me.x) + abs(u.y - me.y) <= reach
               and _list_id(driver, u) == 1]
    steps = ["A", "A"] + ["Down"] * (1 if enemies else 0) + ["A"] + ["Down"] * slot + ["A", "A"]
    obs[f"{label}_neighbours"] = [[u.pid, u.x, u.y, _list_id(driver, u)] for u in game.units()
                                  if u.hp and abs(u.x - me.x) + abs(u.y - me.y) == 1]
    driver.snap(f"{label}_before")
    for press, button in enumerate(steps):
        driver.press(button, gap=2.0 if button == "A" else 0.6)
        driver.snap(f"{label}_{press}")
        obs.setdefault(f"{label}_menu_trail", []).append([button, sorted(driver.state().names)])
    driver.wait(5)
    driver.snap(f"{label}_after")
    return next((u for u in game.units() if u.pid == phantom), None)


def _list_id(driver, unit):
    head = int.from_bytes(driver.ram.read(unit.address + UNIT_LIST, 4), "big")
    return driver.ram.read(head + 8, 1)[0] if head else None


def _cursor_to(driver, src, dst):
    dx, dy = dst.x - src.x, dst.y - src.y
    for button, count in (("Right" if dx > 0 else "Left", abs(dx)), ("Down" if dy > 0 else "Up", abs(dy))):
        for _ in range(count):
            driver.press(button, gap=0.6)


def _phase_watch(driver, frames: dict, seen: set, prefix: str):
    state = {"left": False}

    def back_to_player(st) -> bool:
        seen.update(st.names)
        state["left"] |= st.phase != 0
        if any(n.startswith(("E_BattleSubProc", "E_OnBt", "E_AttackSeq", "E_MuBattle", "E_Battle")) for n in st.names) \
                and frames.get(prefix, 0) < 12:
            driver.snap(f"{prefix}_{frames.get(prefix, 0):02d}")
            frames[prefix] = frames.get(prefix, 0) + 1
        return (state["left"] and st.turn >= 2 and st.phase == 0 and "E_BMapPlph" in st.names
                and not st.names & {"E_Menu", "E_PhaseChange"})
    return back_to_player


def _phantom_attack(driver, game, phantom, frames: dict) -> dict:
    """Turn 1, right after the Summon: the cursor goes from Ike to the Phantom, then A (select), A (stay), A
    (Attack), A (weapon), A (target) until a battle runs; battle frames as attack_00.. The bandit placed near the
    Phantom's tile is the only target."""
    import time
    ike = game.unit("PID_IKE")
    foes = {u.handle: (u.x, u.y, u.hp) for u in game.units() if _list_id(driver, u) == 1
            and abs(u.x - phantom.x) + abs(u.y - phantom.y) <= 2}
    before = _unit_info(driver, game, phantom)
    for stale in (driver.out / "shots").glob("attack_*.png"):
        stale.unlink()
    _cursor_to(driver, ike, phantom)
    driver.snap("attack_on_phantom")
    started, trail = False, []
    for press in range(8):
        driver.press("A", gap=1.5)
        driver.snap(f"attack_menu_{press}")
        names = driver.state().names
        trail.append(sorted(n for n in names if n.startswith(("E_Menu", "E_Attack", "E_Battle", "E_Sel"))))
        if any(n.startswith(("E_AttackSeq", "E_BattleSubProc")) for n in names):
            started = True
            break
    shots, deadline = 0, time.time() + 120 / driver.speed
    while started and time.time() < deadline:
        names = driver.state().names
        if not any(n.startswith(("E_AttackSeq", "E_BattleSubProc", "E_BattleFadeOut")) for n in names):
            break
        if shots < 14:
            driver.snap(f"attack_{shots:02d}")
            shots += 1
        if any(n.startswith(("E_LevelUp", "E_Lvup", "E_GrowUp", "E_Talk")) for n in names):
            driver.press("A", gap=1.0)
        time.sleep(0.7)
    driver.wait(3)
    driver.snap("attack_after")
    now = {u.handle: u for u in game.units()}
    me = now.get(phantom.handle)
    return {"started": started, "menu_trail": trail, "before": before,
            "after": _unit_info(driver, game, me) if me and me.pid == phantom.pid else None,
            "foes": [{"tile": [x, y], "hp_before": hp, "hp_after": now[h].hp if h in now else 0}
                     for h, (x, y, hp) in foes.items()]}


def play_lifecycle(driver, facts):
    game = GameRam(driver.ram, driver.build.game_id)
    item, pid = facts.get("summon_item", "IID_SUMMON"), facts.get("phantom_pid", "PID_PHANTOM")
    obs: dict = {"phantom_pid": pid}
    frames: dict = {}
    seen: set = set()
    driver.to_player_phase(8)
    first = _use_summon(driver, game, "t1", obs, item=item, phantom=pid)
    obs["t1_phantom"] = _unit_info(driver, game, first) if first else None
    obs["t1_ike_after"] = _unit_info(driver, game, game.unit("PID_IKE"))
    if first is None:
        return obs
    if facts.get("phantom_attacks"):
        obs["t1_attack"] = _phantom_attack(driver, game, first, frames)
        first = next((u for u in game.units() if u.pid == pid), None)
        if first is None:
            return obs
    elif not facts.get("phantom_keeps_hp"):
        driver.ram.write(first.address + UNIT_HP, bytes([1]))
    obs["t1_phantom_handle"] = first.handle
    # enemy phase 1
    driver.end_turns = True
    try:
        driver.until(_phase_watch(driver, frames, seen, "ep1"), 8, label="turn 2 player phase")
    finally:
        driver.end_turns = False
    driver.wait(3)
    t2 = next((u for u in game.units() if u.pid == pid), None)
    obs["t2_phantom"] = _unit_info(driver, game, t2) if t2 else None
    obs["t2_dead_list"] = _list_pids(driver, game, 6)
    obs["t2_player_list"] = _list_pids(driver, game, 0)
    obs["ep1_battles"] = sorted(n for n in seen if "Bt" in n or "Battle" in n or "Attack" in n)
    obs["t2_ike"] = _unit_info(driver, game, game.unit("PID_IKE"))
    driver.snap("t2_start")
    # second Summon
    again = _use_summon(driver, game, "t2", obs, item=item, phantom=pid)
    obs["t2_resummoned"] = _unit_info(driver, game, again) if again else None
    # the event wins the chapter as this player phase ends
    driver.end_turns = True
    try:
        def chapter3(st) -> bool:
            if st.chapter == 2:     # the last Phantom seen on chapter 2's map before the clear
                alive = next((u for u in game.units() if u.pid == pid), None)
                obs["last_ch2_phantom"] = _unit_info(driver, game, alive) if alive else None
            return st.chapter == 3 and "E_BMapPlph" in st.names
        driver.until(chapter3, 12, label="chapter 3")
    finally:
        driver.end_turns = False
    driver.wait(3)
    driver.snap("chapter3")
    obs["ch3_phantoms"] = [_unit_info(driver, game, u) for u in game.units() if u.pid == pid]
    obs["ch3_player_list"] = _list_pids(driver, game, 0)
    obs["ch3_reserve_list"] = _list_pids(driver, game, 5)
    obs["ch3_dead_list"] = _list_pids(driver, game, 6)
    obs["processes"] = sorted(seen)
    return obs


def judge_lifecycle(mod, _retail, facts):
    notes, ok = [], True
    t1 = mod.get("t1_phantom")
    if not t1:
        return False, "turn 1: no Phantom"
    t2 = mod.get("t2_phantom")
    died = t2 is None
    dead_list = mod.get("t2_dead_list") or []
    if mod.get("phantom_pid", "PID_PHANTOM") in dead_list:
        ok = False
    notes.append(f"enemy phase 1: Phantom {'died' if died else f'alive {t2}'}; battles {mod.get('ep1_battles')}; "
                 f"dead list {dead_list}")
    again = mod.get("t2_resummoned")
    if not again or again["list"] != 0:
        ok = False
    else:
        fresh = again["hp"] > 1
        notes.append(f"second Summon: {again} ({'new, full HP' if fresh else 'the same unit, still 1 HP'})")
        if died and not fresh:
            ok = False
    last = mod.get("last_ch2_phantom")
    notes.append(f"last Phantom on chapter 2's map: {last}")
    if not last or last["list"] not in (0, 5) or not last["hp"]:   # the clear moves player units to 5 first
        ok = False          # it must be alive when the chapter ends, or the clear hook is not what removed it
    left = mod.get("ch3_phantoms")
    if left is None or left:
        ok = False
    notes.append(f"chapter 3: Phantom units {left}, dead list {mod.get('ch3_dead_list')}, "
                 f"player list {len(mod.get('ch3_player_list') or [])}, reserve {len(mod.get('ch3_reserve_list') or [])}")
    if mod.get("invalid_accesses"):
        ok = False
    notes.append(f"{len(mod.get('invalid_accesses') or [])} invalid accesses")
    return ok, "; ".join(notes)


CHECKS.append(Check("SU2", "por", "Summon: enemy phase, Phantom death, second Summon, gone after the chapter", [],
                    play=play_lifecycle, judge=judge_lifecycle, fixture=fixture_lifecycle,
                    start=Jump(2), retail=False, minutes=30.0))


# -- SU6: next to laguz.items (both hook register_consumable_item_use_effects) -------------------------------------

def fixture_with_laguz_items(ctx):
    fixture_summon(ctx)
    ctx.set_code("laguz.items")


CHECKS.append(Check("SU6", "por", "Summon still works with laguz.items installed", [],
                    play=play_summon, judge=judge_summon, fixture=fixture_with_laguz_items,
                    start=Jump(2), retail=False, minutes=8.0))


# -- SU3: a second Summon while the Phantom lives moves it (same unit) -----------------------------------------------
#
# Turn 1: Ike summons, then Bole (given the gate skill and a Summon) summons too. The engine's spawn routine moves a
# unit already on the map with the same PID, so the Phantom must be the same unit slot, now next to Bole, still in
# the player list, with no second Phantom.

def fixture_two_summoners(ctx):
    from fe_modding.formats import dispo
    fixture_summon(ctx)
    ctx.add_character_skill("PID_BOLE", "SID_EVILEYE")
    field = dispo.FIELD
    docs = {n: d for n, d in ctx.dispos("bmap02").items() if n == "dispos_h.bin"}
    for doc in docs.values():
        bole = next(u for s in doc.sections for u in s.units if u[field["pid"]] == "PID_BOLE")
        kept = [bole[field[f"item{k}"]] for k in range(8)]
        kept = [i for i in kept if i and i != "IID_SUMMON"][:7]
        for k in range(8):
            bole[field[f"item{k}"]] = (["IID_SUMMON"] + kept + [0] * 8)[k]
    ctx.write_dispos("bmap02", docs)


def play_two_summoners(driver, facts):
    game = GameRam(driver.ram, driver.build.game_id)
    obs: dict = {}
    driver.to_player_phase(8)
    first = _use_summon(driver, game, "ike", obs)
    obs["first"] = _unit_info(driver, game, first) if first else None
    if first is None:
        return obs
    obs["first_slot"] = first.address
    ike, bole = game.unit("PID_IKE"), game.unit("PID_BOLE")
    obs["bole_before"] = _unit_info(driver, game, bole)
    _cursor_to(driver, ike, bole)
    driver.snap("on_bole")
    second = _use_summon(driver, game, "bole", obs, pid="PID_BOLE")
    phantoms = [u for u in game.units() if u.pid == "PID_PHANTOM"]
    obs["phantoms"] = [dict(_unit_info(driver, game, u), slot=u.address) for u in phantoms]
    obs["bole_after"] = _unit_info(driver, game, game.unit("PID_BOLE"))
    obs["invalid_now"] = len(driver.invalid_accesses())
    return obs


def judge_two_summoners(mod, _retail, facts):
    phantoms = mod.get("phantoms") or []
    first, bole = mod.get("first"), mod.get("bole_after")
    if not first or not bole:
        return False, f"first Phantom {first}, Bole {bole}"
    one = len(phantoms) == 1 and phantoms[0]["slot"] == mod.get("first_slot")
    p = phantoms[0] if phantoms else None
    near = p and abs(p["tile"][0] - bole["tile"][0]) + abs(p["tile"][1] - bole["tile"][1]) == 1
    acted = int(bole["state"], 16) & 1           # +0x1A0 bit 0: has acted
    ok = bool(one and near and p["list"] == 0 and acted and not mod.get("invalid_accesses"))
    return ok, (f"first Phantom {first}; after Bole's Summon {phantoms}; Bole {bole} (acted: {bool(acted)}); "
                f"Bole's neighbours {mod.get('bole_neighbours')}; {len(mod.get('invalid_accesses') or [])} invalid accesses")


CHECKS.append(Check("SU3", "por", "Summon: a second Summon moves the living Phantom next to the new summoner", [],
                    play=play_two_summoners, judge=judge_two_summoners, fixture=fixture_two_summoners,
                    start=Jump(2), retail=False, minutes=8.0))


# -- SU7: the real pack (G:/ROM/por_work/Test/summoner.tcontent) -------------------------------------------------------
#
# Ike becomes a Summoner (JID_SUMMONER: the gate skill comes from the class only) holding Thunder and Summon, with a
# little extra HP and Defence so the bandits cannot end the run. Then the SU2 lifecycle: summon, a bandit kills the
# 1-HP Phantom in enemy phase 1, summon again on turn 2, win after enemy phase 2, no Phantom in chapter 3.

REAL_PACK = "G:/ROM/por_work/Test/summoner.tcontent"


def fixture_real_pack(ctx, jid: str = "JID_SUMMONER", item: str = "IID_SUMMON", phantom: str = "PID_PHANTOM",
                      ike_def: int = 6, bandit_tile=WEST):
    import shutil
    from pathlib import Path
    from fe_modding.content import install as I
    from fe_modding.content.pack import read_pack
    from fe_modding.formats import dispo
    from fe_modding import script_sources
    from tools.prepare_extended_flag_playtest import victory_source
    from .checks_laguz import _edit_dispos, _place, _sure_hits
    plan = I.prepare(ctx.project, read_pack(Path(REAL_PACK).read_bytes()))
    if not plan.ok or plan.warnings:
        raise RuntimeError(f"pack plan: {plan.summary()}")
    I.install(ctx.project, plan)
    ctx._fe8 = None
    root = Path(ctx.project.directory)
    (root / "installed_packs.json").unlink(missing_ok=True)
    shutil.rmtree(root / "content_packs", ignore_errors=True)
    _sure_hits(ctx)
    ctx.set_character("PID_IKE", jid=jid, aid_unpromoted=None, aid_promoted=None)

    def edit(field, ike, bandit):
        if ike[field["jid"]]:
            ike[field["jid"]] = jid
        for slot in range(8):
            ike[field[f"item{slot}"]] = (["IID_THUNDER", item, "IID_VULNERARY"] + [0] * 8)[slot]
        ike[field["bonus_hp"]], ike[field["bonus_def"]] = 15, ike_def
        _place(field, bandit, bandit_tile)
    _edit_dispos(ctx, edit)
    source = script_sources.load(ctx.project, script_sources.chapter_script(ctx.project, "02")).source
    win = victory_source(source, 2).replace('@on_phase(turn_from=1, turn_to=1, phase="enemy")',
                                            '@on_phase(turn_from=2, turn_to=2, phase="enemy")')
    ctx.append_chapter_script("02", win.replace("XftFinishAfterPlayerTurnOne", "SummonCheckWinTurnTwo"))
    ctx.facts.update(summon_item=item, phantom_pid=phantom)
    del dispo


def play_real_pack(driver, facts):
    game = GameRam(driver.ram, driver.build.game_id)
    driver.to_player_phase(8)
    ike = game.unit("PID_IKE")
    first_info = _unit_info(driver, game, ike)
    first_info["skills"] = game.skills(ike)
    obs = play_lifecycle(driver, facts)
    obs["t1_ike"] = first_info
    return obs


def judge_real_pack(mod, retail, facts):
    ok, text = judge_lifecycle(mod, retail, facts)
    ike, phantom = mod.get("t1_ike") or {}, mod.get("t1_phantom") or {}
    # the fixture gives Ike's character no skill: the gate (skill 71) can only come from the JID_SUMMONER class
    # (GameRam.skills reads nothing for PoR units, so the skill list itself is not tested)
    gate = ike.get("jid") == "JID_SUMMONER"
    want = facts.get("phantom_jid", "JID_PHANTOM")
    right = phantom.get("jid") == want and phantom.get("level") == ike.get("level")
    return ok and gate and right, f"Ike {ike}; first Phantom {phantom}; {text}"


CHECKS.append(Check("SU7", "por", "Summoner pack: a Summoner (class skill) runs the whole Phantom lifecycle", [],
                    play=play_real_pack, judge=judge_real_pack, fixture=fixture_real_pack,
                    start=Jump(2), retail=False, minutes=30.0))


# -- SU8: a promoted summoner calls the promoted Phantom ------------------------------------------------------------

def fixture_promoted(ctx):
    fixture_real_pack(ctx, jid="JID_ARCHSUMMONER")


def judge_promoted(mod, _retail, facts):
    p, ike = mod.get("phantom"), mod.get("ike_before") or {}
    if not p:
        return False, f"no Phantom; Ike {mod.get('ike_after')}"
    held = [i[0] for i in p["items"]]
    ok = (ike.get("jid") == "JID_ARCHSUMMONER" and p["jid"] == "JID_PHANTOM2" and p["level"] == ike.get("level")
          and held == ["IID_PHANTOM", "IID_PHANTOM_B"] and p["list"] == 0 and not mod.get("invalid_accesses"))
    return ok, (f"Ike {ike} -> after {mod.get('ike_after')}; Phantom {p}; command menu "
                f"{[n for n in mod.get('phantom_menu_processes') or [] if n.startswith('E_Menu')]}; "
                f"{len(mod.get('invalid_accesses') or [])} invalid accesses")


CHECKS.append(Check("SU8", "por", "Summoner pack: an Archsummoner calls a Phantom Lord (axe and bow)", [],
                    play=play_summon, judge=judge_promoted, fixture=fixture_promoted,
                    start=Jump(2), retail=False, minutes=8.0))


# -- SU9 / SU10: the lance and bow Summon items ----------------------------------------------------------------------

def fixture_lance(ctx):
    fixture_real_pack(ctx, item="IID_SUMMON_L", phantom="PID_PHANTOM_L")
    ctx.facts.update(phantom_jid="JID_PHANTOM_L")


def fixture_bow(ctx):
    fixture_real_pack(ctx, item="IID_SUMMON_B", phantom="PID_PHANTOM_B")
    ctx.facts.update(phantom_jid="JID_PHANTOM_B")


def judge_bow(mod, _retail, facts):
    p, ike = mod.get("phantom"), mod.get("ike_before") or {}
    if not p:
        return False, f"no PID_PHANTOM_B; Ike {mod.get('ike_after')}"
    ok = (p["pid"] == "PID_PHANTOM_B" and p["jid"] == "JID_PHANTOM_B" and p["level"] == ike.get("level")
          and [i[0] for i in p["items"]] == ["IID_PHANTOM_B"] and p["list"] == 0 and not mod.get("invalid_accesses"))
    return ok, f"Phantom {p}; Ike {ike}; {len(mod.get('invalid_accesses') or [])} invalid accesses"


CHECKS.append(Check("SU9", "por", "Summoner pack: Lance Summon, whole lifecycle (death and clear past the first kind)",
                    [], play=play_real_pack, judge=judge_real_pack, fixture=fixture_lance,
                    start=Jump(2), retail=False, minutes=30.0))
CHECKS.append(Check("SU10", "por", "Summoner pack: Bow Summon calls a Phantom Archer", [],
                    play=play_summon, judge=judge_bow, fixture=fixture_bow, start=Jump(2), retail=False, minutes=8.0))


# -- SU11-SU13: the mage, tiger and hawk Summons in battle ------------------------------------------------------------
#
# A bandit waits next to the Phantom's tile; right after the Summon the Phantom attacks it, so the battle shows the
# ghost model casting Phantom Fire or striking with the claws or beak (enemy AI left a laguz Phantom alone). The
# tiger and hawk classes are beast forms with Formshift: their class must be the same after the battle (an action
# steps the gauge), on turn 2 and at the chapter's end (a form change swaps the class). Then the turn-2 Summon and
# the chapter clear as in SU2. Ike gets +25 Defence so no bandit can end the run.

FIGHT_KINDS = {
    "SU11": ("IID_SUMMON_M", "PID_PHANTOM_M", "JID_PHANTOM_M", ["IID_PHANTOM_M"], "Phantom Mage casts Phantom Fire"),

    "SU12": ("IID_SUMMON_T", "PID_PHANTOM_T", "JID_PHANTOM_T", ["IID_TIGERNAIL"], "Phantom Tiger stays transformed"),
    "SU13": ("IID_SUMMON_H", "PID_PHANTOM_H", "JID_PHANTOM_H", ["IID_HAWKBEAK"], "Phantom Hawk stays transformed"),
}


#: where the bandit waits: next to the Phantom's tile (12, 16), but two tiles away for the mage, whose Fire reaches it
#: while the bandit's axe cannot strike back (a level-2 Phantom Mage has 10 HP and every hit lands in these checks)
FIGHT_BANDIT = {"SU11": (11, 15)}


def _fixture_fight(cid):
    item, pid, jid, held, _ = FIGHT_KINDS[cid]

    def fixture(ctx):
        # the Phantom appears on (12, 16), north of Ike: the bandit waits north of that tile for its attack
        fixture_real_pack(ctx, item=item, phantom=pid, ike_def=25, bandit_tile=FIGHT_BANDIT.get(cid, (12, 15)))
        ctx.facts.update(phantom_jid=jid, phantom_items=held, phantom_attacks=True)
    return fixture


def judge_fight(mod, _retail, facts):
    want, held = facts["phantom_jid"], facts["phantom_items"]
    first, t2, last = mod.get("t1_phantom"), mod.get("t2_phantom"), mod.get("last_ch2_phantom")
    if not first:
        return False, "turn 1: no Phantom"
    notes, ok = [f"turn 1 Phantom {first}"], True
    if first["jid"] != want or [i[0] for i in first["items"]] != held:
        ok = False
    attack = mod.get("t1_attack") or {}
    after = attack.get("after")
    hurt = [f for f in attack.get("foes") or [] if f["hp_after"] < f["hp_before"]]
    notes.append(f"its attack: battle {attack.get('started')}, foes {attack.get('foes')}, Phantom after {after}")
    if not attack.get("started") or not hurt or not after or after["exp"] <= first["exp"]:
        ok = False          # the Phantom must have fought (and struck) in a battle of its own
    for label, unit in (("after its attack", after), ("turn 2", t2), ("turn 2 re-Summon", mod.get("t2_resummoned")),
                        ("chapter end", last)):
        if unit is not None and unit["jid"] != want:
            ok = False
            notes.append(f"{label}: class {unit['jid']}, not {want}")
    again = mod.get("t2_resummoned")
    if not again or again["list"] != 0:
        ok = False
    notes.append(f"enemy phase 1: Phantom {t2}; turn 2 Summon {again}; last on chapter 2 {last}")
    left = mod.get("ch3_phantoms")
    if left is None or left:
        ok = False
    notes.append(f"chapter 3 Phantoms {left}; {len(mod.get('invalid_accesses') or [])} invalid accesses")
    if mod.get("invalid_accesses"):
        ok = False
    return ok, "; ".join(notes)


for _cid, (_item, _pid, _jid, _held, _title) in FIGHT_KINDS.items():
    CHECKS.append(Check(_cid, "por", f"Summoner pack: {_title} (its own battle, turn-2 Summon, chapter clear)",
                        [], play=play_lifecycle, judge=judge_fight, fixture=_fixture_fight(_cid),
                        start=Jump(2), retail=False, minutes=30.0))


# -- SU14-SU16: the Phantoms' own weapon models (v0.6) ---------------------------------------------------------------
#
# Right after the Summon the Phantom attacks the bandit (as SU11), so the battle frames attack_*.png show its mixed,
# additive weapon model: the double-bladed spiked axe, the halberd, the bow with a blade on its grip. Only the first
# turn is played.

WEAPON_KINDS = {
    "SU14": ("IID_SUMMON", "PID_PHANTOM", "JID_PHANTOM", "IID_PHANTOM", (12, 15), "Phantom Axe"),
    "SU15": ("IID_SUMMON_L", "PID_PHANTOM_L", "JID_PHANTOM_L", "IID_PHANTOM_L", (12, 15), "Phantom Lance"),
    "SU16": ("IID_SUMMON_B", "PID_PHANTOM_B", "JID_PHANTOM_B", "IID_PHANTOM_B", (11, 15), "Phantom Bow"),
}


def _fixture_weapon(cid):
    item, pid, jid, weapon, tile, _ = WEAPON_KINDS[cid]

    def fixture(ctx):
        fixture_real_pack(ctx, item=item, phantom=pid, ike_def=25, bandit_tile=tile)
        ctx.facts.update(phantom_jid=jid, weapon=weapon)
    return fixture


def play_weapon(driver, facts):
    game = GameRam(driver.ram, driver.build.game_id)
    obs: dict = {}
    driver.to_player_phase(8)
    phantom = _use_summon(driver, game, "t1", obs, item=facts["summon_item"], phantom=facts["phantom_pid"])
    obs["t1_phantom"] = _unit_info(driver, game, phantom) if phantom else None
    if phantom is not None:
        obs["t1_attack"] = _phantom_attack(driver, game, phantom, {})
    return obs


def judge_weapon(mod, _retail, facts):
    first, attack = mod.get("t1_phantom"), mod.get("t1_attack") or {}
    if not first:
        return False, "no Phantom"
    hurt = [f for f in attack.get("foes") or [] if f["hp_after"] < f["hp_before"]]
    ok = ((first["items"] or [[None]])[0][0] == facts["weapon"] and attack.get("started") and bool(hurt)
          and not mod.get("invalid_accesses"))
    return ok, (f"Phantom {first}; battle {attack.get('started')}, foes {attack.get('foes')}; "
                f"{len(mod.get('invalid_accesses') or [])} invalid accesses; look at attack_*.png for the weapon")


for _cid, (*_, _title) in WEAPON_KINDS.items():
    CHECKS.append(Check(_cid, "por", f"Summoner pack v0.6: the {_title} model in battle", [],
                        play=play_weapon, judge=judge_weapon, fixture=_fixture_weapon(_cid),
                        start=Jump(2), retail=False, minutes=10.0))


# -- SU17: a bound weapon stays with its Phantom (Game Code item.bound) -----------------------------------------------
#
# The axe Phantom appears next to Ike. Its command menu (no enemy near: Item first, Trade second) is opened; the Item
# list's Phantom Axe action menu is shot (Trade and Discard must be greyed), then Trade with Ike: A on the Phantom Axe
# in the trade screen must not pick it up. Every step is shot; afterwards the Phantom must still hold the axe and
# Ike must not.

def play_bound(driver, facts):
    game = GameRam(driver.ram, driver.build.game_id)
    obs: dict = {}
    driver.to_player_phase(8)
    phantom = _use_summon(driver, game, "t1", obs, item=facts["summon_item"], phantom=facts["phantom_pid"])
    if phantom is None:
        return obs
    obs["phantom_before"] = _unit_info(driver, game, phantom)
    obs["ike_before"] = _unit_info(driver, game, game.unit("PID_IKE"))
    _cursor_to(driver, game.unit("PID_IKE"), phantom)
    trail = []

    def step(button, label, gap=1.5):
        driver.press(button, gap=gap)
        driver.snap(label)
        trail.append([label, button, sorted(n for n in driver.state().names if n.startswith(("E_", "M")))[:40]])

    # the Phantom stands next to Ike: its command menu reads Rescue, Items, Trade, Wait
    step("A", "b_select")
    step("A", "b_menu")
    step("Down", "b_menu_items", gap=0.8)
    step("A", "b_items")                # the item list, the Phantom Axe first
    step("A", "b_item_actions")         # its actions: (Un)equip, Trade, Drop
    for n, label in enumerate(("trade", "drop")):
        step("Down", f"b_item_actions_{label}", gap=0.8)
        step("A", f"b_item_actions_{label}_pick")   # a greyed entry does nothing
    for n in range(2):                  # back to the item list, then the command menu (cursor on Items)
        step("B", f"b_back{n}", gap=1.0)
    step("Down", "b_menu2_trade", gap=0.8)
    step("A", "b_trade_partner")        # choose a partner: Ike, the only one next to it
    step("A", "b_trade_screen")
    step("A", "b_trade_pick_axe")       # the Phantom Axe: refused
    step("Right", "b_trade_right", gap=0.8)
    step("A", "b_trade_drop")
    for n in range(4):
        step("B", f"b_trade_back{n}", gap=1.0)
    driver.wait(2)
    driver.snap("b_after")
    now = next((u for u in game.units() if u.pid == facts["phantom_pid"]), None)
    obs["phantom_after"] = _unit_info(driver, game, now) if now else None
    obs["ike_after"] = _unit_info(driver, game, game.unit("PID_IKE"))
    obs["trail"] = trail
    return obs


def judge_bound(mod, _retail, facts):
    after, ike = mod.get("phantom_after"), mod.get("ike_after") or {}
    if not after:
        return False, f"no Phantom after the menus: {mod.get('phantom_before')}"
    kept = any(i[0] == "IID_PHANTOM" for i in after["items"])
    ike_has = any(i[0] == "IID_PHANTOM" for i in ike.get("items") or [])
    return kept and not ike_has, (f"Phantom before {mod.get('phantom_before')}, after {after}; Ike after {ike}; "
                                   "look at b_item_actions*.png (Trade/Discard greyed) and b_trade_*.png")


def fixture_bound(ctx):
    fixture_real_pack(ctx, ike_def=25, bandit_tile=(4, 16))     # the bandit far away: no Attack entry
    ctx.facts.update(phantom_jid="JID_PHANTOM")


CHECKS.append(Check("SU17", "por", "Summoner pack v0.6: a Phantom cannot trade or discard its bound weapon", [],
                    play=play_bound, judge=judge_bound, fixture=fixture_bound,
                    start=Jump(2), retail=False, minutes=10.0))
