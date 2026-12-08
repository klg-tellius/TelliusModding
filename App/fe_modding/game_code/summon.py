"""PoR ``unit.summon``: a Summon item that calls a Phantom, a player unit that appears next to the summoner.

How it works (research/SUMMONER_PACK_PLAN.md; US addresses, PAL and JP found by matching the code):

- **The Phantom is a deployment group.** Every name the game looks up (characters, the dispos sections,
  usable-item records, BGM) sits in one table (``register_scene_info_by_name`` / ``hash_lookup_by_name_a``). At
  boot the hook registers ``SUMMON_PHANTOM`` there, pointing at a one-unit section kept with the hook code:
  ``PID_PHANTOM`` of class ``JID_PHANTOM`` holding ``IID_PHANTOM``, player army, autolevel. The Summon item's
  use effect writes the summoner's tile and level into that record, and the class (``JID_PHANTOM2`` when the
  summoner has ``SID_HIGHER``, a promoted class, else ``JID_PHANTOM``), and calls the retail
  ``deploy_reinforcement_group_by_name("SUMMON_PHANTOM", item-use process, mode 3)``. That does the rest as for
  any reinforcement (a free unit slot, the nearest free tile, facing, models, the map refresh), and mode 3 is
  DisposWarp's: the Phantom appears with the Warp staff's warp-in on its tile. The section's
  tile-check byte is set, or the loader would drop a unit whose spawn tile is taken (the summoner's).
- **The items.** Each Summon item in :data:`KINDS` (``IID_SUMMON`` axe, ``IID_SUMMON_L`` lance, ``IID_SUMMON_B``
  bow, ``IID_SUMMON_M`` mage, ``IID_SUMMON_T`` tiger, ``IID_SUMMON_H`` hawk) gets a use record ``<item>_UFX`` (registered next to the retail ones, on the call before the one
  ``laguz.items`` hooks) whose effect fills the shared record with that kind's character, class and weapon. Only
  a unit with skill 71 (``SID_EVILEYE``: no unit, class or code uses it in retail) can use them. Using one takes
  no charge and ends the summoner's action. A promoted summoner (``SID_HIGHER``) gets the kind's promoted class,
  and the axe Phantom Lord also gets a bow, as a Warrior has. The tiger and hawk kinds hold no item: their
  classes are beast forms with ``SID_FIXEDBEAST``, so the unit is built with the innate claws or beak and never
  changes back.
- **One Phantom of each kind.** Each kind has its own character, so summoning a kind whose Phantom lives moves
  it next to the summoner (the retail reinforcement rule for a unit that already exists).
- **Death.** ``handle_unit_death_list_move`` (US 0x8003E8DC) puts a dead player unit in the dead list, from
  which the spawn code never brings it back. Its player-list test now sends the Phantom down the enemy branch
  instead: the slot is cleared and returned to the free pool, so the next Summon makes a new one.
- **Chapter end.** The three calls of ``append_chapter_clear_history_entry`` (the chapter-complete steps) go
  through a stub that releases the Phantom the same way, so it never reaches the base, the roster or a save.

The code and its data live in MetroTRK's register and memory read/write handlers, which only the TRK packet
dispatcher calls (they run only with a hardware debugger attached), like the battle window port's hooks.
"""

from __future__ import annotations

from . import ppc
from .catalog import CATALOG, Edit, Patch

US, EU, JP = "GFEE01", "GFEP01", "GFEJ01"
ALL = (US, EU, JP)
G_UNITS = "Units"

