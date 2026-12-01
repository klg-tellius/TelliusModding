"""Radiant Dawn: poison tuning and a fixed-damage staff (RFEE01; PAL/JP through rd_regions).

Poison (research/rd/PHASE_NOTES.md, "Poison damage and duration"):

* ``queue_phase_hp_updates`` takes ``GetRnd(n) + minimum`` HP from a poisoned unit at the
  start of its army's phase: ``li r3,3`` at 0x80054410 (n) and ``addi r0,r3,1`` at 0x80054418
  (the minimum). ``GetRnd(1)`` is always 0, so n = 1 makes the damage fixed. The sum is
  sign-extended from a byte, so it stays at or below 127.
* combat poisons for 5 phases (``li r5,5`` at 0x8002A678, the argument of
  ``apply_poison_status``), +1 when the target is hit outside its own army's phase. The counter
  is three bits, so 6 is the largest duration that survives the +1.

Fixed-damage staff. A staff's effect is the ``IID_<name>_UFX`` record the item-use code finds
by name (``FUN_80111850`` appends "_UFX" to the item ID and looks it up in the name hash), so an
item with a new ID gets an effect once a record is registered under that name:

* the last registration call of ``register_staff_use_effect_handlers`` (0x801C9FA8, Matrona)
  goes to a cave routine that also registers ``IID_DAMAGEROD_UFX``. Its record copies the Sleep
  staff's (0x8038AC18): the same "has a target" test and the same target list (enemies the user
  could attack, ``FUN_8003bff0``), with its own use step.
* the use step builds the staff exchange like ``use_sleep_staff_effect`` (0x801C8FE8), skips
  the hit roll, sets the target copy's HP (record + 0x4A0) to HP - the staff's Might (at
  least 1, forge bonus included, ``FUN_80110DA8``) through the clamping HP setter
  ``FUN_80126D9C``, records a hit, grants the staff EXP (``FUN_8006C794``) and plays the Sleep
  staff's use presentation (``FUN_800E79B8``). It sets a flag in the cave.
* the staff sequence ``E_RodSeq`` writes the exchange back to the units (``FUN_80049558``)
  but has no death step. Its next step (the pointer word at 0x8037AEB0, ``FUN_80049618``) is
  aimed at a cave routine that, when the flag is set, starts the death fade of a unit the
  exchange left at 0 HP (``FUN_8004966C``, as ``E_BattleSeq`` does) and applies the defeat
  (``handle_unit_defeat``, as the falling-rock sequence ``E_RocDam`` does), then runs the
  original step.

Staves are not combat: no counterattack, no weapon triangle, no combat skills.
"""

from __future__ import annotations

from . import ppc
from .catalog import CATALOG, CAVE_ADDRESS, Edit, Field, Patch, Tunable, in_cave

RFEE01 = "RFEE01"
G_RD_STAVES = "Staves and status"

# Poison
_POISON_SPREAD = 0x80054410      # li r3,3: GetRnd's exclusive maximum
_POISON_MINIMUM = 0x80054418     # addi r0,r3,1
_POISON_DURATION = 0x8002A678    # li r5,5

# Damage staff: functions and data (RFEE01)
_REGISTER_UFX = 0x80076D48       # register a name in the name hash (name, value)
_REGISTER_LAST = 0x801C9FA8      # bl _REGISTER_UFX for IID_MATRONA_UFX
_SLEEP_UFX = 0x8038AC18          # IID_SLEEP_UFX record: has-target test, flags, target list, use
_EXCHANGE = 0x803C8E80           # staff/combat exchange record; the target copy is at +0x4A0
_PENDING_ACTION = 0x803CA870     # actor +0, target +4, item slot (s8) +0xE
_INIT_EXCHANGE = 0x80026C44      # (exchange, actor, target)
_SET_EXCHANGE_ITEM = 0x8002C0EC  # (exchange, item slot)
_ACTION_ITEM = 0x80044FD0        # (pending action) -> the used item slot
_ITEM_MIGHT = 0x80110DA8         # (item slot) -> Might + forge bonus, at least 1
_SET_HP = 0x80126D9C             # (unit, hp) clamped to 0..max HP
_RECORD_HIT = 0x8002C06C         # (exchange, hit)
_STAFF_EXP = 0x8006C794          # (exchange)
_SLEEP_PRESENTATION = 0x800E79B8 # (process, 0)
_DEAD_IN_EXCHANGE = 0x8002C590   # (exchange) -> the copy at 0 HP, or 0
_START_DEATH_FADE = 0x8004966C   # (process): fade (or withdrawal) of the unit the exchange killed
_DEFEAT = 0x8011E414             # handle_unit_defeat(unit)
_RODSEQ_STEP = 0x8037AEB0        # E_RodSeq: call_yield_if_0 FUN_80049618
_RODSEQ_ORIGINAL = 0x80049618

