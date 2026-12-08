"""Knife ranks in the sword byte (research/LAGUZ_ITEMS_WEAPONS_PLAN.md, KN6): the rd-knives.tcontent pack.

Chapter 2. Ike becomes a knife Sage (JID_SAGE_S_T: thunder C, SID_EQUIPKNIFE, no sword letter) whose person
record gives him rank A in the sword byte, the byte the pack's ``weapon.knife_rank`` patch reads as his knife rank.
He holds no tome, so a weapon he may use is the only way to attack the bandit moved north of him.

* KN6: he holds only an Iron Sword (rank E). With and without the pack, he must not attack: the sword gate reads
  the class's sword letter, not the unit's byte.
* KN5s: Ike as an Assassin whose person record says sword A, holding Iron Swords and a Silver Dagger (rank A), no RAM
  write: the patch's unit-creation hook turns the personal letter into his knife rank, so the dagger fights.
* KN6b: he holds the Iron Sword, then an Iron Dagger (rank C). With the pack he attacks, and with the dagger:
  the rank A in the sword byte is live as a knife rank, yet the sword in slot 0 is still skipped.
"""
from __future__ import annotations

from .checks_laguz import NORTH, _describe, _edit_dispos, _lost, _place, _sure_hits, play_attack
from .core import Check, Jump

PACK = "G:/ROM/por_work/Test/laguz-weapons/rd-knives.tcontent"
SAGE = "JID_SAGE_S_T"
RANKS = "A----C---"         # sword byte A (the knife rank under the patch), thunder C
RANK_BYTES = 0x20C          # unit +0x20C: eight weapon rank bytes, sword first
KNIFE_A = 0xB5              # weapon EXP for rank A (B is 0x79: the cap of a class without SID_HIGHER)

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
    (root / "installed_packs.json").unlink(missing_ok=True)
    shutil.rmtree(root / "content_packs", ignore_errors=True)


def _sage(items, jid=SAGE, aid="AID_MAGE2", ranks=RANKS):
    def edit_all(ctx):
        _sure_hits(ctx)
        ctx.set_character("PID_IKE", jid=jid, aid_unpromoted=aid, aid_promoted=aid, weapon_ranks=ranks)

        def edit(field, ike, bandit):
            if ike[field["jid"]]:
                ike[field["jid"]] = jid
            for slot in range(8):
                ike[field[f"item{slot}"]] = items[slot] if slot < len(items) else 0
            _place(field, bandit, NORTH)
        _edit_dispos(ctx, edit)
        ctx.facts.update(attacker="PID_IKE", tile=list(NORTH), items=list(items))
    return edit_all


def setup_sword_only(ctx):
    _sage(["IID_IRONSWORD"])(ctx)


def fixture_dagger(ctx):
    _install_pack(ctx)
    _sage(["IID_IRONSWORD", "IID_IRONDAGGER"])(ctx)


def fixture_thief(ctx):
    """An Assassin (promoted, like Volke): a Thief caps at B, so it could not show an A rank."""
    _install_pack(ctx)
    _sage(["IID_IRONSWORD", "IID_SILVERDAGGER"], jid="JID_ASSASSIN", aid="AID_THIEF2", ranks="A--------")(ctx)


def play_loaded_ranks(driver, facts):
    """No RAM write: the knife rank must come from the personal letter at unit creation."""
    from .ram_view import GameRam
    game = GameRam(driver.ram, driver.build.game_id)
    driver.to_player_phase(8)
    me = game.unit("PID_IKE")
    loaded = list(driver.ram.read(me.address + RANK_BYTES, 8))
    obs = play_attack()(driver, facts)
    obs.update(rank_bytes_loaded=loaded, rank_bytes=loaded,
               rank_bytes_after=list(driver.ram.read(me.address + RANK_BYTES, 8)))
    return obs


def judge_thief(mod, _retail, facts):
    ok, text = judge_dagger_with(mod, "IID_SILVERDAGGER")
    loaded = (mod.get("rank_bytes_loaded") or [0])[0]
    return ok and loaded == KNIFE_A, f"sword byte at creation {loaded:#x} (A = {KNIFE_A:#x}); {text}"


def play_with_ranks(driver, facts):
    from .ram_view import GameRam
    game = GameRam(driver.ram, driver.build.game_id)
    driver.to_player_phase(8)
    me = game.unit("PID_IKE")
    loaded = list(driver.ram.read(me.address + RANK_BYTES, 8))
    # unit creation drops a personal letter the class lacks (seen 2026-12-04: "A" -> 0), so the rank a knife
    # Sage would earn through knife EXP is written straight into the sword byte
    driver.ram.write(me.address + RANK_BYTES, bytes([KNIFE_A]))
    ranks = list(driver.ram.read(me.address + RANK_BYTES, 8))
    obs = play_attack()(driver, facts)
    obs.update(rank_bytes_loaded=loaded, rank_bytes=ranks,
               rank_bytes_after=list(driver.ram.read(me.address + RANK_BYTES, 8)))
    return obs


def _ranks(obs) -> str:
    if not obs:
        return ""
    def h(key):
        return [hex(b) for b in obs.get(key) or []]
    return f"rank bytes loaded {h('rank_bytes_loaded')}, set {h('rank_bytes')}, after {h('rank_bytes_after')}"


def judge_no_sword(mod, retail, facts):
    def ok(obs):
        if obs is None:
            return True
        fought = (obs.get("attacker_items_after") or [[None]])[0][0]
        return "no_attack" in obs or fought != "IID_IRONSWORD"
    sword_byte = (mod.get("rank_bytes") or [0])[0]
    good = ok(mod) and ok(retail) and sword_byte >= 0x79
    return good, (f"{mod.get('attacker_jid')}, pack {_ranks(mod)}: {_describe(mod)}; "
                  f"vanilla {_ranks(retail) if retail else ''}: {_describe(retail) if retail else 'not run'} "
                  f"(menu_*.png: Iron Sword greyed out)")


def judge_dagger_with(mod, dagger):
    fought = (mod.get("attacker_items_after") or [[None]])[0][0]
    attacked = "no_attack" not in mod and _lost(mod) > 0
    return attacked and fought == dagger, (f"{mod.get('attacker_jid')} {_ranks(mod)}: fought with {fought} "
                                           f"(items after {mod.get('attacker_items_after')}); {_describe(mod)}")


def judge_dagger(mod, _retail, facts):
    return judge_dagger_with(mod, "IID_IRONDAGGER")


CHECKS.append(Check("KN6", "por", "Pack: a knife Sage with knife rank A still cannot use an Iron Sword", [],
                    play=play_with_ranks, judge=judge_no_sword, setup=setup_sword_only, fixture=_install_pack,
                    start=Jump(2), minutes=8.0))
CHECKS.append(Check("KN6b", "por", "Pack: the same Sage skips the sword and attacks with an Iron Dagger", [],
                    play=play_with_ranks, judge=judge_dagger, fixture=fixture_dagger,
                    start=Jump(2), retail=False, minutes=8.0))
CHECKS.append(Check("KN5s", "por", "Pack: an Assassin's personal sword letter A becomes his knife rank (Silver Dagger)", [],
                    play=play_loaded_ranks, judge=judge_thief, fixture=fixture_thief,
                    start=Jump(2), retail=False, minutes=8.0))
