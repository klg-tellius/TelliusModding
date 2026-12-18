"""PoR patches ported from Radiant Dawn's laguz items and weapon rules.

- ``laguz.items``: Olivi Grass (``IID_OLIVI``) and the Laguz Gem (``IID_CHANGEGEM``) as usable items, next to
  the retail Laguz Stone. Olivi Grass adds part of the gauge (tunable, vanilla RD half) in either form and
  transforms a human-form laguz whose gauge it fills. The Laguz Gem sets ``SID_FIXEDBEAST`` (skill 10) on the
  unit for the rest of the chapter and transforms it; the chapter-start revert drops that bit again unless the
  unit's character or class has the skill itself.
- ``weapon.knife_rank``: knives (weapon type 8) get a rank. It lives in the unit's sword byte, because a unit
  holds only 8 rank bytes (support points follow, and the save keeps 8). Using a sword still needs the class's
  own sword letter, so a knife user doesn't gain swords. ``SID_EQUIPKNIFE`` is still required.
- ``weapon.strike_skill``: a weapon of type fang (strike) is usable in battle by a transformed laguz, as in
  retail, or by any unit with ``SID_EQUIPFANG`` (skill 33, otherwise unused): beorc martial artists.
- ``weapon.nostr``: a new item property ``nostr`` (item flags A bit 0x10000) makes a weapon deal damage from its
  Might alone, without the wielder's Strength or Magic, like RD's bowguns. Retail tied this to a B bit no
  weapon used.

US sites (main.dol), with Ghidra names; the PAL and JP sites were found by matching the surrounding code.
"""

from __future__ import annotations

from . import ppc
from .catalog import CATALOG, CAVE_ADDRESS, Edit, Field, Patch, Tunable, in_cave

US, EU, JP = "GFEE01", "GFEP01", "GFEJ01"
ALL = (US, EU, JP)
G_LAGUZ = "Laguz transformation"
G_WEAPONS = "Weapons and items"

# -- shared routines -------------------------------------------------------------------------------
HAS = {US: 0x80105BC0, EU: 0x80106398, JP: 0x80103538}           # actor_has_flag_or_skill(mask, id)
STRCMP = {US: 0x802342B8, EU: 0x8023D008, JP: 0x8022E9A0}
RANK_LETTER = {US: 0x8001CFA8, EU: 0x8001D0B0, JP: 0x8001C754}  # weapon EXP -> rank letter index
CONSUME = {US: 0x80094A08, EU: 0x80096020, JP: 0x80092F6C}       # use up one charge (unit, slot)
START_PROC = {US: 0x8000CAA0, EU: 0x8000CBC8, JP: 0x8000CA70}    # (script, parent)
REGISTER = {US: 0x8000D3EC, EU: 0x8000D514, JP: 0x8000D3C8}      # register_scene_info_by_name(name, record)
ITEM_CONTEXT = {US: 0x802EF4C8, EU: 0x802F99A8, JP: 0x802ED5C8}  # +0 unit, +0xA item slot
BATTLE_CONTEXT = {US: 0x80331EAC, EU: 0x8033AEAC, JP: 0x8032EEFC}  # +0xCAC flags (|= 0x2000 on a transform)
TRANSFORM_PROC = {US: 0x8028C6D8, EU: 0x80296668, JP: 0x80287290}  # the Laguz Stone's motion + class swap
GAUGE_MAX_LI = {US: 0x8003C0EC, EU: 0x8003C28C, JP: 0x8003B3DC}  # `li r0,20` read by laguz.gauge_max

SID_HIGHER, SID_ANIMALIZE, SID_LYCANTHROPE, SID_FIXEDBEAST = 2, 8, 9, 10
SID_EQUIPFANG, SID_EQUIPKNIFE = 0x21, 0x22
RANK_B, RANK_S = 0x79, 0xFB   # weapon EXP of B and S: the rank cap without and with SID_HIGHER
GAUGE_FULL_DEFAULT = 20
NOSTR_BIT = 0x10000       # item +0x38, set by the new `nostr` property

def _word(value: int) -> bytes:
    return value.to_bytes(4, "big")