# -- retail routines and sites ---------------------------------------------------------------------
HASH = {US: 0x8000D354, EU: 0x8000D47C, JP: 0x8000D330}           # hash_lookup_by_name_a(name)
REGISTER = {US: 0x8000D3EC, EU: 0x8000D514, JP: 0x8000D3C8}       # register_scene_info_by_name(name, value)
HAS = {US: 0x80105BC0, EU: 0x80106398, JP: 0x80103538}            # actor_has_flag_or_skill(mask, id)
FIND_UNIT = {US: 0x80016BDC, EU: 0x80016CB8, JP: 0x800163A0}      # find_unit_by_name(pid)
DEPLOY = {US: 0x80105F0C, EU: 0x801066E4, JP: 0x80103884}         # deploy_reinforcement_group_by_name(name, parent, mode)
UNLINK = {US: 0x800156A0, EU: 0x8001577C, JP: 0x80014E64}         # unlink_unit_from_faction_list(list, unit)
APPEND = {US: 0x80015718, EU: 0x800157F4, JP: 0x80014EDC}         # append_unit_to_faction_list(list, unit)
INIT_UNIT = {US: 0x8003B6F0, EU: 0x8003B890, JP: 0x8003A9E0}      # init_unit_struct(unit, -1)
LISTS = {US: 0x802CA264, EU: 0x802D4744, JP: 0x802C8364}          # eight 12-byte list heads; +0x30 = free pool
ITEM_CONTEXT = {US: 0x802EF4C8, EU: 0x802F99A8, JP: 0x802ED5C8}   # +0 the unit using an item
# map_tile_occupant_index_grid: one byte per tile (x + 0x40 * y), the occupant's slot + 1 (find_nearest_unoccupied_tile)
GRID = {US: 0x802CA525, EU: 0x802D4A05, JP: 0x802C8625}
# register_consumable_item_use_effects: `bl register_key_item_theft_handlers`, the call before laguz.items' site
USE_REG_SITE = {US: (0x800A64F4, 0x8010554C), EU: (0x800A65F0, 0x80105D24), JP: (0x800A48B8, 0x80102F1C)}
# handle_unit_death_list_move: `cmplwi r0,0` on the unit's list id (r31 = unit); the free-pool branch
DEATH = {US: 0x8003E8DC, EU: 0x8003EA7C, JP: 0x8003DBA0}
DEATH_SITE = {v: DEATH[v] + 0x70 for v in ALL}
DEATH_FREE = {US: DEATH[US] + 0x108, EU: DEATH[EU] + 0x108, JP: DEATH[JP] + 0x11C}
CLEAR = {US: 0x8014DA88, EU: 0x8014EE10, JP: 0x8014AEB0}          # append_chapter_clear_history_entry
CLEAR_SITES = {US: (0x8002E098, 0x8002E20C, 0x8002E3A0), EU: (0x8002E238, 0x8002E3AC, 0x8002E540),
               JP: (0x8002D46C, 0x8002D5E0, 0x8002D774)}
# MetroTRK trk_read_register_range + trk_do_read_registers + trk_handle_write_memory + trk_handle_read_memory
# (contiguous, 0x9F0 bytes): debugger packet handlers that only TRKDispatchMessage branches to
TRK = {US: 0x80227444, EU: 0x802301A0, JP: 0x80221BF8}
TRK_SIZE = 0x9F0

CMPLWI_R0_0 = 0x28000000
SUMMON_SKILL = 71              # SID_EVILEYE
PROMOTED_SKILL = 2             # SID_HIGHER: every promoted class has it
UNIT_PERSON, UNIT_LIST, UNIT_HANDLE, UNIT_LEVEL, UNIT_X, UNIT_Y, UNIT_FLAGS = (
    0x188, 0x190, 0x198, 0x19A, 0x19E, 0x19F, 0x1BC)

GROUP_NAME = "SUMMON_PHANTOM"
# deploy_reinforcement_group_by_name's placement mode as DisposWarp (US 0x801A1604) passes it: units are placed as
# in mode 0, then execute_unit_movement_sequence (0x801065A8) starts the Warp process
# (start_blocking_animation_process, the one UnitWarpOut uses) on each unit's tile instead of walking it there
WARP_MODE = 3


class Kind:
    """One Summon item and the Phantom it calls: ``item`` (its use record is ``<item>_UFX``), the Phantom's
    character, its class for an unpromoted and for a promoted summoner, the weapon it holds, and an extra item only
    the promoted Phantom gets (or None)."""

    def __init__(self, item, person, job, promoted_job, weapon, promoted_extra=None):
        self.item, self.person, self.job, self.promoted_job = item, person, job, promoted_job
        self.weapon, self.promoted_extra = weapon, promoted_extra


