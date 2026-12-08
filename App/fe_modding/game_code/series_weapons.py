"""PoR weapon properties from other Fire Emblem games (``weapon.series``).

Four new item property tokens, each setting a flags-A bit (item +0x38) that no retail code reads:

- ``nocounter`` (A 0x01000000): when the wielder starts the battle, the target cannot strike back
  (and cannot double). The Cancel skill's ``prevent_counter_flag`` (actor +0x2CB) is set at the start of
  the wielder's own exchange, so it applies even when the first strike misses.
- ``eclipse`` (A 0x02000000): a hit deals half the target's current HP, rounded down (FE6/FE7 Eclipse,
  Gespenst-style). It never kills.
- ``sleephit`` (A 0x04000000): a hit puts the target to sleep, like Deadeye (status counter 5); bosses
  are immune, as they are to Deadeye.
- ``devil`` (A 0x08000000): a hit has a (31 - Luck) % chance to strike the wielder instead (GBA Devil Axe).
  Experimental: the battle scene still plays a normal strike; the wielder's HP drops as a negative heal.
- ``anyone`` (A 0x10000000): any unit can equip the item, whatever its weapon ranks (Radiant Dawn's cards).
  ``check_equipment_restrictions`` (US 0x800940B0; r4 = item) returns 1 at once for it.

Retail tokens are parsed by ``apply_item_property_flag_token`` (US 0x8001DE1C), one strcmp per token. The
second-to-last compare's ``bne <next>`` now branches to a block that tries the four new names before the last
retail compare, so this stays independent of ``weapon.nostr`` (which hooks the last compare).

Effects:
- ``apply_strike_damage_modifiers`` (US 0x801A55D4; r29 = battle, r30 = defender, r31 = attacker) calls
  ``get_equipped_item_flags`` (US 0x8001CB64) for the Resire test after every skill proc, on a hit only (a miss
  returned earlier). That call goes through ``strike`` first: Eclipse, sleep and Devil happen there, so
  Resire/Sol drain still sees the final damage.
- ``resolve_combat_exchange`` (US 0x801A64F8; r29 = battle, r30 = striker) clears the striker's
  ``prevent_counter_flag`` and then calls ``resolve_list_head`` (US 0x801A7FF4, the equipped item); that call
  goes through ``exchange``, which sets the flag again for a ``nocounter`` weapon when the striker is the unit
  that started the battle (actor slot 0, at the battle context itself).

The code lives over MetroTRK's ``trk_candidate_80227174`` + ``trk_do_continue`` (0x2D0 bytes, US 0x80227174),
debugger packet handlers only TRKDispatchMessage reaches, just before the block ``unit.summon`` uses.
"""

from __future__ import annotations

import hashlib

from . import ppc
from .catalog import CATALOG, Edit, Patch

US, EU, JP = "GFEE01", "GFEP01", "GFEJ01"
ALL = (US, EU, JP)
G_WEAPONS = "Weapons and items"

# -- addresses -------------------------------------------------------------------------------------
STRCMP = {US: 0x802342B8, EU: 0x8023D008, JP: 0x8022E9A0}
FLAGS = {US: 0x8001CB64, EU: 0x8001CC6C, JP: 0x8001C310}        # get_equipped_item_flags(instance) -> &A
LIST_HEAD = {US: 0x801A7FF4, EU: 0x801AA43C, JP: 0x801A5D84}    # actor -> equipped item instance (leaf)
LCK = {US: 0x8003ACF8, EU: 0x8003AE98, JP: 0x80039FE8}          # get_lck_stat(actor)
ROLL = {US: 0x8000CE68, EU: 0x8000CF90, JP: 0x8000CE38}         # roll_percent_chance(percent)
BOSS = {US: 0x8003C7D0, EU: 0x8003C970, JP: 0x8003BAC0}         # check_actor_skill_6_or_7: proc immunity
BATTLE = {US: 0x80331EAC, EU: 0x8033AEAC, JP: 0x8032EEFC}       # +0xCAC flags; bit 0x4000 = no random procs
# apply_item_property_flag_token: (second-to-last `bne next`, its word, next compare, end of the chain)
PARSE = {US: (0x8001E478, 0x40820018, 0x8001E490, 0x8001E4B8),
         EU: (0x8001E5C0, 0x40820018, 0x8001E5D8, 0x8001E600),
         JP: (0x8001D9B8, 0x40820018, 0x8001D9D0, 0x8001D9FC)}
