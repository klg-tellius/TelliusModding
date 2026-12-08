"""Series weapons (research/SERIES_WEAPONS_PLAN.md): the series-weapons.tcontent pack in real PoR fights.

Chapter 2. Ike takes a class that can wield the weapon under test, holds it in slot 0 with 255 hit and no
critical, and the bandit is moved to the weapon's range north of him (he starts on (12, 17)). The pack brings the
Game Code ``weapon.series``, ``weapon.nostr`` and ``weapon.knife_rank``, the Radiant Dawn models, icons and spells.

* SW1 reaver, SW2 no counter: a retail run with a Steel Sword of the same might and weight is the yardstick.
* SW3 Eclipse (half the target's HP, from 3 tiles), SW4 Sleep Sword (the bandit sleeps), SW5 the Devil Axe's
  backfire (the roll forced in RAM), which also shows the Devil Axe's own model (SW6).
* RT*: every Radiant Dawn tome with its ported spell, from 2 tiles. RS*: the wave swords from 2 tiles.
* RC*: the cards, thrown by Ike as a Ranger (no light rank: the ``anyone`` hook), played on the map.
* LS*: the laguz-strikes pack: Ike as a transformed cat (hawk for the talons), its innate strike set to each.
* RM*: a sample of the Radiant Dawn weapon models, one per weapon kind and every renamed model; RM10 the
  Falchion (the Awakening demo mod's model). The menu_*.png shots show the drawn and Radiant Dawn icons.
"""
from __future__ import annotations

from pathlib import Path

from .checks_code import BATTLE, attack_play, flat_magenta_frames
from .core import Check, Jump
from .ram_view import GameRam

PACK = "G:/ROM/por_work/Test/series-weapons.tcontent"
STRIKES = "G:/ROM/por_work/Test/laguz-strikes.tcontent"
BANDIT_START = (7, 16)
NEAR, TWO = (12, 16), (12, 15)
THREE = (9, 17)             # open ground 3 tiles west ((12, 14), 3 north, is no place for a unit)
#: a fight on the map (siege tome, a weapon with ``sh``): no battle scene, only these processes
ON_MAP = ("E_OnBt", "E_AttackSeq", "E_MuTraject", "E_MuBattle", "E_MuAttack", "E_MapBattle", "E_MuBt")
STATUS = 0x1A4              # unit +0x1A4: u16 status, sleep = 5 in bits 7-9 (as Deadeye writes it)

CHECKS: list = []


def _install_pack(ctx, pack: str = PACK):
    import shutil
    from fe_modding.content import install as I
    from fe_modding.content.pack import read_pack
    plan = I.prepare(ctx.project, read_pack(Path(pack).read_bytes()))
    if plan.problems:
        raise RuntimeError(f"pack problems: {plan.problems}")
    I.install(ctx.project, plan)
    ctx._fe8 = None
    ctx.drop_editor()
    root = Path(ctx.project.directory) if hasattr(ctx.project, "directory") else Path(ctx.project.root)
    (root / "installed_packs.json").unlink(missing_ok=True)     # project records: the work tree is reused
    shutil.rmtree(root / "content_packs", ignore_errors=True)


def _items(ctx, **fields_by_iid):
    """``_items(ctx, IID_X={"hit": 255})``: item fields patched in FE8Data."""
    from fe_modding.formats import fe8data
    data = ctx.fe8
    index = {i.iid: i.index for i in ctx.data.items}
    for iid, fields in fields_by_iid.items():
        for key, value in fields.items():
            data = fe8data.patch_item_field(data, index[iid], key, value)
    ctx.fe8 = data


def _dispo(ctx, ike_items, tile, bandit_items=None, jid=None):
    from fe_modding.formats import dispo
    field = dispo.FIELD
    docs = {n: d for n, d in ctx.dispos("bmap02").items() if n == "dispos_h.bin"}
    for doc in docs.values():
        bandit = next(u for s in doc.sections if s.name.endswith("_first_h") for u in s.units
                      if u[field["pid"]] == "PID_BANDIT_MOU"
                      and (u[field["pos_x"]], u[field["pos_y"]]) in (BANDIT_START, NEAR, TWO, THREE))  # setup may move him
        for key in ("pos", "pos2"):
            bandit[field[f"{key}_x"]], bandit[field[f"{key}_y"]] = tile
        if bandit_items is not None:
            for slot in range(8):
                bandit[field[f"item{slot}"]] = bandit_items[slot] if slot < len(bandit_items) else 0
        ike = next(u for s in doc.sections for u in s.units if u[field["pid"]] == "PID_IKE")
        if jid and ike[field["jid"]]:
            ike[field["jid"]] = jid
        for slot in range(8):
            ike[field[f"item{slot}"]] = ike_items[slot] if slot < len(ike_items) else 0
    ctx.write_dispos("bmap02", docs)