def _code(address: int, program) -> bytes:
    return b"".join(_word(word) for word in ppc.assemble(address, program))


def _hi(address: int) -> int:
    return ppc.sext16(((address + 0x8000) >> 16) & 0xFFFF)


def _lo(address: int) -> int:
    return ppc.sext16(address & 0xFFFF)


def _load(register: int, address: int) -> tuple[int, int]:
    return ppc.lis(register, _hi(address)), ppc.addi(register, register, _lo(address))


def _cave_edit(address: int, code: bytes, wild: tuple[tuple[int, int], ...] = ()) -> Edit:
    assert in_cave(address, len(code)), hex(address)
    return Edit(address, bytes(len(code)), code, wild=wild)


def _call_edit(site: int, original: int, target: int) -> Edit:
    """A `bl original` at ``site`` that now calls ``target``."""
    return Edit(site, _word(ppc.bl(site, original)), _word(ppc.bl(site, target)))


def spread(program, slots) -> list[tuple[int, bytes]]:
    """Assemble ``program`` over several cave gaps ``[(address, size), ...]``, chaining them with branches.

    Labels may be used across gaps; the program must not fall through its last instruction."""
    rest, labels, placed = list(program), {}, []
    for address, size in slots:
        if not rest:
            break
        room, chunk, count = size // 4, [], 0
        while rest:
            if isinstance(rest[0], str):
                labels[rest[0]] = address + 4 * count
                chunk.append(rest.pop(0))
                continue
            remaining = sum(not isinstance(item, str) for item in rest)
            if count >= (room if remaining <= room - count else room - 1):
                break
            chunk.append(rest.pop(0))
            count += 1
        placed.append((address, chunk))
    if rest:
        raise ValueError("The program does not fit its cave gaps.")
    out = []
    for n, (address, chunk) in enumerate(placed):
        if n + 1 < len(placed):
            chunk = chunk + [("b", placed[n + 1][0])]
        chunk = [(item[0], labels.get(item[1], item[1])) if isinstance(item, tuple) else item
                 for item in chunk if not isinstance(item, str)]
        out.append((address, _code(address, chunk)))
    return out


def _epilogue(frame: int) -> list:
    return [ppc.lwz(0, frame + 4, 1), ppc.MTLR_R0, ppc.addi(1, 1, frame), ppc.BLR]


# -- weapon.strike_skill ---------------------------------------------------------------------------
# check_equipment_restrictions (US 0x800940B0) returns actor_has_flag_or_skill(9) for a weapon of type 9
# (the `li r4,9` is the one laguz.untransformed_attack turns into 8). The call now also accepts SID_EQUIPFANG.
STRIKE_SITE = {US: 0x8009446C, EU: 0x80095A84, JP: 0x800929D0}
STRIKE = CAVE_ADDRESS + 0xAB8          # 72 bytes free up to 0xB00


def _strike_code(v: str) -> bytes:
    return _code(STRIKE, [
        ppc.stwu(1, -0x10, 1), ppc.MFLR_R0, ppc.stw(0, 0x14, 1), ppc.stw(3, 8, 1),
        ("bl", HAS[v]), ppc.cmpwi(3, 0), ("ne", "out"),
        ppc.lwz(3, 8, 1), ppc.li(4, SID_EQUIPFANG), ("bl", HAS[v]),
        "out", *_epilogue(0x10)])


CATALOG.add(Patch(
    "weapon.strike_skill", G_WEAPONS, "Strikes for units with SID_EQUIPFANG",
    "A strike (weapon type fang) can be used by a transformed laguz, as in vanilla, or by any unit or class with "
    "SID_EQUIPFANG (skill 33, unused in vanilla apart from Lethe): beorc martial artists. Give the strike no "
    "'fang' property, which still asks for a transformed laguz.",
    versions={v: (_call_edit(STRIKE_SITE[v], HAS[v], STRIKE), _cave_edit(STRIKE, _strike_code(v)))
              for v in ALL}))