#: The Summon items. Each Phantom has its own character, so one of each kind can be on the map; summoning a kind
#: whose Phantom lives moves that Phantom.
KINDS = (
    Kind("IID_SUMMON", "PID_PHANTOM", "JID_PHANTOM", "JID_PHANTOM2", "IID_PHANTOM", "IID_PHANTOM_B"),
    Kind("IID_SUMMON_L", "PID_PHANTOM_L", "JID_PHANTOM_L", "JID_PHANTOM_L2", "IID_PHANTOM_L"),
    Kind("IID_SUMMON_B", "PID_PHANTOM_B", "JID_PHANTOM_B", "JID_PHANTOM_B2", "IID_PHANTOM_B"),
    Kind("IID_SUMMON_M", "PID_PHANTOM_M", "JID_PHANTOM_M", "JID_PHANTOM_M2", "IID_PHANTOM_M"),
    # laguz: the class's innate claws or beak are equipped when the unit is built, so no item
    Kind("IID_SUMMON_T", "PID_PHANTOM_T", "JID_PHANTOM_T", "JID_PHANTOM_T2", None),
    Kind("IID_SUMMON_H", "PID_PHANTOM_H", "JID_PHANTOM_H", "JID_PHANTOM_H2", None),
)
# the first kind's names (the original single Summon)
ITEM_ID, PERSON_ID, CLASS_ID, WEAPON_ID = KINDS[0].item, KINDS[0].person, KINDS[0].job, KINDS[0].weapon
PROMOTED_CLASS_ID = KINDS[0].promoted_job

# -- data layout (offsets from DATA) ---------------------------------------------------------------
CODE_ROOM = 0x340
UFX_RECORD = 0                                   # per kind: [can_use, 0x01000000, 0, apply_<n>]
TABLE = UFX_RECORD + 0x10 * len(KINDS)           # per kind: [pid, job, promoted job, weapon, promoted extra or 0]
TABLE_STRIDE = 0x14
SECTION = TABLE + TABLE_STRIDE * len(KINDS)      # [count, mode 4, tile-check, group] + one 0x6C dispos record
RECORD = SECTION + 4
STRINGS = RECORD + 0x6C                          # NUL-terminated names, packed
# dispos record fields (CHAPTER_DATA_NOTES 5.1)
R_PID, R_JID, R_ITEM0, R_ITEM1, R_SEQ_ATTACK, R_SEQ_MOVE, R_SEQ_HEAL, R_MTYPE = (
    0x00, 0x04, 0x0C, 0x10, 0x4C, 0x50, 0x54, 0x58)
R_X, R_Y, R_X2, R_Y2, R_LEVEL, R_FACTION, R_FLAGS = 0x5C, 0x5D, 0x5E, 0x5F, 0x60, 0x61, 0x62
FLAG_AUTOLEVEL = 0x01
FIXED_STRINGS = (GROUP_NAME, "SEQ_NOATTACK", "SEQ_NOMOVE", "SEQ_NOHEAL", "MTYPE_NORMAL")


def _strings() -> list[str]:
    out = list(FIXED_STRINGS)
    for k in KINDS:
        for text in (k.item + "_UFX", k.person, k.job, k.promoted_job, k.weapon, k.promoted_extra):
            if text and text not in out:
                out.append(text)
    return out


def _string_offsets() -> dict[str, int]:
    out, at = {}, STRINGS
    for text in _strings():
        out[text] = at
        at += len(text) + 1
    return out


STRING_AT = _string_offsets()
DATA_SIZE = (max(STRING_AT[t] + len(t) + 1 for t in STRING_AT) + 3) & ~3


def _word(value: int) -> bytes:
    return (value & 0xFFFFFFFF).to_bytes(4, "big")


def _hi(address: int) -> int:
    return ppc.sext16(((address + 0x8000) >> 16) & 0xFFFF)


def _lo(address: int) -> int:
    return ppc.sext16(address & 0xFFFF)


def _load(register: int, address: int) -> tuple[int, int]:
    return ppc.lis(register, _hi(address)), ppc.addi(register, register, _lo(address))