def _ike(ctx, jid, aid, ranks):
    """Ike as ``jid`` with rank string ``ranks`` on both the person and the class (an S-rank weapon needs both)."""
    ctx.set_character("PID_IKE", jid=jid, aid_unpromoted=aid, aid_promoted=aid, weapon_ranks=ranks)
    ctx.set_class(jid, weapon_ranks=ranks)


def wield(iid, tile, jid=None, aid=None, ranks=None, extra=None, bandit_items=None, items=None):
    """Fixture: the pack, Ike (as ``jid``) holding ``iid`` with 255 hit and no critical, the bandit on ``tile``."""
    def fixture(ctx):
        _install_pack(ctx)
        _items(ctx, **{iid: {"hit": 255, "crit": 0, **(extra or {})}}, **(items or {}))
        if jid:
            _ike(ctx, jid, aid, ranks)
        _dispo(ctx, [iid], tile, bandit_items, jid)
        ctx.facts.update(weapon=iid, tile=list(tile), jid=jid or "JID_RANGER")
    return fixture


# -- judging ------------------------------------------------------------------------------------------------------

def _lost(obs) -> int:
    return obs["before"]["target_hp"] - obs["target_hp_after"] if "before" in obs else 0


def _ike_lost(obs) -> int:
    return obs["before"]["attacker_hp"] - obs["after"]["attacker_hp"] if "before" in obs else 0


def _scene(obs) -> str:
    names = obs.get("battle_processes", [])
    if any(n.startswith(BATTLE) for n in names):
        return "battle scene"
    return "on the map" if any(n.startswith(ON_MAP) for n in names) else "no fight"


def _health(obs) -> tuple[bool, str]:
    magenta = flat_magenta_frames(obs) if "shot" in obs else 0
    invalid = obs.get("invalid_accesses") or []
    return not magenta and not invalid, f"{magenta} magenta frames, {len(invalid)} invalid accesses"


def _text(obs) -> str:
    if "error" in obs:
        return f"error {obs['error'][:200]}"
    if "before" not in obs:
        return f"no fight ({obs.get('no_attack', '')[:160]})"
    other = obs.get("hit_other_unit")
    aimed = f", aimed at {other['pid']} on {tuple(other['tile'])}" if other else ""
    return (f"{_scene(obs)}{aimed}: bandit {obs['before']['target_hp']} -> {obs['target_hp_after']} HP, "
            f"Ike {obs['before']['attacker_hp']} -> {obs['after']['attacker_hp']} HP; {_health(obs)[1]}")


def judge_fights(mod, _retail, facts, scene: str = "battle scene"):
    healthy, _ = _health(mod)
    ok = "before" in mod and _lost(mod) > 0 and _scene(mod) == scene and healthy
    return ok, f"{facts.get('jid')} with {facts.get('weapon')} from {facts.get('tile')}: {_text(mod)} (shots/battle_*.png)"


def judge_on_map(mod, retail, facts):
    return judge_fights(mod, retail, facts, scene="on the map")


# -- SW1 reaver: Ike's sword against the bandit's axe, the triangle reversed ----------------------------------------
#    Both runs: the bandit's Iron Axe hits; Ike's weapon has might 3, weight 10, 255 hit, no critical.

SAME = {"might": 3, "weight": 10, "hit": 255, "crit": 0}


def setup_steel(ctx):
    _items(ctx, IID_STEELSWORD=SAME, IID_IRONAXE={"hit": 255, "crit": 0})
    _dispo(ctx, ["IID_STEELSWORD"], NEAR, ["IID_IRONAXE"])
    ctx.facts.update(weapon="IID_STEELSWORD", tile=list(NEAR))


