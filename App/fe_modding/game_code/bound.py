"""PoR ``item.bound``: the item property ``bound``, an item its holder cannot hand over.

A bound item cannot be traded, sent to or stored in the convoy, or discarded, like a laguz's ``fang`` strike, but
any unit can wield it (a fang item needs a transformed laguz). The summoner pack's Phantom weapons use it, with
``valuable`` (no discard, no sale) and ``infinity``, so a Phantom keeps the weapon it is called with.

How it works (US addresses; PAL and JP found by matching the code):

- **The token.** ``apply_item_property_flag_token`` (US 0x8001DE1C; r30 = item, r31 = token) is a chain of
  ``strcmp`` tests, one per token, each ``bne`` going to the next. One ``bne`` (an earlier one than those
  ``weapon.series`` and ``weapon.nostr`` hook) now goes to a stub that tries ``bound`` before the next test and
  sets flags-B bit 0x100 (item +0x3C), which no retail token sets and no code reads.
- **The gates.** Every place that refuses to move a ``fang`` item (flags B 0x200) loads that mask as
  ``li r3,0x200`` before ``and r3,r5,r3`` (or ``and r3,r6,r3``) on flags B. Those loads become ``li r3,0x300``:
  the item-menu Trade and Send entries, the trade screens' two item grids, the convoy send / store handlers and
  windows, the discard menu and ``check_unit_equipment_valid``. The fang tests that are not about moving an item
  (the battle preview's weapon names, the forecast, the innate-weapon Unequip entry, the base Equip and Discard
  lists) are left alone. Selling and discarding are refused by ``valuable`` (flags A 0x200) as in retail.

The stub lives in the unused tail of the MetroTRK block that ``unit.summon`` uses (after its 0x660 bytes).
"""

from __future__ import annotations

import hashlib

from . import ppc
from .catalog import CATALOG, Edit, Patch
from .series_weapons import STRCMP
from .summon import TRK, TRK_SIZE

US, EU, JP = "GFEE01", "GFEP01", "GFEJ01"
ALL = (US, EU, JP)
G_WEAPONS = "Weapons and items"

TOKEN = "bound"
BIT = 0x100                    # flags B (item +0x3C)
FANG_MASK, BOUND_MASK = 0x38600200, 0x38600300      # li r3,0x200 / li r3,0x300

# apply_item_property_flag_token: (a `bne next` in the chain, its word, next compare, end of the chain)
PARSE = {US: (0x8001E448, 0x40820018, 0x8001E460, 0x8001E4B8),
         EU: (0x8001E590, 0x40820018, 0x8001E5A8, 0x8001E600),
         JP: (0x8001D98C, 0x40820014, 0x8001D9A0, 0x8001D9FC)}

#: the flags-B ``li r3,0x200`` loads widened to 0x300, per version, in the same order (the functions, US):
#: item_action_menu_entry_check_availability (Send), the item menu's Trade entry (slot 6 of vtable 0x80287D1C),
#: process_vertical_item_grid_input, process_2d_item_grid_input (the trade screens), process_item_drop_menu,
#: check_unit_equipment_valid, move_inventory_to_convoy, handle_equip_inventory_selection_input (store),
#: convoy_item_menu_send_handler, construct_convoy_window_focus_category_list (4) and _unit_list (4)
GATES = {
    US: (0x80074668, 0x80075A64, 0x800ABF28, 0x800AC690, 0x8016FA5C, 0x8016FE1C, 0x8016FF88, 0x8017055C,
         0x80173800, 0x801745B4, 0x80174664, 0x80174748, 0x801747F8, 0x801754F8, 0x801755A8, 0x8017568C,
         0x8017573C),
    EU: (0x80075280, 0x8007667C, 0x800AC240, 0x800AC9A8, 0x80171328, 0x801716E8, 0x80171854, 0x80171E28,
         0x801750CC, 0x80175E80, 0x80175F30, 0x80176014, 0x801760C4, 0x80176DC4, 0x80176E74, 0x80176F58,
         0x80177008),
    JP: (0x800733CC, 0x800747CC, 0x800AA268, 0x800AA9D0, 0x8016D0D8, 0x8016D498, 0x8016D604, 0x8016DBD8,
         0x80170E68, 0x80171C1C, 0x80171CCC, 0x80171DB0, 0x80171E60, 0x80172B60, 0x80172C10, 0x80172CF4,
         0x80172DA4),
}

STUB_OFFSET = 0x900            # in the TRK block; unit.summon's block ends before it
STUB_SIZE = TRK_SIZE - STUB_OFFSET
# sha1 of the retail TRK bytes the stub replaces (STUB_SIZE bytes at TRK + STUB_OFFSET), per version
STUB_SHA1 = {
    US: "028811d1db221d4e442cf056b512bfe565e36f4d",
    EU: "b6c6a15ce92ee39878b7aa778dcbf7f7953a8114",
    JP: "82e14c3368026f517fe6548d87a213acf123f8d6",
}


def _word(value: int) -> bytes:
    return (value & 0xFFFFFFFF).to_bytes(4, "big")


def stub_address(v: str) -> int:
    return TRK[v] + STUB_OFFSET


def stub(v: str) -> bytes:
    """The parser stub: entered from the hooked ``bne`` with cr0 from the retail token's ``cmpwi r3,0``."""
    site, _bne, next_test, end = PARSE[v]
    origin = stub_address(v)
    name = origin + 0x40
    program = [
        ("ne", "try"), ("b", site + 4),                                    # the retail token matched
        "try", ppc.mr(3, 31),
        ppc.lis(4, ppc.sext16(((name + 0x8000) >> 16) & 0xFFFF)), ppc.addi(4, 4, ppc.sext16(name & 0xFFFF)),
        ("bl", STRCMP[v]), ppc.cmpwi(3, 0), ("ne", "next"),
        ppc.lwz(0, 0x3C, 30), ppc.ori(0, 0, BIT), ppc.stw(0, 0x3C, 30), ("b", end),
        "next", ("b", next_test)]
    code = b"".join(_word(w) for w in ppc.assemble(origin, program))
    assert len(code) <= 0x40, hex(len(code))
    raw = TOKEN.encode() + b"\0"
    out = code + bytes(0x40 - len(code)) + raw
    return out + bytes(STUB_SIZE - len(out))


def retail_sha1(dol, v: str) -> str:
    return hashlib.sha1(dol.read(stub_address(v), STUB_SIZE)).hexdigest()


def edits(v: str) -> tuple[Edit, ...]:
    site, bne, _next, _end = PARSE[v]
    return (Edit(stub_address(v), b"", stub(v), original_sha1=STUB_SHA1[v]),
            Edit(site, _word(bne), _word(ppc.b(site, stub_address(v)))),
            *(Edit(a, _word(FANG_MASK), _word(BOUND_MASK)) for a in GATES[v]))


bound = Patch(
    "item.bound", G_WEAPONS, "Bound items (bound)",
    "Adds the item property 'bound': its holder cannot trade it, send it to or store it in the convoy, or "
    "discard it, as with a laguz's strikes, but any unit can wield it. Add 'valuable' too to stop it being sold. "
    "The summoner pack gives it to the Phantoms' weapons; without this patch the game ignores it.",
    versions={v: edits(v) for v in ALL})
CATALOG.add(bound)
