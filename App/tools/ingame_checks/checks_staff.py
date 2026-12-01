"""Game Code "Staves and status" rows on Radiant Dawn (US), seen in the Prologue.

DS1r/DS2r: the fixed-damage staff (``rd.staves.damage_staff``). Game Data gains an ``IID_DAMAGEROD`` item (a
copy of Sleep: rod, rank E, Might = the damage, range 1-Mag/2); Micaiah's class and Micaiah get an E staff
rank and the staff as her first item (Light goes); a goon stands north of her, as in K2r. The driver
presses A through the unit, Staff, the staff and the target. DS1r (Might 7) must take exactly 7 HP and leave
the goon alive; DS2r (Might 99) must kill it. Both are mod-only runs: retail has no effect for the ID.
"""
from __future__ import annotations

import time

from .core import Check, Jump
from .ram_view import GameRam

TILE = (10, 10)             # north of Micaiah's start (10, 11) on bmap0101
STAFF_PROCS = ("E_Rod", "E_Sleep", "E_Battle", "E_Exchange")


def setup_staff(might: int):
    def setup(ctx):
        from fe_modding.formats import dispo, fe10data
        from fe_modding.game_profile import files_root_of
        data = ctx.project.read_logical("game_data")
        items = fe10data.read_table(data, "item")
        sleep = next(r for r in items if r.id == "IID_SLEEP")
        data, index = fe10data.add_record(data, "item", sleep.index, "IID_DAMAGEROD")
        for key, value in (("rank", "E"), ("might", might), ("hit", 100), ("crit", 0), ("uses", 10),
                           ("range_min", 1), ("range_max", 255)):
            data = fe10data.patch_field(data, "item", index, key, value)
        data = fe10data.set_list(data, "item", index, "attributes", [])
        for kind, rid, key, rank in (("class", "JID_LIGHTMAGE", "weapon_ranks", "E"),
                                     ("class", "JID_LIGHTMAGE", "max_weapon_ranks", "A"),
                                     ("character", "PID_MICAIAH", "weapon_ranks", "E")):
            rec = next(r for r in fe10data.read_table(data, kind) if r.id == rid)
            ranks = rec.values[key]
            data = fe10data.patch_field(data, kind, rec.index, key, ranks[:11] + rank + ranks[12:])
        ctx.project.write_logical("game_data", data)
        path = files_root_of(ctx.project) / "zmap" / "bmap0101" / "dispos_h.bin"
        doc = dispo.parse_dispo(path.read_bytes())
        field = dispo.FIELD
        micaiah = next(u for s in doc.sections for u in s.units if u[field["pid"]] == "PID_MICAIAH")
        micaiah[field["item0"]] = "IID_DAMAGEROD"
        goon = [u for s in doc.sections if s.name.endswith("_teki_h") for u in s.units if u[field["pid"]] == "PID_GOON"][1]
        for key in ("pos", "pos2"):
            goon[field[f"{key}_x"]], goon[field[f"{key}_y"]] = TILE
        ctx.project.write_keeping_original(path, dispo.build_dispo(doc))
        ctx.set_code("rd.staves.damage_staff")
        ctx.facts["might"] = might
    return setup


