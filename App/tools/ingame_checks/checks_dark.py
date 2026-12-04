"""Dark tomes with Radiant Dawn's ported spell effects (formats/effect_port.py), in a real PoR fight.

The edited files come from a project that already holds the tomes and the ported effects
(``DARK_PROJECT``'s ``output/files``). Chapter 2: Ike becomes a generic thunder mage (class, battle
animation, thunder rank S, SID_EQ_A for the tomes' ``eqA`` gate) holding one dark tome with 255 hit, and the
bandit north of him stands at the tome's range. The menu-driven attack of K2 runs once per tome; no retail run
(retail has no dark tomes).
"""
from __future__ import annotations

import os
from pathlib import Path

from .checks_code import BATTLE, attack_play, flat_magenta_frames
from .core import Check, Jump

#: ``DARK_FILES`` points elsewhere, e.g. at a project built from the dark-tomes content pack alone
DARK_PROJECT = Path(os.environ.get("DARK_FILES") or r"G:/ROM/por_work/Test/My Fire Emblem Mod/output/files")
IKE_START = (12, 17)
BANDIT_START = (7, 16)

#: a siege tome (Fenrir) fights on the map: no battle scene, only these processes
ON_MAP = ("E_OnBt", "E_AttackSeq", "E_MuTraject")

CHECKS: list = []


def _copy_dark_files(ctx) -> None:
    from fe_modding.game_profile import files_root_of
    root = files_root_of(ctx.project)
    for source in DARK_PROJECT.rglob("*"):
        if not source.is_file():
            continue
        rel = source.relative_to(DARK_PROJECT).as_posix()
        if rel == "FE8Data.bin":
            ctx.fe8 = source.read_bytes()
        else:
            ctx.project.write_keeping_original(root / rel, source.read_bytes())


def fixture_for(iid: str, tile: tuple[int, int], jid: str = "JID_SAGE_T", aid: str = "AID_MAGE2",
                tome_rank: str | None = None):
    def fixture(ctx):
        from fe_modding.formats import dispo, fe8data
        _copy_dark_files(ctx)
        tome = next(i for i in ctx.data.items if i.iid == iid)
        ctx.fe8 = fe8data.patch_item_field(ctx.fe8, tome.index, "hit", 255)
        if tome_rank is not None:   # an unpromoted class cannot wield an A/S tome whatever its rank
            ctx.fe8 = fe8data.patch_item_field(ctx.fe8, tome.index, "rank", tome_rank)
        ctx.set_character("PID_IKE", jid=jid, aid_unpromoted=aid, aid_promoted=aid, weapon_ranks="-----S---")
        ctx.add_character_skill("PID_IKE", "SID_EQ_A")
        # Verrine is rank S: with only the person's "S" Ike stayed below it (DK3, 2026-12-03), so the class too
        ctx.set_class(jid, weapon_ranks="-----S---")
        docs = {n: d for n, d in ctx.dispos("bmap02").items() if n == "dispos_h.bin"}
        field = dispo.FIELD
        for doc in docs.values():
            units = [u for s in doc.sections if s.name.endswith("_first_h") for u in s.units]
            bandit = next(u for u in units if u[field["pid"]] == "PID_BANDIT_MOU"
                          and (u[field["pos_x"]], u[field["pos_y"]]) == BANDIT_START)
            for key in ("pos", "pos2"):
                bandit[field[f"{key}_x"]], bandit[field[f"{key}_y"]] = tile
            ike = next(u for s in doc.sections for u in s.units if u[field["pid"]] == "PID_IKE")
            if ike[field["jid"]]:
                ike[field["jid"]] = jid
            for slot in range(8):
                ike[field[f"item{slot}"]] = iid if slot == 0 else (ike[field[f"item{slot}"]] if slot > 1 else 0)
        ctx.write_dispos("bmap02", docs)
        ctx.facts.update(tome=iid, effect=tome.effect, tile=tile, jid=jid)
    return fixture


def _purple(path) -> float:
    from PIL import Image
    img = Image.open(path).convert("RGB").resize((96, 51))
    px = list(img.get_flattened_data() if hasattr(img, "get_flattened_data") else img.getdata())
    return sum(1 for r, g, b in px if b > 90 and r > 60 and g < 0.7 * min(r, b)) / len(px)