# -- weapon.knife_rank -----------------------------------------------------------------------------
# check_equipment_restrictions, weapon type 8: `addi r3,r30,0x1bc; li r4,0x22; bl HAS; b <return r3>`
# (r30 = unit, r31 = item). The hook keeps the SID_EQUIPKNIFE test and adds the rank test that other
# weapon types get: max(sword byte, E), capped at B (S with SID_HIGHER) as the retail getter caps every type, against the item's rank (+0x16).
KNIFE_EQUIP_SITE = {US: 0x8009445C, EU: 0x80095A74, JP: 0x800929C0}
KNIFE_EQUIP = CAVE_ADDRESS + 0x55C     # 164 bytes free up to 0x600
# The battle's weapon-EXP step (US 0x801A8960; r30 = battle unit, r4 = item, r0 = weapon type) skips
# knives (`cmplwi r0,8; beq <end>`), since a 9th rank byte would be the first support byte. The hook
# gives the item's weapon EXP (+0x17) to the sword byte and flags a rank-up, then takes the same skip.
KNIFE_EXP_SITE = {US: 0x801A8998, EU: 0x801AADE0, JP: 0x801A6728}
KNIFE_EXP_SLOTS = ((CAVE_ADDRESS + 0x164C, 0xB4),     # up to the story-flow table
                   (CAVE_ADDRESS + 0x14CC, 0x14), (CAVE_ADDRESS + 0x158C, 0x14))   # gaps in three_tiers
KNIFE_EXP = KNIFE_EXP_SLOTS[0][0]
# init_actor_from_deployment_record (US 0x8003EAE8) copies the class's rank bytes to the unit, then writes each
# personal letter (person +0x35..) only where get_stat_cap_with_skill_bonus(unit, type) is non-zero, which for a
# class with no letter of that type is never (the unit byte it returns was just set to 0). The hook on that call
# (r3 = unit, r4 = type, from r28/r26) also says yes for the sword byte of a SID_EQUIPKNIFE unit whose class has no
# sword letter, so a knife user's personal sword letter becomes its starting knife rank.
KNIFE_INIT_SITE = {US: 0x8003EEF8, EU: 0x8003F098, JP: 0x8003E1D0}
RANK_GETTER = {US: 0x80092ADC, EU: 0x800940F4, JP: 0x80091040}   # get_stat_cap_with_skill_bonus(unit, type)
KNIFE_INIT = CAVE_ADDRESS + 0x5E0      # 32 bytes after KNIFE_EQUIP, up to 0x600


def _rank_cap(v: str, unit: int, into: int) -> list:
    """r<into> = the unit's rank cap (B, or S with SID_HIGHER: a promoted class). Clobbers r3/r4."""
    return [ppc.addi(3, unit, 0x1BC), ppc.li(4, SID_HIGHER), ("bl", HAS[v]), ppc.cmpwi(3, 0),
            ppc.li(into, RANK_B), ("eq", f"cap{into}"), ppc.li(into, RANK_S), f"cap{into}"]


def _knife_equip_code(v: str) -> bytes:
    return _code(KNIFE_EQUIP, [
        ppc.stwu(1, -0x10, 1), ppc.MFLR_R0, ppc.stw(0, 0x14, 1),
        ("bl", HAS[v]), ppc.cmpwi(3, 0), ("eq", "out"),          # SID_EQUIPKNIFE (r3, r4 from the caller)
        ppc.lbz(0, 0x16, 31), ppc.cmpwi(0, 0), ppc.li(3, 1), ("eq", "out"),   # rank N: anyone with the skill
        *_rank_cap(v, 30, 5),
        ppc.lbz(3, 0x20C, 30), ppc.cmpwi(3, 0), ("ne", "rank"), ppc.li(3, 1),
        "rank", ppc.cmplw(3, 5), ("le", "capped"), ppc.mr(3, 5),
        "capped", ppc.lbz(0, 0x16, 31), ppc.cmplw(3, 0), ppc.li(3, 1), ("ge", "out"), ppc.li(3, 0),
        "out", *_epilogue(0x10)])