STRIKE_SITE = {US: 0x801A5F34, EU: 0x801A836C, JP: 0x801A3CD0}  # bl get_equipped_item_flags (Resire test)
EXCH_SITE = {US: 0x801A6520, EU: 0x801A8958, JP: 0x801A42B0}    # bl resolve_list_head
EQUIP = {US: 0x800940B0, EU: 0x800956C8, JP: 0x80092614}       # check_equipment_restrictions(unit, item)
STWU_R1_M20 = 0x9421FFE0                                         # its first instruction
TRK2 = {US: 0x80227174, EU: 0x8022FED0, JP: 0x80221928}
TRK2_SIZE = 0x2D0
# sha1 of the retail TRK bytes replaced (all of TRK2_SIZE), per version
TRK2_SHA1 = {
    US: "75f9beeed04f58dbd64ecb6d0c3343b370e3a8a2",
    EU: "7fbf31e814193ffa7ef14d335fc39e579c2d8038",
    JP: "152ce5f9d66d6855610fe55896a926c418a28ba7",
}

# actor fields
HP, STATUS, OUTCOME, DAMAGE, HEAL, NO_COUNTER = 0x1A8, 0x1A4, 0x295, 0x2AA, 0x2AC, 0x2CB
SLEEP_COUNTER = 5

TOKENS = {           # name -> flags-A bit
    "nocounter": 0x01000000,
    "eclipse": 0x02000000,
    "sleephit": 0x04000000,
    "devil": 0x08000000,
    "anyone": 0x10000000,
}
DEVIL_BASE = 31      # backfire chance = 31 - Luck (GBA)


def _word(value: int) -> bytes:
    return value.to_bytes(4, "big")


def _hi(address: int) -> int:
    return ppc.sext16(((address + 0x8000) >> 16) & 0xFFFF)


def _lo(address: int) -> int:
    return ppc.sext16(address & 0xFFFF)


def _load(register: int, address: int) -> list:
    return [ppc.lis(register, _hi(address)), ppc.addi(register, register, _lo(address))]


def _epilogue(frame: int) -> list:
    return [ppc.lwz(0, frame + 4, 1), ppc.MTLR_R0, ppc.addi(1, 1, frame), ppc.BLR]


def _program(v: str) -> list:
    bne_site, _word0, next_compare, end = PARSE[v]
    prog: list = []
    # -- token parser (r30 = item, r31 = token) ----------------------------------------------------
    prog += ["parse", ("ne", "try0"), ("b", bne_site + 4)]           # the retail token matched
    names = list(TOKENS)
    for i, name in enumerate(names):
        prog += [f"try{i}", ppc.mr(3, 31), ("lis_addi", 4, f"name_{name}"), ("bl", STRCMP[v]),
                 ppc.cmpwi(3, 0), ("ne", f"try{i + 1}" if i + 1 < len(names) else "none"),
                 ppc.lwz(0, 0x38, 30), ppc.oris(0, 0, TOKENS[name] >> 16), ppc.stw(0, 0x38, 30),
                 ("b", end)]
    prog += ["none", ("b", next_compare)]
    # -- equip: entry of check_equipment_restrictions (r3 = unit, r4 = item) --------------------------
    prog += ["equip", ppc.lwz(0, 0x38, 4), ppc.andis_(0, 0, TOKENS["anyone"] >> 16), ("ne", "e_yes"),
             STWU_R1_M20, ("b", EQUIP[v] + 4),
             "e_yes", ppc.li(3, 1), ppc.BLR]
    # -- exchange: r3 = striker; returns the equipped item instance like resolve_list_head ----------
    prog += ["exchange", ppc.stwu(1, -0x10, 1), ppc.MFLR_R0, ppc.stw(0, 0x14, 1), ppc.stw(3, 8, 1),
             ("bl", LIST_HEAD[v]), ppc.stw(3, 0xC, 1),
             ppc.lwz(4, 8, 1), ppc.cmpw(4, 29), ("ne", "x_out"),          # only the unit that started it
             ("bl", FLAGS[v]), ppc.lwz(0, 0, 3), ppc.andis_(0, 0, TOKENS["nocounter"] >> 16), ("eq", "x_out"),
             ppc.lwz(4, 8, 1), ppc.li(0, 1), ppc.stb(0, NO_COUNTER, 4),
             "x_out", ppc.lwz(3, 0xC, 1), *_epilogue(0x10)]
    # -- strike: r3 = attacker's item instance; returns get_equipped_item_flags(r3) -----------------
    prog += ["strike", ppc.stwu(1, -0x10, 1), ppc.MFLR_R0, ppc.stw(0, 0x14, 1),
             ("bl", FLAGS[v]), ppc.stw(3, 8, 1), ppc.lwz(0, 0, 3), ppc.stw(0, 0xC, 1),
             # eclipse: damage = target HP / 2
             ppc.andis_(5, 0, TOKENS["eclipse"] >> 16), ("eq", "s_sleep"),
             ppc.lbz(5, HP, 30), ppc.extsb(5, 5), ppc.srawi(5, 5, 1), ppc.sth(5, DAMAGE, 31),
             # sleephit: sleep counter 5 on a non-boss target
             "s_sleep", ppc.lwz(0, 0xC, 1), ppc.andis_(5, 0, TOKENS["sleephit"] >> 16), ("eq", "s_devil"),
             ppc.mr(3, 30), ("bl", BOSS[v]), ppc.andi_(3, 3, 0xFF), ("ne", "s_devil"),
             ppc.lhz(5, STATUS, 30), ppc.li(6, SLEEP_COUNTER), ppc.rlwimi(5, 6, 7, 22, 24),
             ppc.sth(5, STATUS, 30),
             # devil: (31 - Luck) % chance that the damage lands on the attacker
             "s_devil", ppc.lwz(0, 0xC, 1), ppc.andis_(5, 0, TOKENS["devil"] >> 16), ("eq", "s_out"),
             *_load(5, BATTLE[v]), ppc.lwz(0, 0xCAC, 5), ppc.andi_(0, 0, 0x4000), ("ne", "s_out"),
             ppc.mr(3, 31), ("bl", LCK[v]), ppc.extsb(3, 3), ppc.subfic(3, 3, DEVIL_BASE),
             ppc.cmpwi(3, 0), ("le", "s_out"), ("bl", ROLL[v]), ppc.andi_(3, 3, 0xFF), ("eq", "s_out"),
             ppc.lha(5, DAMAGE, 31), ppc.lbz(6, HP, 31), ppc.extsb(6, 6), ppc.cmpw(5, 6), ("le", "s_keep"),
             ppc.mr(5, 6),
             "s_keep", ppc.neg(5, 5), ppc.sth(5, HEAL, 31), ppc.li(5, 0), ppc.sth(5, DAMAGE, 31),
             "s_out", ppc.lwz(3, 8, 1), *_epilogue(0x10)]
    return prog