def fixture_reaver(iid):
    def fixture(ctx):
        _install_pack(ctx)
        _items(ctx, **{iid: SAME})
        _dispo(ctx, [iid], NEAR, ["IID_IRONAXE"])
        ctx.facts.update(weapon=iid)
    return fixture


def judge_reaver(mod, retail, facts):
    if retail is None or "before" not in mod or "before" not in retail:
        return False, f"pack: {_text(mod)}; vanilla: {_text(retail) if retail else 'not run'}"
    lost, taken = _lost(retail) - _lost(mod), _ike_lost(mod) - _ike_lost(retail)
    # sword vs axe is the sword's advantage (+1 Atk); the reaver reverses it to -1, both sides: 2 per strike
    ok = lost >= 2 and lost % 2 == 0 and taken >= 2 and taken % 2 == 0 and _health(mod)[0]
    return ok, (f"against an axe the Lancereaver dealt {lost} less and took {taken} more than a Steel Sword of the "
                f"same might (2 per strike: the advantage reversed); pack: {_text(mod)}; vanilla: {_text(retail)}")


CHECKS.append(Check("SW1", "por", "Pack: the Lancereaver reverses the triangle against an axe", [],
                    play=attack_play("PID_IKE", NEAR, battle=BATTLE, menu_shots=True), judge=judge_reaver,
                    setup=setup_steel, fixture=fixture_reaver("IID_LANCEREAVER"), start=Jump(2), minutes=8.0))


# -- SW2 no counter ------------------------------------------------------------------------------------------------

def judge_nocounter(mod, retail, facts):
    countered = retail is not None and _ike_lost(retail) > 0
    ok = "before" in mod and _lost(mod) > 0 and _ike_lost(mod) == 0 and countered and _health(mod)[0]
    return ok, (f"Shadow Edge: the bandit {'did not counter' if _ike_lost(mod) == 0 else 'countered'}; "
                f"pack: {_text(mod)}; vanilla (Steel Sword, the bandit must counter): {_text(retail) if retail else 'not run'}")


CHECKS.append(Check("SW2", "por", "Pack: a Shadow Edge attack gets no counter", [],
                    play=attack_play("PID_IKE", NEAR, battle=BATTLE, menu_shots=True), judge=judge_nocounter,
                    setup=setup_steel, fixture=fixture_reaver("IID_SHADOWEDGE"), start=Jump(2), minutes=8.0))


# -- SW3 Eclipse ---------------------------------------------------------------------------------------------------

def judge_eclipse(mod, _retail, facts):
    ok, text = judge_on_map(mod, _retail, facts)
    hp = mod["before"]["target_hp"] if "before" in mod else 0
    once = hp // 2
    twice = once + (hp - once) // 2        # the Bishop doubles: the second hit halves what is left
    return ok and _lost(mod) in (once, twice), f"expected {once} or {twice} damage (half of {hp}, halved twice); {text}"


CHECKS.append(Check("SW3", "por", "Pack: Eclipse halves the bandit's HP from 3 tiles", [],
                    play=attack_play("PID_IKE", THREE, battle=BATTLE + ON_MAP, menu_shots=True), judge=judge_eclipse,
                    fixture=wield("IID_ECLIPSE", THREE, "JID_BISHOP", "AID_BISHOP2", "-------S-"),
                    start=Jump(2), retail=False, minutes=8.0))


# -- SW4 Sleep Sword -----------------------------------------------------------------------------------------------

def status_play(tile=NEAR, target_hp: int = 80):
    """The attack, then the target's status; the target gets ``target_hp`` first so that it lives to show it."""
    def play(driver, facts):
        game = GameRam(driver.ram, driver.build.game_id)
        driver.to_player_phase(8)
        target = next((u for u in game.units() if (u.x, u.y) == tuple(tile)), None)
        if target is not None:
            driver.ram.write(target.address + game.layout.hp, bytes([target_hp]))
        obs = attack_play("PID_IKE", tile, battle=BATTLE, menu_shots=True)(driver, facts)
        target = next((u for u in game.units() if (u.x, u.y) == tuple(tile)), None)
        if target is not None:
            obs["target_status"] = int.from_bytes(driver.ram.read(target.address + STATUS, 2), "big")
        return obs
    return play