def _knife_init_code(v: str) -> bytes:
    return _code(KNIFE_INIT, [
        ppc.lwz(5, 0x18C, 3), ppc.lbz(0, 0x2C, 5),
        ppc.or_(0, 0, 4) | 1, ("ne", "retail"),                  # or. r0,r0,r4: a sword letter, or not the sword byte
        ppc.addi(3, 3, 0x1BC), ppc.li(4, SID_EQUIPKNIFE), ("b", HAS[v]),
        "retail", ("b", RANK_GETTER[v])])


def _knife_exp_code(v: str) -> list[tuple[int, bytes]]:
    return spread([
        ppc.cmplwi(0, 8), ppc.BNELR,
        ppc.stwu(1, -0x20, 1), ppc.MFLR_R0, ppc.stw(0, 0x24, 1), ppc.stmw(28, 0x10, 1),
        ppc.mr(31, 4),
        ppc.addi(3, 30, 0x1BC), ppc.li(4, SID_EQUIPKNIFE), ("bl", HAS[v]), ppc.cmpwi(3, 0), ("eq", "done"),
        *_rank_cap(v, 30, 29),
        ppc.lbz(28, 0x20C, 30), ppc.mr(3, 28), ppc.cmpwi(3, 0), ("ne", "base"), ppc.li(3, 1),
        "base", ppc.lbz(0, 0x17, 31), ppc.add(3, 3, 0),
        ppc.cmplw(3, 29), ("le", "keep"), ppc.mr(3, 29),
        "keep", ppc.cmplw(3, 28), ("le", "done"),
        ppc.stb(3, 0x20C, 30), ppc.mr(29, 3),
        ppc.mr(3, 28), ("bl", RANK_LETTER[v]), ppc.mr(28, 3),
        ppc.mr(3, 29), ("bl", RANK_LETTER[v]), ppc.cmplw(3, 28), ("eq", "done"),
        ppc.lbz(0, 0x2C6, 30), ppc.ori(0, 0, 1), ppc.stb(0, 0x2C6, 30),
        "done", ppc.lmw(28, 0x10, 1), ppc.lwz(0, 0x24, 1), ppc.MTLR_R0, ppc.addi(1, 1, 0x20),
        ppc.li(0, 8), ppc.cmplwi(0, 8), ppc.BLR], KNIFE_EXP_SLOTS)


CATALOG.add(Patch(
    "weapon.knife_rank", G_WEAPONS, "Knife weapon rank",
    "Knives and daggers (weapon type knife) get a weapon rank, as in Radiant Dawn: the item's rank is checked and "
    "using one raises the rank. It is kept in the unit's sword rank byte, so a unit's knife rank starts at its "
    "sword rank and the two grow together. A knife user whose class has no sword rank starts with its "
    "character's personal sword letter as its knife rank; swords still need the class's own sword rank, so a knife user does "
    "not gain swords. SID_EQUIPKNIFE is still needed. The stats window shows no knife rank.",
    versions={v: (_call_edit(KNIFE_EQUIP_SITE[v], HAS[v], KNIFE_EQUIP),
                  _cave_edit(KNIFE_EQUIP, _knife_equip_code(v)),
                  _call_edit(KNIFE_INIT_SITE[v], RANK_GETTER[v], KNIFE_INIT),
                  _cave_edit(KNIFE_INIT, _knife_init_code(v)),
                  Edit(KNIFE_EXP_SITE[v], _word(ppc.cmplwi(0, 8)), _word(ppc.bl(KNIFE_EXP_SITE[v], KNIFE_EXP))),
                  *(_cave_edit(a, code) for a, code in _knife_exp_code(v))) for v in ALL}))


# -- weapon.nostr ----------------------------------------------------------------------------------
# apply_item_property_flag_token (US 0x8001DE1C; r30 = item, r31 = token) ends with one strcmp per token;
# the last one's `bne <end>` now goes to a cave that tries "nostr" before ending. compute_forecast_stats
# (US 0x801A90A8) drops Strength/Magic from Attack when (A & r4) | (B & 0x1000) is set, with r4 = 0 in
# retail: `and r0,r0,r4` becomes `rlwinm r0,r0,0,15,15` (A & 0x10000); r4 stays 0 for the xor after it.
NOSTR_PARSE = {US: (0x8001E4A8, 0x40820010, 0x8001E4B8), EU: (0x8001E5F0, 0x40820010, 0x8001E600),
               JP: (0x8001D9E8, 0x40820014, 0x8001D9FC)}
