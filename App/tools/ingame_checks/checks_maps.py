"""Radiant Dawn map data in the game (RD inventory MAP-01, MAP-02, MAP-04), on the Prologue's ``bmap0101``.

Every check jumps into the Prologue (Hard) and screenshots the first player phase. ``MAPBASE`` is the
unedited reference all the others are compared with (one retail run instead of one per check):

* ``MS_<field>``: one ``mapshader`` control changed (8-bit values inverted, the signed one negated), as
  Map Settings writes it (``patch_shader_field``). The water pass is already confirmed.
* ``MP_<group>_<bit>``: one prop-flag bit flipped on the market stalls (``mrkt_*``, on screen at the start)
  through ``patch_object_field``, as the map's prop panel writes it.
* ``MC``: the terrain-height ceiling (MAP-02) from 1.0 to 0.25.

The judge records how much of the map changed and keeps the shots; what a change means is read from the
pictures (the results table says "differs" or "no visible change"). A bit with no visible change can still
work off screen, so "no visible change" is reported, not failed.
"""
from __future__ import annotations

import json

from .core import ROOT, Check, Jump
from .oracles import map_shot, region_diff

FOLDER = "bmap0101"
STALLS = "mrkt"
MAP_AREA = (0.0, 0.22, 1.0, 0.88)
SKIP_SHADER = {"water"}


def _edit_map_bin(ctx, edit, folder: str = FOLDER):
    from fe_modding.formats import lz10, map_file, pak
    from fe_modding.game_profile import files_root_of
    path = files_root_of(ctx.project) / "zmap" / folder / "map.cmp"
    raw = path.read_bytes()
    compressed = raw[:1] == b"\x10"
    packed = lz10.decompress(raw) if compressed else raw
    entries = pak.read_pak_entries(packed)
    files = [(e.name, pak.read_pak_file_content(packed, e)) for e in entries]
    files = [(n, edit(c, map_file.read_map_bytes(c)) if n == "map.bin" else c) for n, c in files]
    out = pak.pack_pak(files, [e.reserved for e in entries])
    ctx.project.write_keeping_original(path, lz10.compress(out) if compressed else out)


def shader_fixture(field: str):
    def fixture(ctx):
        from fe_modding.formats import map_file

        def edit(data, parsed):
            old = parsed.shader.values[field]
            fmt = map_file.RD_SHADER_FIELDS[field][1]
            new = -old if fmt == ">h" else (255 - old)
            if new == old:
                new = (old + 128) % 256
            ctx.facts.update(change=f"mapshader {field} {old} -> {new}")
            return map_file.patch_shader_field(data, parsed.shader, field, new)
        _edit_map_bin(ctx, edit)
    return fixture


def prop_fixture(group: str, bit: int, label: str):
    def fixture(ctx):
        from fe_modding.formats import map_file

        def edit(data, parsed):
            stalls = [o for o in parsed.build_desc if (o.filename or "").startswith(STALLS)]
            if not stalls:
                raise RuntimeError(f"no {STALLS}* objects on {FOLDER}")
            for o in stalls:
                data = map_file.patch_object_field(data, o, group, getattr(o, group) ^ bit)
            ctx.facts.update(change=f"{group} bit {bit:#04x} ({label}) flipped on {len(stalls)} stall descriptor(s)")
            return data
        _edit_map_bin(ctx, edit)
    return fixture


def ceiling_fixture(value: float):
    def fixture(ctx):
        from fe_modding.formats import map_file

        def edit(data, parsed):
            ctx.facts.update(change=f"terrain_height_ceiling {parsed.rd.terrain_height_ceiling} -> {value}")
            return map_file.patch_rd_map_field(data, parsed.rd, "terrain_height_ceiling", value)
        _edit_map_bin(ctx, edit)
    return fixture


def judge_vs_base(mod, retail, facts):
    path = ROOT / "out" / "MAPBASE_mod" / "observations.json"
    if not path.is_file():
        return False, "run MAPBASE first"
    base = json.loads(path.read_text(encoding="utf-8"))
    share = region_diff(base["shot"], mod["shot"], MAP_AREA)
    seen = "differs" if share > 0.01 else "no visible change"
    return True, f"{facts['change']}: {seen} ({share:.1%} of the map against MAPBASE; see shots)"


# -- MP_c_02: stalls told to load a .ga they don't have: the opening event never ends (game behaviour, 2026-11-18).
# The check asserts the hang and that the project check warns about it on the same edit.

def hang_fixture(group: str, bit: int, label: str):
    edit = prop_fixture(group, bit, label)

    def fixture(ctx):
        from fe_modding import validator
        edit(ctx)
        issues: list = []
        validator.check_map_animations(ctx.project, issues)
        ctx.facts.update(warned=[i.message[:90] for i in issues if FOLDER in i.where])
    return fixture