play_status = status_play()


def judge_sleep(mod, _retail, facts):
    ok, text = judge_fights(mod, _retail, facts)
    status = mod.get("target_status")
    asleep = status is not None and (status >> 7) & 7 == 5
    return ok and asleep, f"bandit status after {status if status is None else hex(status)} (sleep: 5 << 7); {text}"


CHECKS.append(Check("SW4", "por", "Pack: a Sleep Sword hit puts the bandit to sleep", [],
                    play=play_status, judge=judge_sleep,
                    fixture=wield("IID_SLEEPSWORD", NEAR, "JID_SWORDMASTER", "AID_SWORDER2", "S--------",
                                  extra={"might": 1}),
                    start=Jump(2), retail=False, minutes=8.0))


# -- SW5 / SW6 Devil Axe: the backfire roll forced in RAM ----------------------------------------------------------

def devil_roll_address(version: str = "GFEE01") -> int:
    """The ``bl roll_percent_chance`` of weapon.series' devil test."""
    from fe_modding.game_code import series_weapons as sw
    block, base, roll = sw.block(version), sw.TRK2[version], sw.ROLL[version]
    for off in range(0, len(block), 4):
        here = base + off
        if int.from_bytes(block[off:off + 4], "big") == 0x48000001 | ((roll - here) & 0x03FFFFFC):
            return here
    raise LookupError("no bl roll_percent_chance in the weapon.series block")


def play_devil(driver, facts):
    at = devil_roll_address(driver.build.game_id)
    facts["devil_roll_was"] = driver.ram.read(at, 4).hex()
    driver.ram.write(at, (0x38600001).to_bytes(4, "big"))          # li r3,1: the backfire always happens
    obs = attack_play("PID_IKE", NEAR, battle=BATTLE, menu_shots=True)(driver, facts)
    obs["devil_roll_at"], obs["devil_roll_was"] = hex(at), facts["devil_roll_was"]
    return obs


def judge_devil(mod, _retail, facts):
    healthy, health = _health(mod)
    ok = "before" in mod and _lost(mod) == 0 and _ike_lost(mod) > 0 and _scene(mod) == "battle scene" and healthy
    return ok, (f"roll at {mod.get('devil_roll_at')} (was {mod.get('devil_roll_was')}) forced: bandit should lose "
                f"nothing, Ike his own damage; {_text(mod)} (battle_*.png: the Devil Axe model, SW6)")


CHECKS.append(Check("SW5", "por", "Pack: the Devil Axe's backfire hurts its wielder (roll forced); its model shows", [],
                    play=play_devil, judge=judge_devil,
                    fixture=wield("IID_DEVILAXE", NEAR, "JID_WARRIOR", "AID_FIGHTER2", "--SS-----",
                                  bandit_items=["IID_IRONAXE"], items={"IID_IRONAXE": {"hit": 0}}),
                    start=Jump(2), retail=False, minutes=8.0))


# -- RT: Radiant Dawn tomes (ported spells), from 2 tiles ----------------------------------------------------------

LIGHT = ("JID_BISHOP", "AID_BISHOP2", "-------S-")
CASTERS = {"rod": LIGHT, "flame": ("JID_SAGE_F", "AID_MAGE2", "----S----"),
           "thunder": ("JID_SAGE_T", "AID_MAGE2", "-----S---"), "wind": ("JID_SAGE_W", "AID_MAGE2", "------S--")}
for cid, iid, element in (("RT1", "IID_THANY", "rod"), ("RT2", "IID_ELLIGHT", "rod"), ("RT3", "IID_VALAURA", "rod"),
                          ("RT4", "IID_CREIDDYLED", "rod"), ("RT5", "IID_CYMBELINE", "flame"),
                          ("RT6", "IID_GIGAFIRE", "flame"), ("RT7", "IID_GIGATHUNDER", "thunder"),
                          ("RT8", "IID_GIGAWIND", "wind")):
    CHECKS.append(Check(cid, "por", f"Pack: {iid[4:].title()} casts its ported Radiant Dawn spell", [],
                        play=attack_play("PID_IKE", TWO, battle=BATTLE + ON_MAP, menu_shots=True), judge=judge_fights,
                        fixture=wield(iid, TWO, *CASTERS[element]), start=Jump(2), retail=False, minutes=8.0))