def data_address(v: str) -> int:
    return TRK[v] + CODE_ROOM


def _program(v: str) -> list:
    data = data_address(v)
    s = {text: data + offset for text, offset in STRING_AT.items()}
    record = data + RECORD
    table = data + TABLE
    context = ITEM_CONTEXT[v]

    def pop(size: int, saved=(31, 30, 29)) -> list:
        """Restore LR and the saved registers of a ``size`` frame (r3 at 8, r29.. below the LR slot)."""
        out = [ppc.lwz(3, 8, 1)]
        out += [ppc.lwz(r, size - 4 - 4 * (n + 1), 1) for n, r in enumerate(saved)]
        return out + [ppc.lwz(0, size + 4, 1), ppc.MTLR_R0, ppc.addi(1, 1, size)]

    def push(size: int, saved=(31, 30, 29)) -> list:
        out = [ppc.stwu(1, -size, 1), ppc.MFLR_R0, ppc.stw(0, size + 4, 1), ppc.stw(3, 8, 1)]
        return out + [ppc.stw(r, size - 4 - 4 * (n + 1), 1) for n, r in enumerate(saved)]

    register = ["register", ppc.stwu(1, -0x10, 1), ppc.MFLR_R0, ppc.stw(0, 0x14, 1)]
    for n, k in enumerate(KINDS):
        register += [*_load(3, s[k.item + "_UFX"]), *_load(4, data + UFX_RECORD + 0x10 * n), ("bl", REGISTER[v])]
    register += [*_load(3, s[GROUP_NAME]), *_load(4, data + SECTION), ("bl", REGISTER[v]),
                 ppc.lwz(0, 0x14, 1), ppc.MTLR_R0, ppc.addi(1, 1, 0x10), ("b", USE_REG_SITE[v][1])]
    stubs = []
    for n in range(len(KINDS)):
        stubs += [f"apply_{n}", *_load(6, table + TABLE_STRIDE * n), ("b", "apply")]
    return [
        # boot: register every kind's use record and the Phantom section, then the retail call
        *register,

        # can_use(r3 = unit): the unit has the Summon skill
        "can_use", ppc.stwu(1, -0x10, 1), ppc.MFLR_R0, ppc.stw(0, 0x14, 1),
        ppc.addi(3, 3, UNIT_FLAGS), ppc.li(4, SUMMON_SKILL), ("bl", HAS[v]),
        ppc.lwz(0, 0x14, 1), ppc.MTLR_R0, ppc.addi(1, 1, 0x10), ppc.BLR,

        # apply_<n>(r3 = parent): r6 = that kind's table row
        *stubs,
        # apply: the kind's Phantom appears next to the summoner at its level; no charge is used
        "apply", *push(0x20), ppc.mr(30, 6),
        ppc.lis(31, _hi(context)), ppc.lwz(31, _lo(context), 31),
        *_load(5, record),
        ppc.lbz(0, UNIT_X, 31), ppc.stb(0, R_X, 5), ppc.stb(0, R_X2, 5),
        ppc.lbz(0, UNIT_Y, 31), ppc.stb(0, R_Y, 5), ppc.stb(0, R_Y2, 5),
        ppc.lbz(0, UNIT_LEVEL, 31), ppc.stb(0, R_LEVEL, 5),
        ppc.lwz(0, 0, 30), ppc.stw(0, R_PID, 5), ppc.lwz(0, 12, 30), ppc.stw(0, R_ITEM0, 5),
        # a promoted summoner (SID_HIGHER, from its class) calls the kind's promoted class, with its extra item
        ppc.addi(3, 31, UNIT_FLAGS), ppc.li(4, PROMOTED_SKILL), ("bl", HAS[v]),
        *_load(5, record), ppc.lwz(4, 4, 30), ppc.li(0, 0), ppc.cmpwi(3, 0), ("eq", "apply_class"),
        ppc.lwz(4, 8, 30), ppc.lwz(0, 16, 30),
        "apply_class", ppc.stw(4, R_JID, 5), ppc.stw(0, R_ITEM1, 5),
        # the acting unit is off the occupancy grid until its action ends: put it back so the free-tile
        # search does not choose the summoner's own tile
        ppc.lbz(6, UNIT_Y, 31), ppc.rlwinm(6, 6, 6, 0, 25), ppc.lbz(0, UNIT_X, 31), ppc.add(6, 6, 0),
        *_load(7, GRID[v]), ppc.lbz(0, UNIT_HANDLE, 31), ppc.stbx(0, 7, 6),
        # with the item-use process as parent the deployment runs as the animated reinforcement process, which
        # also queues the new unit's model assets (the instant path drew the Phantom black); in the warp mode
        # the Phantom warps in on its tile, as a DisposWarp group does, instead of walking out of the summoner's
        *_load(3, s[GROUP_NAME]), ppc.lwz(4, 8, 1), ppc.li(5, WARP_MODE), ("bl", DEPLOY[v]),
        *pop(0x20), ppc.li(3, 1), ppc.BLR,

        # death (from DEATH_SITE; r0 = list id, r3 = list head, r31 = unit): a Phantom goes to the free pool
        "death", ppc.cmplwi(0, 0), ("ne", "death_back"),
        *push(0x20, (30, 29)), *_load(30, table), ppc.li(29, len(KINDS)),
        "death_loop", ppc.lwz(3, 0, 30), ("bl", HASH[v]),
        ppc.lwz(0, UNIT_PERSON, 31), ppc.cmplw(0, 3), ("eq", "death_hit"),
        ppc.addi(30, 30, TABLE_STRIDE), ppc.addi(29, 29, -1), ppc.cmpwi(29, 0), ("ne", "death_loop"),
        *pop(0x20, (30, 29)), ppc.li(0, 0), ppc.cmplwi(0, 0),
        "death_back", ("b", DEATH_SITE[v] + 4),
        "death_hit", *pop(0x20, (30, 29)), ("b", DEATH_FREE[v]),

        # chapter clear: release every living Phantom, then the retail call with its arguments
        "clear", *push(0x30), ppc.stw(4, 0xC, 1), ppc.stw(5, 0x10, 1), ppc.stw(6, 0x14, 1),
        *_load(30, table), ppc.li(29, len(KINDS)),
        "clear_loop", ppc.lwz(3, 0, 30), ("bl", FIND_UNIT[v]), ppc.cmpwi(3, 0), ("eq", "clear_next"),
        ppc.mr(31, 3),
        ppc.lwz(3, UNIT_LIST, 31), ppc.mr(4, 31), ("bl", UNLINK[v]),
        ppc.mr(3, 31), ppc.li(4, -1), ("bl", INIT_UNIT[v]),
        *_load(3, LISTS[v] + 0x30), ppc.mr(4, 31), ("bl", APPEND[v]),
        "clear_next", ppc.addi(30, 30, TABLE_STRIDE), ppc.addi(29, 29, -1), ppc.cmpwi(29, 0), ("ne", "clear_loop"),
        ppc.lwz(4, 0xC, 1), ppc.lwz(5, 0x10, 1), ppc.lwz(6, 0x14, 1), *pop(0x30), ("b", CLEAR[v]),
    ]