NOSTR_DAMAGE = {US: 0x801A90B8, EU: 0x801AB500, JP: 0x801A6E48}
NOSTR = CAVE_ADDRESS + 0x89C           # 100 bytes free up to 0x900
AND_R0_R0_R4 = 0x7C002038


def _nostr_code(v: str) -> bytes:
    site, _bne, end = NOSTR_PARSE[v]
    name = NOSTR + 0x38
    code = _code(NOSTR, [
        ("ne", "try"), ("b", site + 4),                          # the retail token matched
        "try", ppc.mr(3, 31), *_load(4, name), ("bl", STRCMP[v]), ppc.cmpwi(3, 0), ("ne", "out"),
        ppc.lwz(0, 0x38, 30), ppc.oris(0, 0, NOSTR_BIT >> 16), ppc.stw(0, 0x38, 30),
        "out", ("b", end)])
    assert len(code) <= 0x38
    return code + bytes(0x38 - len(code)) + b"nostr\0\0\0"


CATALOG.add(Patch(
    "weapon.nostr", G_WEAPONS, "No-Strength weapons (nostr)",
    "Adds the item property 'nostr': a weapon with it deals damage from its Might alone, without the "
    "wielder's Strength or Magic, like Radiant Dawn's bowguns. The data and content packs write the property; "
    "without this patch the game ignores it.",
    versions={v: (Edit(NOSTR_PARSE[v][0], _word(NOSTR_PARSE[v][1]), _word(ppc.b(NOSTR_PARSE[v][0], NOSTR))),
                  _cave_edit(NOSTR, _nostr_code(v)),
                  Edit(NOSTR_DAMAGE[v], _word(AND_R0_R0_R4), _word(ppc.rlwinm(0, 0, 0, 15, 15)))) for v in ALL}))




# -- laguz.items -----------------------------------------------------------------------------------
# register_consumable_item_use_effects (US 0x800A6450) registers each usable item's record
# [can_use(unit), 0x01000000, 0, apply(parent)] under "<IID>_UFX"; its last call (bl at REG_SITE, no
# arguments) now goes through a cave that registers Olivi Grass and the Laguz Gem first. Each apply consumes
# a charge like laguz_stone_apply (US 0x800A6510) and starts the same transform process when the unit
# should transform.
# toggle_laguz_form_if_allowed (US 0x8003BBD4) reverts laguz at chapter start but skips SID_FIXEDBEAST
# units: its skill test (bl at DROP_SITE; r3 = unit+0x1BC, r4 = 10, r31 = unit) now first drops the bit 10
# a Laguz Gem set, keeping it when the unit's character (+0x40) or class (+0x1C) gives the skill.
REG_SITE = {US: (0x800A64F8, 0x80196078), EU: (0x800A65F4, 0x801983CC), JP: (0x800A48BC, 0x80193E2C)}
DROP_SITE = {US: 0x8003BC0C, EU: 0x8003BDAC, JP: 0x8003AEFC}

L_REG = CAVE_ADDRESS + 0xF9C           # registration (68 bytes) + the two records (32): up to 0x1000
L_RECORDS = L_REG + 0x44
L_NAMES = CAVE_ADDRESS + 0xF4C         # 36 bytes up to 0xF70
L_CAN = ((CAVE_ADDRESS + 0x254, 0x8C),)                                   # up to 0x2E0
L_APPLY = ((CAVE_ADDRESS + 0x94C, 0xA4), (CAVE_ADDRESS + 0xF0C, 0x14), (CAVE_ADDRESS + 0x4B0, 0x10))
L_DROP = ((CAVE_ADDRESS + 0x648, 0x18), (CAVE_ADDRESS + 0xEC8, 0x18))
OLIVI_ID, GEM_ID = "IID_OLIVI", "IID_CHANGEGEM"
OLIVI_NAME, GEM_NAME = OLIVI_ID.encode() + b"_UFX\0", GEM_ID.encode() + b"_UFX\0"
GEM_ENTRY, OLIVI_ENTRY = 0, 8          # offsets of the two entry points of the can_use and apply routines