# -- RS: swords with a ranged wave, from 2 tiles ---------------------------------------------------------------------

for cid, iid in (("RS1", "IID_WINDSWORD"), ("RS2", "IID_STORMSWORD"), ("RS3", "IID_ENLILSWORD"),
                 ("RS4", "IID_FLORETE"), ("RS5", "IID_ETTARD")):
    CHECKS.append(Check(cid, "por", f"Pack: {iid[4:].title()} sends its Radiant Dawn wave 2 tiles", [],
                        play=attack_play("PID_IKE", TWO, battle=BATTLE + ON_MAP, menu_shots=True), judge=judge_fights,
                        fixture=wield(iid, TWO, "JID_SWORDMASTER", "AID_SWORDER2", "S--------"),
                        start=Jump(2), retail=False, minutes=8.0))

# -- RC: cards, thrown by Ike as a Ranger (sword only): anyone may, the throw plays on the map --------------------

def judge_card(mod, _retail, facts):
    ok, text = judge_on_map(mod, _retail, facts)
    return ok, f"Ranger without a light rank (anyone): {text}"


for cid, iid, tile in (("RC1", "IID_SPECTERCARD", TWO), ("RC2", "IID_DEATHCARD", NEAR)):
    CHECKS.append(Check(cid, "por", f"Pack: Ike (no light rank) throws a {iid[4:].title()} on the map", [],
                        play=attack_play("PID_IKE", tile, battle=BATTLE + ON_MAP, menu_shots=True), judge=judge_card,
                        fixture=wield(iid, tile), start=Jump(2), retail=False, minutes=8.0))

# -- RM: Radiant Dawn weapon models --------------------------------------------------------------------------------

WARRIOR = ("JID_WARRIOR", "AID_FIGHTER2", "--SS-----")
SNIPER = ("JID_SNIPER", "AID_ARCHER2", "---S-----")
for cid, iid, tile, who in (
        ("RM1", "IID_CALADBORG", NEAR, ("JID_SWORDMASTER", "AID_SWORDER2", "S--------")),
        ("RM2", "IID_DRAGONKILLER", NEAR, ("JID_SWORDMASTER", "AID_SWORDER2", "S--------")),
        ("RM3", "IID_BRONZELANCE", NEAR, ("JID_HALBERDIER", "AID_SOLDIER2", "-S-------")),
        ("RM4", "IID_SILVERPOLEAXE", NEAR, WARRIOR),
        ("RM5", "IID_TARVOS", NEAR, WARRIOR),
        ("RM6", "IID_SILVERLONGBOW", THREE, SNIPER),
        ("RM7", "IID_LUGHNASAD", TWO, SNIPER),
        ("RM8", "IID_TAKHSH", NEAR, SNIPER),
        ("RM9", "IID_BEASTKILLER", NEAR, ("JID_ASSASSIN", "AID_THIEF2", "S--------")),
        ("RM10", "IID_FALCHION", NEAR, None)):      # the Awakening demo mod's model; Ike as he is (sword D)
    CHECKS.append(Check(cid, "por", f"Pack: {iid[4:].title()} fights with its Radiant Dawn model", [],
                        play=attack_play("PID_IKE", tile, battle=BATTLE + ON_MAP, menu_shots=True), judge=judge_fights,
                        fixture=wield(iid, tile, *(who or ())), start=Jump(2), retail=False, minutes=8.0))


# -- LS: laguz-strikes pack. Ike in Lethe's class with a full gauge (transformed on his phase); the transformed cat
#    classes get the strike under test as their innate weapon (the pack itself changes no class) ----------------

def _laguz_ike(ctx, human: str, gauge: int = 20):
    """Ike in a human-form laguz class with a full gauge (he transforms on his phase), the bandit north."""
    from .checks_laguz import NORTH, _edit_dispos, _place, _sure_hits
    _sure_hits(ctx)
    ctx.set_character("PID_IKE", jid=human, aid_unpromoted=None, aid_promoted=None, start_transform_gauge=gauge)

    def edit(field, ike, bandit):
        if ike[field["jid"]]:
            ike[field["jid"]] = human
        for slot in range(8):
            ike[field[f"item{slot}"]] = 0
        ike[field["laguz_gauge"]] = gauge
        ike[field["bonus_str"]] = 6
        _place(field, bandit, NORTH)
    _edit_dispos(ctx, edit)