def labels(v: str) -> dict[str, int]:
    out, address = {}, TRK[v]
    for item in _program(v):
        if isinstance(item, str):
            out[item] = address
        else:
            address += 4
    return out


def _data(v: str) -> bytes:
    data = data_address(v)
    out = bytearray(DATA_SIZE)
    for text, offset in STRING_AT.items():
        raw = text.encode() + b"\0"
        out[offset:offset + len(raw)] = raw
    at = labels(v)

    def ptr(text):
        return data + STRING_AT[text] if text else 0
    for n, k in enumerate(KINDS):
        out[UFX_RECORD + 0x10 * n:UFX_RECORD + 0x10 * (n + 1)] = b"".join(
            _word(w) for w in (at["can_use"], 0x01000000, 0, at[f"apply_{n}"]))
        row = TABLE + TABLE_STRIDE * n
        out[row:row + TABLE_STRIDE] = b"".join(_word(ptr(t)) for t in (
            k.person, k.job, k.promoted_job, k.weapon, k.promoted_extra))
    out[SECTION:SECTION + 4] = bytes((1, 4, 1, 0))          # one unit, mode 4, skip the occupied-tile test, group 0
    first = KINDS[0]
    for field, text in ((R_PID, first.person), (R_JID, first.job), (R_ITEM0, first.weapon),
                        (R_SEQ_ATTACK, "SEQ_NOATTACK"), (R_SEQ_MOVE, "SEQ_NOMOVE"), (R_SEQ_HEAL, "SEQ_NOHEAL"),
                        (R_MTYPE, "MTYPE_NORMAL")):
        out[RECORD + field:RECORD + field + 4] = _word(ptr(text))
    out[RECORD + R_LEVEL] = 1
    out[RECORD + R_FACTION] = 0
    out[RECORD + R_FLAGS] = FLAG_AUTOLEVEL
    return bytes(out)