# Cave (Radiant Dawn leaves 0xC40-0xFFF free)
_REGISTER = CAVE_ADDRESS + 0xD00
_USE = CAVE_ADDRESS + 0xD80
_DEATH = CAVE_ADDRESS + 0xE40
_RECORD = CAVE_ADDRESS + 0xEC0   # 5 words, filled when the handlers are registered
_FLAG = CAVE_ADDRESS + 0xED4     # 1 between the damage staff's use and its sequence's death step
_NAME = CAVE_ADDRESS + 0xED8
ITEM_ID = "IID_DAMAGEROD"
_NAME_BYTES = (ITEM_ID + "_UFX").encode("ascii") + b"\0"
_END = CAVE_ADDRESS + 0xF00


def _hi(address: int) -> int:
    return ((address + 0x8000) >> 16) & 0xFFFF


def _lo(address: int) -> int:
    return ppc.sext16(address & 0xFFFF)


def _load(register: int, address: int) -> tuple[int, int]:
    return ppc.lis(register, ppc.sext16(_hi(address))), ppc.addi(register, register, _lo(address))


def _code(address: int, program) -> bytes:
    return b"".join(word.to_bytes(4, "big") for word in ppc.assemble(address, program))


def _register_code() -> bytes:
    """Replaces the Matrona registration call: makes it, then registers the damage staff."""
    return _code(_REGISTER, (
        ppc.stwu(1, -0x10, 1),
        ppc.MFLR_R0,
        ppc.stw(0, 0x14, 1),
        ("bl", _REGISTER_UFX),                 # IID_MATRONA_UFX (r3, r4 set by the caller)
        *_load(3, _SLEEP_UFX),
        *_load(4, _RECORD),
        ppc.lwz(0, 0, 3), ppc.stw(0, 0, 4),
        ppc.lwz(0, 4, 3), ppc.stw(0, 4, 4),
        ppc.lwz(0, 8, 3), ppc.stw(0, 8, 4),
        *_load(5, _USE),
        ppc.stw(5, 12, 4),
        ppc.li(5, 0),
        ppc.stw(5, 16, 4),
        *_load(3, _NAME),
        ("bl", _REGISTER_UFX),                 # IID_DAMAGEROD_UFX -> the record (r4)
        ppc.lwz(0, 0x14, 1),
        ppc.MTLR_R0,
        ppc.addi(1, 1, 0x10),
        ppc.BLR,
    ))


def _use_code() -> bytes:
    """The damage staff's use step (r3 = the sequence's process)."""
    return _code(_USE, (
        ppc.stwu(1, -0x20, 1),
        ppc.MFLR_R0,
        ppc.stw(0, 0x24, 1),
        ppc.stmw(28, 0x10, 1),
        ppc.mr(28, 3),
        *_load(31, _PENDING_ACTION),
        *_load(29, _EXCHANGE),
        ppc.mr(3, 29), ppc.lwz(4, 0, 31), ppc.lwz(5, 4, 31),
        ("bl", _INIT_EXCHANGE),
        ppc.lbz(4, 0xE, 31), ppc.extsb(4, 4), ppc.mr(3, 29),
        ("bl", _SET_EXCHANGE_ITEM),
        ppc.mr(3, 31),
        ("bl", _ACTION_ITEM),
        ("bl", _ITEM_MIGHT),                   # r3 = damage
        ppc.addi(30, 29, 0x4A0),               # the target's copy
        ppc.lbz(4, 0x114, 30), ppc.extsb(4, 4),
        ppc.subf(4, 3, 4),                     # HP - damage (the setter clamps at 0)
        ppc.mr(3, 30),
        ("bl", _SET_HP),
        ppc.mr(3, 29), ppc.li(4, 1),
        ("bl", _RECORD_HIT),
        ppc.mr(3, 29),
        ("bl", _STAFF_EXP),
        ppc.mr(3, 28), ppc.li(4, 0),
        ("bl", _SLEEP_PRESENTATION),
        ppc.lis(3, ppc.sext16(_hi(_FLAG))), ppc.li(0, 1), ppc.stw(0, _lo(_FLAG), 3),
        ppc.li(3, 0),
        ppc.lmw(28, 0x10, 1),
        ppc.lwz(0, 0x24, 1),
        ppc.MTLR_R0,
        ppc.addi(1, 1, 0x20),
        ppc.BLR,
    ))