def play_until_hang(minutes: float = 4.0):
    def play(driver, facts):
        try:
            driver.to_player_phase(minutes)
        except Exception as error:  # noqa: BLE001 - the expected outcome
            return {"hung": True, "why": str(error)[:160], "shot": str(driver.snap("hang"))}
        return {"hung": False, "shot": str(driver.snap("map"))}
    return play


def judge_hang_warned(mod, retail, facts):
    warned = facts.get("warned", [])
    return mod["hung"] and bool(warned), (
        f"{facts['change']}: the opening {'never ends' if mod['hung'] else 'ends'} "
        f"({mod.get('why', 'player phase reached')}); the project check "
        f"{'warns: ' + warned[0] if warned else 'says nothing'}")


def judge_base(mod, retail, facts):
    return True, "reference screenshot of the unedited Prologue"


def _checks():
    from fe_modding.formats import map_file
    from fe_modding.map_props import PROP_FLAG_GROUPS, _RD_MAP_ROLE
    out = [Check("MAPBASE", "rd", "Map reference: the Prologue as extracted", ["MAP-01/02/04 reference"],
                 play=map_shot(), judge=judge_base, start=Jump("0101"), retail=False)]
    for field in map_file.RD_SHADER_FIELDS:
        if field not in SKIP_SHADER:
            out.append(Check(f"MS_{field}", "rd", f"mapshader {field} changed", ["MAP-01 mapshader"],
                             play=map_shot(), judge=judge_vs_base, fixture=shader_fixture(field),
                             start=Jump("0101"), retail=False))
    groups = [_RD_MAP_ROLE, *PROP_FLAG_GROUPS[1:]]
    for group, _title, bits in groups:
        for bit, label in bits:
            if group == "flag_bits_c" and bit == 0x02:
                out.append(Check("MP_c_02", "rd", f"prop flag {group} {bit:#04x}: {label} - the opening hangs and "
                                 f"the project check warns", ["MAP-04 prop flags"], play=play_until_hang(),
                                 judge=judge_hang_warned, fixture=hang_fixture(group, bit, label),
                                 start=Jump("0101"), retail=False))
                continue
            out.append(Check(f"MP_{group.removeprefix('flag_bits_')}_{bit:02x}", "rd", f"prop flag {group} {bit:#04x}: "
                             f"{label}", ["MAP-04 prop flags"], play=map_shot(), judge=judge_vs_base,
                             fixture=prop_fixture(group, bit, label), start=Jump("0101"), retail=False))
    out.append(Check("MC", "rd", "terrain-height ceiling 1.0 -> 0.25", ["MAP-02 ceiling"], play=map_shot(),
                     judge=judge_vs_base, fixture=ceiling_fixture(0.25), start=Jump("0101"), retail=False))
    return out


CHECKS = _checks()


# -- RT1r: a moved house keeps its closed terrain (map_file.sync_rd_roof_terrain) ---------------------------------
# Instance 203 (house_day01, 3x2 on 15..17 x 26..27, 民家 only through the roof layer) moves two rows down onto
# 石畳. Both runs move it; only the edited run lets the sync carry its roof records along. Oracle: RFEE01's terrain
# table (map_init_terrain, 0x803ED8A5 + y * 64 + x) at the new tiles against a vanilla house tile, (2, 15).
TERRAIN_TABLE = 0x803ED8A5
HOUSE, HOUSE_TO = 203, (15, 28)
HOUSE_TILES_NEW = [(x, y) for x in range(15, 18) for y in (28, 29)]
HOUSE_TILES_OLD = [(x, y) for x in range(15, 18) for y in (26, 27)]


def house_fixture(sync: bool):
    def edit(data, _parsed):
        from fe_modding import map_props
        files = {"map.bin": data}
        if sync:
            map_props.move_instance(files, HOUSE, *HOUSE_TO)
        else:
            original, map_props.sync_doors = map_props.sync_doors, lambda *args, **kwargs: []
            try:
                map_props.move_instance(files, HOUSE, *HOUSE_TO)
            finally:
                map_props.sync_doors = original
        return files["map.bin"]

    def fixture(ctx):
        _edit_map_bin(ctx, edit)
    return fixture


def play_house_terrain(driver, facts):
    driver.to_player_phase(8)
    ram = driver.ram

    def terrain(tiles):
        return [ram.u8(TERRAIN_TABLE + y * 64 + x) for x, y in tiles]
    return {"house": terrain([(2, 15)])[0], "new": terrain(HOUSE_TILES_NEW), "old": terrain(HOUSE_TILES_OLD),
            "shot": str(driver.snap("map"))}