def block(v: str) -> bytes:
    """The code and data written over the TRK handlers."""
    code = b"".join(_word(w) for w in ppc.assemble(TRK[v], _program(v)))
    if len(code) > CODE_ROOM:
        raise AssertionError(f"summon code is {len(code):#x} bytes, room {CODE_ROOM:#x}")
    out = code + bytes(CODE_ROOM - len(code)) + _data(v)
    assert len(out) <= 0x900          # item.bound's stub uses the rest of the TRK block
    return out


# sha1 of the retail TRK bytes the block replaces (length len(block)), per version
TRK_SHA1 = {
    US: "bdaf94a44f6939fd30a9c72dd3dbf059036f4602",
    EU: "7e564efc0b35fc74dfdd4b34f50f000880d9a965",
    JP: "1e09ff1c281c1d6eea595451dd0464ed5955e958",
}


def _call_edit(site: int, original: int, target: int) -> Edit:
    return Edit(site, _word(ppc.bl(site, original)), _word(ppc.bl(site, target)))


def edits(v: str) -> tuple[Edit, ...]:
    at = labels(v)
    site, theft = USE_REG_SITE[v]
    return (Edit(TRK[v], b"", block(v), original_sha1=TRK_SHA1[v]),
            _call_edit(site, theft, at["register"]),
            Edit(DEATH_SITE[v], _word(CMPLWI_R0_0), _word(ppc.b(DEATH_SITE[v], at["death"]))),
            *(_call_edit(s, CLEAR[v], at["clear"]) for s in CLEAR_SITES[v]))


summon = Patch(
    "unit.summon", G_UNITS, "Summon a Phantom",
    "Adds Summon items: a unit with skill 71 (SID_EVILEYE, unused in vanilla) uses one to call a Phantom on the "
    "nearest free tile, at the summoner's level, as a player unit that can act at once. IID_SUMMON calls "
    "PID_PHANTOM (JID_PHANTOM, IID_PHANTOM), IID_SUMMON_L calls PID_PHANTOM_L (JID_PHANTOM_L, IID_PHANTOM_L) and "
    "IID_SUMMON_B calls PID_PHANTOM_B (JID_PHANTOM_B, IID_PHANTOM_B), IID_SUMMON_M calls PID_PHANTOM_M "
    "(JID_PHANTOM_M, IID_PHANTOM_M), and IID_SUMMON_T and IID_SUMMON_H call PID_PHANTOM_T and PID_PHANTOM_H "
    "(JID_PHANTOM_T, JID_PHANTOM_H) with no item: give those classes an innate weapon. A promoted summoner (SID_HIGHER) calls the "
    "class with a 2 added (JID_PHANTOM2 ...); JID_PHANTOM2 also gets IID_PHANTOM_B. The items never run out; using "
    "one ends the summoner's action. Summoning a kind again moves its Phantom next to the summoner. A Phantom that "
    "dies or is still there when the chapter ends is removed, so it never reaches the base or a save. The summoner "
    "content pack adds the items, characters, classes and weapons.",
    versions={v: edits(v) for v in ALL})
CATALOG.add(summon)