def _assemble(v: str) -> tuple[bytes, dict]:
    """Code + name strings for version ``v`` and the label addresses."""
    origin = TRK2[v]
    prog = _program(v)
    # place the strings after the code
    count = sum(1 for item in prog if not isinstance(item, str))
    count += sum(1 for item in prog if isinstance(item, tuple) and item[0] == "lis_addi")
    strings, at = {}, origin + 4 * count
    for name in TOKENS:
        strings[f"name_{name}"] = at
        at += (len(name) + 1 + 3) & ~3
    expanded = []
    for item in prog:
        if isinstance(item, tuple) and item[0] == "lis_addi":
            expanded += _load(item[1], strings[item[2]])
        else:
            expanded.append(item)
    labels, address = {}, origin
    for item in expanded:
        if isinstance(item, str):
            labels[item] = address
        else:
            address += 4
    code = b"".join(_word(w) for w in ppc.assemble(origin, expanded))
    data = b"".join(name.encode() + bytes(((len(name) + 1 + 3) & ~3) - len(name)) for name in TOKENS)
    out = code + data
    assert len(out) <= TRK2_SIZE, hex(len(out))
    return out + bytes(TRK2_SIZE - len(out)), labels


def block(v: str) -> bytes:
    return _assemble(v)[0]


def labels(v: str) -> dict:
    return _assemble(v)[1]


def edits(v: str) -> tuple[Edit, ...]:
    at = labels(v)
    bne_site, bne_word, _next, _end = PARSE[v]
    flags_call, head_call = STRIKE_SITE[v], EXCH_SITE[v]
    return (Edit(TRK2[v], b"", block(v), original_sha1=TRK2_SHA1[v]),
            Edit(bne_site, _word(bne_word), _word(ppc.b(bne_site, at["parse"]))),
            Edit(flags_call, _word(ppc.bl(flags_call, FLAGS[v])), _word(ppc.bl(flags_call, at["strike"]))),
            Edit(head_call, _word(ppc.bl(head_call, LIST_HEAD[v])), _word(ppc.bl(head_call, at["exchange"]))),
            Edit(EQUIP[v], _word(STWU_R1_M20), _word(ppc.b(EQUIP[v], at["equip"]))))


def retail_sha1(dol, v: str) -> str:
    return hashlib.sha1(dol.read(TRK2[v], TRK2_SIZE)).hexdigest()


CATALOG.add(Patch(
    "weapon.series", G_WEAPONS, "Weapon effects from other Fire Emblem games",
    "Adds five item properties. 'nocounter': when the wielder attacks, the enemy cannot strike back. "
    "'eclipse': a hit deals half the target's current HP and never kills. 'sleephit': a hit puts the target "
    "to sleep, like Deadeye (bosses are immune). 'devil': a hit has a (31 - Luck) % chance to hurt the wielder "
    "instead (Devil Axe). 'anyone': any unit can equip it, whatever its weapon ranks (Radiant Dawn's cards). The data and content packs write the properties; without this patch the game "
    "ignores them. The combat forecast still shows normal numbers.",
    versions={v: edits(v) for v in ALL}))