def judge_house_terrain(mod, retail, facts):
    ok = (set(mod["new"]) == {mod["house"]} and mod["house"] not in retail["new"]
          and mod["house"] not in mod["old"])
    return ok, (f"terrain at the moved house's tiles (vanilla house tile = {mod['house']}): {retail['new']} without "
                f"the sync, {mod['new']} with it; its old tiles {retail['old']} / {mod['old']}")


CHECKS.append(Check("RT1r", "rd", "A moved house keeps its closed terrain (roof layer)",
                    ["RD door/roof terrain sync (map_file.sync_rd_roof_terrain)"],
                    play=play_house_terrain, judge=judge_house_terrain,
                    setup=lambda ctx: house_fixture(ctx.mod)(ctx), start=Jump("0101")))


# -- MS3: every mapshader field reaches the map object in RAM (2026-12-01) --------------------------------------
# The MS_* screenshots can't show most shader fields on 1-1: its water is the river on rows 22-25, beyond the
# camera's reach (InstantFocus stops short of it), and every retail map has the tint pass (byte 8) at 0. What an
# editor must get right is that each field lands where the game's renderer reads it. load_map_shader (0x801369BC)
# copies the record into the map object: bytes 1-4 -> +0x54..+0x57, byte 5 / 100 -> +0x58 (f32), s16 at 6 / 100
# -> +0x5C (f32), bytes 14-17 -> +0x60..+0x63 (version >= 1), bytes 8-13 -> +0x64..+0x69. The edited run gives
# all 17 fields distinctive values and the retail run keeps 1-1's; each run searches MEM1 for its own layout.

SHADER_TEST = dict(value_54=201, value_55=7, water=1, value_57=77, hundredths_58=150, hundredths_5c=-123,
                   tint=0, value_65=9, tint_red=11, tint_green=22, tint_blue=33, tint_alpha=44,
                   value_60=5, value_61=66, value_62=99, value_63=88)


def _shader_layout(v) -> list[tuple[int, bytes]]:
    """(offset from +0x54, bytes) the loader writes for field values ``v``."""
    import struct
    return [(0x00, bytes([v["value_54"], v["value_55"], v["water"], v["value_57"]])),
            (0x04, struct.pack(">f", v["hundredths_58"] / 100.0)),
            (0x08, struct.pack(">f", v["hundredths_5c"] / 100.0)),
            (0x0C, bytes([v["value_60"], v["value_61"], v["value_62"], v["value_63"]])),
            (0x10, bytes([v["tint"], v["value_65"], v["tint_red"], v["tint_green"], v["tint_blue"], v["tint_alpha"]]))]


def shader_ram_fixture(ctx):
    from fe_modding.formats import map_file

    def edit(data, parsed):
        for field, value in SHADER_TEST.items():
            data = map_file.patch_shader_field(data, map_file.read_map_bytes(data).shader, field, value)
        return data
    _edit_map_bin(ctx, edit)


def _retail_shader() -> dict:
    """1-1's mapshader values on the clean US disc."""
    from fe_modding import map_props
    from fe_modding.formats import map_file
    from .core import BASES
    _entries, files = map_props.read_map_container(BASES["RFEE01"] / "files" / "zmap" / FOLDER / "map.cmp")
    return dict(map_file.read_map_bytes(files["map.bin"]).shader.values)


def _find_layout(mem: bytes, values: dict) -> list[str]:
    layout = _shader_layout(values)
    head = layout[0][1] + layout[1][1]
    hits, at = [], mem.find(head)
    while at >= 0 and len(hits) < 8:
        if all(mem[at + off:at + off + len(b)] == b for off, b in layout):
            hits.append(f"{0x80000000 + at - 0x54:08X}")
        at = mem.find(head, at + 1)
    return hits


def play_shader_ram(driver, facts):
    driver.to_player_phase(8)
    mem = driver.ram.read(0x80000000, 0x01800000)
    return {"edited": _find_layout(mem, SHADER_TEST), "retail": _find_layout(mem, _retail_shader()),
            "shot": str(driver.snap("map"))}


def judge_shader_ram(mod, retail, facts):
    ok = bool(mod["edited"]) and not mod["retail"] and bool(retail["retail"]) and not retail["edited"]
    return ok, (f"map object holding the edited layout: {mod['edited'] or 'none'} in the edited run, "
                f"{retail['edited'] or 'none'} in the retail run; 1-1's retail layout: {retail['retail'] or 'none'} in the "
                f"retail run, {mod['retail'] or 'none'} in the edited run. Edited values {SHADER_TEST}")


CHECKS.append(Check("MS3", "rd", "Every mapshader field reaches the map object (+0x54..+0x69) in RAM",
                    ["MAP-01 mapshader (load path)"], play=play_shader_ram, judge=judge_shader_ram,
                    fixture=shader_ram_fixture,
                    start=Jump("0101")))