def judge_dark(mod, _retail, facts):
    frames = sorted(Path(mod["shot"]).parent.glob("battle_*.png"))
    purple = max((_purple(f) for f in frames), default=0.0)
    lost = mod["before"]["target_hp"] - mod["target_hp_after"]
    fought = any(n.startswith(BATTLE + ON_MAP) for n in mod.get("battle_processes", []))
    magenta = flat_magenta_frames(mod)
    invalid = mod.get("invalid_accesses") or []
    ok = fought and lost > 0 and not magenta and not invalid
    other = mod.get("hit_other_unit")
    aimed = f" (the menu aimed it at {other['pid']} on {tuple(other['tile'])})" if other else ""
    return ok, (f"{facts.get('tome')} ({facts.get('effect')}) from {facts.get('tile')}{aimed}: fight {'ran' if fought else 'missing'}, "
                f"bandit lost {lost} HP, purple up to {purple:.0%} of a frame, {magenta} magenta frames, "
                f"{len(invalid)} invalid accesses (frames in shots/battle_*.png)")


for cid, iid, tile in (("DK1", "IID_WORM", (12, 15)), ("DK2", "IID_CARREAU", (12, 15)),
                       ("DK3", "IID_VERRINE", (12, 15)), ("DK4", "IID_BALBERITH", (12, 15)),
                       ("DK5", "IID_FENRIR", (12, 14)), ("DK6", "IID_FLUX", (12, 15)),
                       ("DK7", "IID_NOSFERATU", (12, 15)), ("DK8", "IID_RUIN", (12, 15))):
    CHECKS.append(Check(cid, "por", f"Dark tome {iid[4:].title()} with its ported Radiant Dawn spell", [],
                        play=attack_play("PID_IKE", tile, battle=BATTLE + ON_MAP, menu_shots=True), judge=judge_dark, fixture=fixture_for(iid, tile),
                        start=Jump(2), retail=False, minutes=8.0))


def judge_drain(mod, _retail, facts):
    ok, text = judge_dark(mod, _retail, facts)
    hp_before, hp_after = mod["before"].get("attacker_hp"), mod["after"].get("attacker_hp")
    lost = mod["before"]["target_hp"] - mod["target_hp_after"]
    healed = ok and hp_after is not None and hp_before is not None and hp_after > hp_before
    return healed, f"{text}; Ike {hp_before} -> {hp_after} HP (drain should heal by the damage dealt, {lost}, up to max HP)"


#: Nosferatu's drain (the ``resire`` property): Ike starts at 5 HP
CHECKS.append(Check("DK9", "por", "Nosferatu heals a wounded Ike by the damage it deals", [],
                    play=attack_play("PID_IKE", (12, 15), battle=BATTLE + ON_MAP, menu_shots=True, attacker_hp=5),
                    judge=judge_drain, fixture=fixture_for("IID_NOSFERATU", (12, 15)),
                    start=Jump(2), retail=False, minutes=8.0))


# -- Dark Mage and Dark Sage (the dark-classes content pack, installed with the tomes) -------------------------
#
# DARK_FILES must hold both packs' files. Ike takes the class and its map model; the battle model comes from
# the class's jobList line (dkm1 / dks1). Worm fights in a battle scene; Fenrir (range 3-10) fights on the map,
# which plays the map model's attack actions (Dark Mage's are built from the priest's staff motion).

def judge_class(mod, _retail, facts):
    ok, text = judge_dark(mod, _retail, facts)
    return ok, f"{facts.get('jid')}: {text}; look at shots/before.png (map robes) and battle_*.png (battle robes, cast)"


for cid, jid, aid, iid, tile, rank in (
        ("DC1", "JID_DARKMAGE", "AID_DARKMAGE", "IID_WORM", (12, 15), None),
        ("DC2", "JID_DARKSAGE", "AID_DARKSAGE", "IID_WORM", (12, 15), None),
        ("DC3", "JID_DARKMAGE", "AID_DARKMAGE", "IID_FENRIR", (12, 14), "C"),
        ("DC4", "JID_DARKSAGE", "AID_DARKSAGE", "IID_FENRIR", (12, 14), None)):
    CHECKS.append(Check(cid, "por", f"{jid[4:].title()} casts {iid[4:].title()} with its recoloured model", [],
                        play=attack_play("PID_IKE", tile, battle=BATTLE + ON_MAP, menu_shots=True), judge=judge_class,
                        fixture=fixture_for(iid, tile, jid, aid, rank), start=Jump(2), retail=False, minutes=8.0))