def play_staff(driver, facts):
    game = GameRam(driver.ram, driver.build.game_id)
    driver.to_player_phase(8)
    target = next((u for u in game.units() if (u.x, u.y) == TILE), None)
    if target is None:
        driver.snap("no_target")
        raise RuntimeError(f"no unit on {TILE}: {[(u.pid, u.x, u.y) for u in game.units()]}")
    before = target.hp
    steps, seen, started = [], set(), False
    driver.snap("step_00")
    for step in range(1, 9):
        driver.press("A", gap=1.5)
        names = driver.state().names
        seen |= set(names)
        steps.append(sorted(names))
        driver.snap(f"step_{step:02d}")
        if any(n.startswith(STAFF_PROCS) for n in names):
            started = True
            break
    frame = 0
    deadline = time.time() + 120
    while time.time() < deadline:
        names = driver.state().names
        seen |= set(names)
        if frame < 30:
            driver.snap(f"use_{frame:03d}")
            frame += 1
        if any(n.startswith(("E_Talk", "E_LevelUp", "E_Lvup")) for n in names):
            driver.press("A", gap=1.0)
        if started and "E_BMapPlph" in names and not any(n.startswith(STAFF_PROCS) for n in names) and frame > 8:
            break
        time.sleep(0.4)
    time.sleep(3)
    after = next((u for u in game.units() if u.handle == target.handle), None)
    on_tile = [(u.pid, u.hp) for u in game.units() if (u.x, u.y) == TILE]
    return {"before": before, "after": after.hp if after else None, "on_tile": on_tile, "started": started,
            "steps": steps, "processes": sorted(seen), "shot": str(driver.snap("after"))}


def judge_wound(mod, retail, facts):
    might = facts["might"]
    lost = mod["before"] - (mod["after"] or 0)
    ok = mod["started"] and lost == might and (mod["after"] or 0) > 0
    return ok, f"goon {mod['before']} HP -> {mod['after']} (Might {might}); staff sequence seen: {mod['started']}"


def judge_kill(mod, retail, facts):
    gone = not mod["on_tile"] or all(hp == 0 for _, hp in mod["on_tile"])
    ok = mod["started"] and gone
    return ok, f"goon {mod['before']} HP -> {mod['after']}; left on the tile: {mod['on_tile']}"


CHECKS = [
    Check("DS1r", "rd", "Fixed-damage staff takes exactly its Might", ["Game Code: Staves and status (RD)"],
          play=play_staff, judge=judge_wound, setup=setup_staff(7), start=Jump("0101"), retail=False),
    Check("DS2r", "rd", "Fixed-damage staff kills a unit it brings to 0 HP", ["Game Code: Staves and status (RD)"],
          play=play_staff, judge=judge_kill, setup=setup_staff(99), start=Jump("0101"), retail=False),
]


# -- PS1r: poison damage and duration --------------------------------------------------------------------------
#
# Micaiah's Light gets the poison attribute, Might 0 and 255 hit; a goon stands north of her. The driver
# attacks with her, ends the turn and samples the goon's HP through the enemy
# phase: the first drop after the phase changes is the poison tick. The edited run sets the poison damage to
# a fixed 10 (minimum 10, one possible value) and the duration to 3; retail deals 1-3.

POISON_TILE = TILE          # north of Micaiah
POISON_DAMAGE, POISON_DURATION = 10, 3


def setup_poison(ctx):
    from fe_modding.formats import dispo, fe10data
    from fe_modding.game_profile import files_root_of
    data = ctx.project.read_logical("game_data")
    light = next(r for r in fe10data.read_table(data, "item") if r.id == "IID_LIGHT")
    for key, value in (("might", 0), ("hit", 255), ("crit", 0)):
        data = fe10data.patch_field(data, "item", light.index, key, value)
    data = fe10data.set_list(data, "item", light.index, "attributes", ["poison"])
    ctx.project.write_logical("game_data", data)
    path = files_root_of(ctx.project) / "zmap" / "bmap0101" / "dispos_h.bin"
    doc = dispo.parse_dispo(path.read_bytes())
    field = dispo.FIELD
    goon = [u for s in doc.sections if s.name.endswith("_teki_h") for u in s.units if u[field["pid"]] == "PID_GOON"][1]
    for key in ("pos", "pos2"):
        goon[field[f"{key}_x"]], goon[field[f"{key}_y"]] = POISON_TILE
    ctx.project.write_keeping_original(path, dispo.build_dispo(doc))


def fixture_poison(ctx):
    ctx.set_code("rd.poison.damage_minimum", POISON_DAMAGE)
    ctx.set_code("rd.poison.damage_values", 1)
    ctx.set_code("rd.poison.duration", POISON_DURATION)