def _names() -> bytes:
    data = OLIVI_NAME.ljust(16, b"\0") + GEM_NAME.ljust(20, b"\0")
    assert len(data) == 36
    return data


def _gauge_max(v: str, register: int) -> list:
    """r<register> = the gauge size, read from the `li r0,20` that laguz.gauge_max tunes."""
    return [ppc.lis(register, _hi(GAUGE_MAX_LI[v] + 2)), ppc.lha(register, _lo(GAUGE_MAX_LI[v] + 2), register)]


def _can_program(v: str) -> list:
    """can_use(r3 = unit): a laguz without SID_FIXEDBEAST; Olivi Grass also needs a gauge that isn't full."""
    return [
        ppc.li(5, 0), ("b", "common"), ppc.li(5, 1),
        "common", ppc.stwu(1, -0x10, 1), ppc.MFLR_R0, ppc.stw(0, 0x14, 1),
        ppc.stw(31, 0xC, 1), ppc.stw(5, 8, 1), ppc.mr(31, 3),
        ppc.addi(3, 31, 0x1BC), ppc.li(4, SID_ANIMALIZE), ("bl", HAS[v]), ppc.cmpwi(3, 0), ("eq", "no"),
        ppc.addi(3, 31, 0x1BC), ppc.li(4, SID_FIXEDBEAST), ("bl", HAS[v]), ppc.cmpwi(3, 0), ("ne", "no"),
        ppc.li(3, 1), ppc.lwz(0, 8, 1), ppc.cmpwi(0, 0), ("eq", "out"),
        *_gauge_max(v, 4), ppc.lbz(0, 0x19C, 31), ppc.cmpw(0, 4), ("lt", "out"),
        "no", ppc.li(3, 0),
        "out", ppc.lwz(31, 0xC, 1), *_epilogue(0x10)]