#: human-form class -> the transformed classes whose innate strike the check swaps
CAT = ("JID_BEAST_C/F", ("JID_CAT", "JID_CAT/F"))
HAWK = ("JID_BIRD_HA", ("JID_HAWK",))


def strike_fixture(iid, tile, laguz=CAT, pack=STRIKES):
    def fixture(ctx):
        _install_pack(ctx, pack)
        human, beasts = laguz
        _laguz_ike(ctx, human)
        for jid in beasts:
            ctx.set_class(jid, innate_weapon=iid)
        _items(ctx, **{iid: {"hit": 255, "crit": 0}}, IID_IRONAXE={"hit": 255, "crit": 0})
        _dispo(ctx, [], tile, ["IID_IRONAXE"])
        ctx.facts.update(weapon=iid, tile=list(tile), jid=beasts[0], attacker="PID_IKE")
    return fixture


def judge_strike_drain(mod, _retail, facts):
    ok, text = judge_fights(mod, _retail, facts)
    healed = "before" in mod and mod["after"]["attacker_hp"] > mod["before"]["attacker_hp"]
    return ok and healed, f"Ike starts at 5 HP and must heal; {text}"


def judge_strike_nocounter(mod, _retail, facts):
    ok, text = judge_fights(mod, _retail, facts)
    return ok and _ike_lost(mod) == 0, f"the bandit (255-hit axe) must not counter; {text}"


def judge_strike_status(mod, _retail, facts, value=None):
    ok, text = judge_fights(mod, _retail, facts)
    status = mod.get("target_status")
    shown = status if status is None else hex(status)
    if value is None:
        return ok, f"bandit status after {shown} (poison: look at the map icon in after.png); {text}"
    return ok and status is not None and (status >> 7) & 7 == value, f"bandit status after {shown}; {text}"


def judge_talon(mod, _retail, facts):
    ok, text = judge_fights(mod, _retail, facts)   # the battle scene, the spell landing on the bandit
    return ok, f"a magic talon (Mag vs Res; menu_*.png shows the forecast Atk); {text}"


for cid, iid, tile in (("LS1", "IID_GALETALON", TWO), ("LS2", "IID_VOLTTALON", TWO), ("LS9", "IID_GALETALON", NEAR),
                        ("LS10", "IID_BLAZETALON", TWO), ("LS11", "IID_RADIANTTALON", TWO), ("LS12", "IID_SHADETALON", TWO)):
    reach = "2 tiles" if tile == TWO else "next to the bandit"
    CHECKS.append(Check(cid, "por", f"Strikes pack: a transformed hawk fights with {iid[4:].title()} from {reach}", [],
                        play=attack_play("PID_IKE", tile, battle=BATTLE + ON_MAP, menu_shots=True),
                        judge=judge_talon, fixture=strike_fixture(iid, tile, HAWK), start=Jump(2), retail=False,
                        minutes=8.0))

for cid, iid, tile, judge, play, hp in (
        ("LS3", "IID_FLAMENAIL", NEAR, judge_fights, None, None),
        ("LS4", "IID_VENOMNAIL", NEAR, judge_strike_status, status_play(NEAR), None),
        ("LS5", "IID_BRAVENAIL", NEAR, judge_fights, None, None),
        ("LS6", "IID_DRAINNAIL", NEAR, judge_strike_drain, None, 5),
        ("LS7", "IID_SHADOWNAIL", NEAR, judge_strike_nocounter, None, None),
        ("LS8", "IID_SLEEPNAIL", NEAR, lambda m, r, f: judge_strike_status(m, r, f, 5), status_play(NEAR), None)):
    CHECKS.append(Check(cid, "por", f"Strikes pack: a transformed cat fights with {iid[4:].title()}", [],
                        play=play or attack_play("PID_IKE", tile, battle=BATTLE + ON_MAP, menu_shots=True,
                                                 attacker_hp=hp),
                        judge=judge, fixture=strike_fixture(iid, tile), start=Jump(2), retail=False, minutes=8.0))