def play_poison(driver, facts):
    game = GameRam(driver.ram, driver.build.game_id)
    driver.to_player_phase(8)
    target = next((u for u in game.units() if (u.x, u.y) == POISON_TILE), None)
    if target is None:
        driver.snap("no_target")
        raise RuntimeError(f"no unit on {POISON_TILE}: {[(u.pid, u.x, u.y) for u in game.units()]}")
    full = target.hp
    started = False
    for step in range(1, 9):
        driver.press("A", gap=1.5)
        driver.snap(f"step_{step:02d}")
        if any(n.startswith(("E_Battle", "E_Kiri", "E_BtlMain")) for n in driver.state().names):
            started = True
            break
    if not started:
        raise RuntimeError(f"no battle ({sorted(driver.state().names)})")
    deadline = time.time() + 180
    while time.time() < deadline:     # a battle quote (E_Talk) waits for A
        names = driver.state().names
        if any(n.startswith(("E_Talk", "E_LevelUp", "E_Lvup")) for n in names):
            driver.press("A", gap=1.0)
        elif "E_BMapPlph" in names and not any(n.startswith(("E_Battle", "E_Kiri", "E_BtlMain")) for n in names):
            break
        time.sleep(0.5)
    else:
        raise RuntimeError(f"battle did not end ({sorted(driver.state().names)})")
    time.sleep(2)

    def goon():
        return next((u for u in game.units() if u.handle == target.handle), None)
    hit = goon()
    poisoned = {"hp": hit.hp, "status": driver.ram.read(hit.address + 0x110, 4).hex()}
    driver.snap("after_attack")
    driver.press("WA", gap=0.9)
    driver.press("Up", gap=0.4)
    driver.press("A", gap=0.8)
    trace, phase_seen, deadline = [], None, time.time() + 60
    while time.time() < deadline:
        st = driver.state()
        u = goon()
        trace.append((round(time.time() % 1000, 1), st.phase, u.hp if u else None,
                      driver.ram.read(u.address + 0x110, 4).hex() if u else None))
        if st.phase != 0 and phase_seen is None:
            phase_seen = len(trace)
            driver.snap("enemy_phase")
        if st.phase == 0 and phase_seen is not None:
            break
        time.sleep(0.25)
    return {"full": full, "after_attack": poisoned, "trace": trace, "shot": str(driver.snap("after"))}


def _tick(obs):
    """The poison tick: the HP lost once the first drop of the enemy phase settles (the HP bar counts down in
    steps, so the first changed sample can be part way)."""
    hp = obs["after_attack"]["hp"]
    trace = [(t, now) for t, phase, now, _status in obs["trace"] if phase != 0 and now is not None]
    for i, (t, now) in enumerate(trace):
        if now != hp:
            settled = now
            for t2, later in trace[i + 1:]:
                if t2 - t > 1.0:
                    break
                settled = later
            return hp - settled
    return 0


def _counter(obs) -> int:
    """The poison counter after the hit: bits 13-15 of the unit's halfword at +0x110."""
    return int(obs["after_attack"]["status"][:4], 16) >> 13 & 7


def judge_poison(mod, retail, facts):
    r, m = _tick(retail), _tick(mod)
    cr, cm = _counter(retail), _counter(mod)
    # poisoned in the player phase (not the target's own): the game adds 1 to the duration
    ok = 1 <= r <= 3 and m == POISON_DAMAGE and cr == 5 + 1 and cm == POISON_DURATION + 1
    return ok, (f"poison tick: retail {r} HP (1-3), edited {m} (want {POISON_DAMAGE}); "
                f"poison counter after the hit: retail {cr} (want 6), edited {cm} (want {POISON_DURATION + 1})")


CHECKS.append(Check("PS1r", "rd", "Poison damage and duration settings", ["Game Code: Staves and status (RD)"],
                    play=play_poison, judge=judge_poison, setup=setup_poison, fixture=fixture_poison,
                    start=Jump("0101")))