def _apply_program(v: str, amount: int = GAUGE_FULL_DEFAULT // 2) -> list:
    """apply(r3 = parent process)."""
    flags = BATTLE_CONTEXT[v] + 0xCAC
    return [
        ppc.li(5, 0), ("b", "common"), ppc.li(5, 1),
        "common", ppc.stwu(1, -0x20, 1), ppc.MFLR_R0, ppc.stw(0, 0x24, 1), ppc.stmw(29, 0x14, 1),
        ppc.mr(30, 3), ppc.mr(29, 5),
        ppc.lis(31, _hi(ITEM_CONTEXT[v])), ppc.lbz(4, _lo(ITEM_CONTEXT[v]) + 0xA, 31),   # slot (0-7)
        ppc.lwz(3, _lo(ITEM_CONTEXT[v]), 31), ("bl", CONSUME[v]), ppc.lwz(31, _lo(ITEM_CONTEXT[v]), 31),
        ppc.cmpwi(29, 0), ("ne", "olivi"),
        ppc.lwz(0, 0x1BC, 31), ppc.ori(0, 0, 1 << SID_FIXEDBEAST), ppc.stw(0, 0x1BC, 31), ("b", "transform"),
        "olivi", *_gauge_max(v, 4),
        ppc.lbz(5, 0x19C, 31), ppc.addi(0, 5, amount), ppc.cmpw(0, 4), ("lt", "store"), ppc.mr(0, 4),
        "store", ppc.stb(0, 0x19C, 31), ("lt", "done"),
        "transform", ppc.addi(3, 31, 0x1BC), ppc.li(4, SID_LYCANTHROPE), ("bl", HAS[v]), ppc.cmpwi(3, 0),
        ("ne", "done"),
        ppc.lis(5, _hi(flags)), ppc.lwz(0, _lo(flags), 5), ppc.ori(0, 0, 0x2000), ppc.stw(0, _lo(flags), 5),
        *_load(3, TRANSFORM_PROC[v]), ppc.mr(4, 30), ("bl", START_PROC[v]),
        "done", ppc.li(3, 1), ppc.lmw(29, 0x14, 1), ppc.lwz(0, 0x24, 1), ppc.MTLR_R0, ppc.addi(1, 1, 0x20),
        ppc.BLR]


def _drop_program(v: str) -> list:
    return [
        ppc.lwz(5, 0x188, 31), ppc.lwz(5, 0x40, 5), ppc.lwz(6, 0x18C, 31), ppc.lwz(6, 0x1C, 6),
        ppc.or_(5, 5, 6), ppc.andi_(5, 5, 1 << SID_FIXEDBEAST),
        ppc.lwz(0, 0x1BC, 31), ppc.rlwinm(0, 0, 0, 31 - SID_FIXEDBEAST + 1, 31 - SID_FIXEDBEAST - 1),
        ppc.or_(0, 0, 5), ppc.stw(0, 0x1BC, 31), ("b", HAS[v])]


def _register_code(v: str) -> bytes:
    can, apply = L_CAN[0][0], L_APPLY[0][0]
    code = _code(L_REG, [
        ppc.stwu(1, -0x10, 1), ppc.MFLR_R0, ppc.stw(0, 0x14, 1),
        *_load(3, L_NAMES), *_load(4, L_RECORDS + 0x10), ("bl", REGISTER[v]),
        *_load(3, L_NAMES + 16), *_load(4, L_RECORDS), ("bl", REGISTER[v]),
        ppc.lwz(0, 0x14, 1), ppc.MTLR_R0, ppc.addi(1, 1, 0x10), ("b", REG_SITE[v][1])])
    assert L_REG + len(code) == L_RECORDS
    records = b"".join(_word(w) for w in (can + GEM_ENTRY, 0x01000000, 0, apply + GEM_ENTRY,
                                           can + OLIVI_ENTRY, 0x01000000, 0, apply + OLIVI_ENTRY))
    return code + records


def _amount_address(v: str) -> int:
    for address, code in spread(_apply_program(v, 0x7ABC), L_APPLY):
        at = code.find(_word(ppc.addi(0, 5, 0x7ABC)))
        if at >= 0 and at % 4 == 0:
            return address + at
    raise AssertionError("Olivi amount instruction not found.")


def _items_edits(v: str) -> tuple[Edit, ...]:
    site, original = REG_SITE[v]
    pieces = [(L_REG, _register_code(v)), (L_NAMES, _names()),
              *spread(_can_program(v), L_CAN), *spread(_drop_program(v), L_DROP)]
    amount = _amount_address(v)
    edits = [_call_edit(site, original, L_REG), _call_edit(DROP_SITE[v], HAS[v], L_DROP[0][0])]
    edits += [_cave_edit(address, code) for address, code in pieces]
    for address, code in spread(_apply_program(v), L_APPLY):
        wild = ((amount - address + 2, 2),) if address <= amount < address + len(code) else ()
        edits.append(_cave_edit(address, code, wild))
    return tuple(edits)


laguz_items = Patch(
    "laguz.items", G_LAGUZ, "Olivi Grass and Laguz Gem",
    "Makes IID_OLIVI (Olivi Grass) and IID_CHANGEGEM (Laguz Gem) usable items, as in Radiant Dawn. Olivi Grass "
    "fills part of a laguz's gauge in either form and transforms a human-form laguz whose gauge it fills. The "
    "Laguz Gem keeps a laguz transformed for the rest of the chapter and transforms it at once (it gains "
    "SID_FIXEDBEAST until the next chapter starts). Neither works on a laguz that already has SID_FIXEDBEAST. "
    "The items themselves come from the laguz-items content pack, or add them to the item data with these IDs.",
    versions={v: _items_edits(v) for v in ALL})
CATALOG.add(laguz_items)
CATALOG.add(Tunable(
    "laguz.olivi_amount", G_LAGUZ, "Olivi Grass gauge fill",
    "Gauge points one use of Olivi Grass adds (Radiant Dawn: half the gauge, 10 of PoR's 20).",
    default=GAUGE_FULL_DEFAULT // 2, minimum=1, maximum=100, unit="",
    versions={v: (Field(_amount_address(v), "imm16s", _word(ppc.addi(0, 5, 0))[:2]),) for v in ALL},
    requires=(laguz_items,)))