def _death_code() -> bytes:
    """E_RodSeq's step after the write-back (r3 = the process): the damage staff's kill, then
    the original step."""
    return _code(_DEATH, (
        ppc.stwu(1, -0x10, 1),
        ppc.MFLR_R0,
        ppc.stw(0, 0x14, 1),
        ppc.stw(31, 0xC, 1),
        ppc.mr(31, 3),
        ppc.lis(4, ppc.sext16(_hi(_FLAG))),
        ppc.lwz(0, _lo(_FLAG), 4),
        ppc.cmpwi(0, 0),
        ("eq", "original"),
        ppc.li(0, 0),
        ppc.stw(0, _lo(_FLAG), 4),
        *_load(3, _EXCHANGE),
        ("bl", _DEAD_IN_EXCHANGE),
        ppc.cmpwi(3, 0),
        ("eq", "original"),
        ppc.lwz(3, 0x3F0, 3),                  # the map unit behind the copy
        ppc.cmpwi(3, 0),
        ("eq", "original"),
        ppc.stw(3, 8, 1),
        ppc.mr(3, 31),
        ("bl", _START_DEATH_FADE),
        ppc.lwz(3, 8, 1),
        ("bl", _DEFEAT),
        "original",
        ppc.mr(3, 31),
        ("bl", _RODSEQ_ORIGINAL),
        ppc.lwz(31, 0xC, 1),
        ppc.lwz(0, 0x14, 1),
        ppc.MTLR_R0,
        ppc.addi(1, 1, 0x10),
        ppc.BLR,
    ))


_register = _register_code()
_use = _use_code()
_death = _death_code()
assert _REGISTER + len(_register) <= _USE and _USE + len(_use) <= _DEATH
assert _DEATH + len(_death) <= _RECORD and _NAME + len(_NAME_BYTES) <= _END
assert in_cave(_REGISTER, _END - _REGISTER)


def _word(value: int) -> bytes:
    return value.to_bytes(4, "big")


DAMAGE_STAFF = CATALOG.add(Patch(
    "rd.staves.damage_staff", G_RD_STAVES, "Fixed-damage staff (IID_DAMAGEROD)",
    f"Gives the item {ITEM_ID} a staff effect: it always hits one enemy in range and removes "
    "exactly its Might in HP (forges included), with no counterattack. A target left at 0 HP "
    "dies. Add an item with this ID in Game Data (weapon type rod; Might = damage, Min/Max "
    "range = range, 255 = Magic / 2). The animation is the Sleep staff's.",
    {RFEE01: (
        Edit(_REGISTER_LAST, _word(ppc.bl(_REGISTER_LAST, _REGISTER_UFX)),
             _word(ppc.bl(_REGISTER_LAST, _REGISTER))),
        Edit(_RODSEQ_STEP, _word(_RODSEQ_ORIGINAL), _word(_DEATH)),
        Edit(_REGISTER, bytes(len(_register)), _register),
        Edit(_USE, bytes(len(_use)), _use),
        Edit(_DEATH, bytes(len(_death)), _death),
        Edit(_RECORD, bytes(0x18), bytes(0x18), wild=((0, 0x18),)),
        Edit(_NAME, bytes(len(_NAME_BYTES)), _NAME_BYTES),
    )}))

CATALOG.add(Tunable(
    "rd.poison.damage_minimum", G_RD_STAVES, "Poison damage (minimum)",
    "HP a poisoned unit loses at the start of its army's phase, before the random part. Retail 1 "
    "(1 to 3 HP).",
    default=1, minimum=0, maximum=100, unit="HP",
    versions={RFEE01: (Field(_POISON_MINIMUM, "imm16s", expect=bytes.fromhex("3803")),)}))
CATALOG.add(Tunable(
    "rd.poison.damage_values", G_RD_STAVES, "Poison damage (possible values)",
    "How many damage values poison can roll, starting at the minimum: 3 in retail (1, 2 or 3 HP); "
    "1 makes poison damage fixed.",
    default=3, minimum=1, maximum=27,
    versions={RFEE01: (Field(_POISON_SPREAD, "imm16s", expect=bytes.fromhex("3860")),)}))
CATALOG.add(Tunable(
    "rd.poison.duration", G_RD_STAVES, "Poison duration",
    "Phases a poison weapon's hit lasts (one more when the hit lands outside the target's own "
    "phase). Retail 5.",
    default=5, minimum=1, maximum=6, unit="phases",
    versions={RFEE01: (Field(_POISON_DURATION, "imm16s", expect=bytes.fromhex("38A0")),)}))
