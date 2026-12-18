"""Radiant Dawn battle maps for the FE9 PC Port's map randomizer (battle map shuffle, Radiant Dawn Maps).

With Radiant Dawn Maps on, a chapter of the shuffle (:mod:`shuffle`) can fight on a map of Radiant Dawn instead,
when the player has given the port a western Radiant Dawn disc (RFEE01 or RFEP01: their maps are the same). As in
the shuffle, the chapter keeps its story before and after the battle; the battle is fought on the Radiant Dawn map's
terrain with the chapter's own enemies (as many, as strong, its boss and its reinforcements on its own turns), put
where Radiant Dawn puts its enemies. Radiant Dawn's own characters, talks and events cannot come over, and the goal
is to rout the enemy.

What is converted, per map (:func:`convert_map`):

* ``map.bin``: Radiant Dawn keeps the same sections under other names and with wider records
  (``research/rd/MAP_NOTES.md``); :func:`convert_map_bin` writes Path of Radiance's layout from them. Terrain
  names Path of Radiance does not have become the nearest it has (``RD_TERRAIN``). The object flags mean other
  things in the two games: the ground and the water get Path of Radiance's ground and water flags, every other
  object a plain object's, roofs keeping their roof bit. Sub-tile offsets and the X mirror of a placement are
  lost (Path of Radiance has none), and so are Radiant Dawn's four light sets (set 1, the map's models, is
  kept), its map shader and its map wrap. Drifting smoke and sparkle sheets are hidden (:func:`frozen_sheets`).
* the models: ``.g`` skeletons get Path of Radiance's bone numbering, ``.gs`` meshes their Radiant Dawn draw
  modes as Path of Radiance shape flags (as ``effect_port`` does for spells). ``.ga`` animations are left out
  (their footer differs) and the objects that played one stand still.
* the units (``dispos.cmp``): the player's squares (Radiant Dawn's ``mikata``) as ``<map>_mikata_c``, and for each
  chapter of the pool its own enemies (:func:`slot_army`: the groups its battle starts with, and the enemy groups
  its turns bring) on Radiant Dawn's enemy squares, as ``<map>_first_<slot>`` and ``<map>_z<k>_<slot>``
  (:func:`convert_units`). Its boss takes Radiant Dawn's boss's square, and the strongest square to come the
  strongest unit that can stand there; a unit no square fits takes a class of its tier that does (``RD_ROLES``),
  units beyond Radiant Dawn's squares the free squares nearest them, and its waves walk in where Radiant Dawn's do.
  Every unit is the chapter's own record: class, level, items, AI.
* the battle: a script in the shape of a Path of Radiance map chapter (``battle_source``) that the shuffle's
  splice (:func:`shuffle.splice`) puts behind each chapter of the pool, keeping the chapter's own talks, battle
  quotes and death scenes (``SLOT_TRIGGERS``: its enemies are its own).

    python -m fe_modding.map_randomizer.rd_maps POR_FILES RD_FILES OUT

writes ``OUT/zmap/rnd/<rd map>/map.cmp`` (for the port's ``rd-maps.fe9patch``, made from the Radiant Dawn disc),
``dispos.cmp`` beside it and ``OUT/Scripts/rnd/<slot>_on_<rd map>.cmb`` (both made from the Path of Radiance disc,
in the goal variants' ``map-goals`` patch), and prints the port's ``kRdPool`` rows.
"""
from __future__ import annotations

import math
import re
import struct
import sys
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Optional

from fe_modding.formats import dispo, fe8data, gs_file, lz10, map_file, pak, skeleton
from fe_modding.formats.cmb import compile_source, decompile, read_cmb, write_cmb
from fe_modding.formats.common import HEADER_SIZE
from fe_modding.map_randomizer import shuffle
from fe_modding.map_randomizer.goals import COMPLETE

# ---------------------------------------------------------------------------------------------------- terrain

#: Radiant Dawn terrain names Path of Radiance does not have, as the Path of Radiance terrain of the same use.
RD_TERRAIN = {
    "たいまつ": "移動不可", "テント": "建物", "ロバ": "移動不可", "低い崖": "崖", "倒木": "茂み",
    "光の茂み２": "光の茂み", "厩": "建物", "収容所": "建物", "古井戸": "移動不可", "回復壷": "移動不可",
    "回復床": "砦", "回復床２": "砦", "塔": "砦", "壊れる土嚢": "土嚢", "外壁": "壁", "外射壁": "壁", "外柱": "柱",
    "奈落": "穴", "室内壁": "壁", "室内射壁": "壁", "射柵": "柵", "市場": "建物", "床４": "床", "枯れ木": "木",
    "樽": "小物", "段差": "階段", "民家": "建物", "洞窟１": "平地", "洞窟２": "平地", "湿地１": "沼", "溶岩": "移動不可",
    "牛": "移動不可", "監視塔": "砦", "石畳": "平地", "石畳２": "平地２", "砂地１": "砂漠", "砂漠１": "砂漠",
    "空": "移動不可", "荷物": "小物", "葦": "茂み", "財宝": "平地", "進入禁止": "移動不可", "防御床": "床",
    "防御床２": "床", "防御床２倍": "床", "防御床３": "床", "階段２": "階段", "階段３": "階段", "雲": "移動不可",
    "馬": "移動不可", "馬車": "移動不可", "魔防床": "床", "魔防床２": "床",
    # the roof layer's closed terrain (map_file.RD_CLOSED_TERRAIN)
    "焚き火": "移動不可", "壊れる射壁": "扉", "壊れる外射壁": "扉", "外扉": "扉", "教会": "建物", "橋蓋": "橋", "落石": "岩",
}
#: Path of Radiance's terrain names (every one its maps use).
POR_TERRAIN = frozenset((
    "アーチ", "光の茂み", "到達", "制圧", "台座", "噴水", "土嚢", "城", "城門", "壁", "宝箱", "小物", "屋根", "山道",
    "岩", "岩２", "崖", "崖２", "崖３", "崖４", "川", "平地", "平地２", "平地３", "平地４", "床", "床２", "床３", "廃墟",
    "建物", "扉", "投石器", "木", "未設定", "柱", "柵", "橋", "水路", "池", "沼", "海", "海岸", "海岸２", "玉座", "砂漠",
    "砂漠２", "砂漠３", "砂漠４", "砦", "移動不可", "穴", "船", "船２", "船３", "花壇", "茂み", "茂み２", "茂み３",
    "茂み４", "遺跡", "防衛", "階段", "雪原", "雪原２", "雪原３", "雪原４", "雪原５"))


class RdMapError(Exception):
    pass


#: Radiant Dawn's doors, breakable walls and sandbags (on the roof layer, over the open square they close, or on the
#: ground layer): each becomes a Path of Radiance door (:func:`rd_doors`) a unit can break (the Break command); a
#: door also opens with a key or a thief.
DOOR_TERRAIN = {"外扉": "door", "壊れる射壁": "wall", "壊れる外射壁": "wall", "壊れる土嚢": "wall"}
#: The hit points a converted door and wall get (Path of Radiance's doors have 20 to 80).
DOOR_HP = {"door": 40, "wall": 30}
DOOR_C = 0x10  # mapbuilddesc C bit of a door (both games): DoorOpen looks for it


def rd_doors(rd: bytes) -> list[tuple[int, int, str, bool]]:
    """A Radiant Dawn ``map.bin``'s doors and breakable walls: ``(x, y, kind, has its own object)`` for each square
    the roof layer closes with one (a two-square gate's model stands on one of them)."""
    m = map_file.read_map_bytes(rd)
    own = {(b.x, b.y) for b in m.build_inst
           if 0 <= b.desc_index < len(m.build_desc) and m.build_desc[b.desc_index].flag_bits_c & DOOR_C}
    out = []
    for index, panels in ((m.panel_index_roof, m.unique_panel_roof), (m.panel_index, m.unique_panel)):
        for x, column in enumerate(index or ()):
            for y, v in enumerate(column):
                if 0 <= v < len(panels) and all((x, y) != (a, b) for a, b, _k, _o in out):
                    kind = DOOR_TERRAIN.get(map_file.pointer_string(rd, panels[v].terrain_type_ptr))
                    if kind is not None:
                        out.append((x, y, kind, (x, y) in own))
    return out


def door_script(rd: bytes) -> tuple[list[str], str]:
    """The battle script's part for a Radiant Dawn map's doors and walls (:func:`rd_doors`): ``(flags to register,
    the text)``: their hit points (RegistLocationTT, which the engine calls as the map is set up, a resumed battle's
    too) and a door event per door (a wall is only broken). A door opens at once (InstantDoorOpen: the converted map has no opening
    animation), and the port gives its square door terrain until it is open (port_map_rnd_terrain)."""
    doors = [d for d in rd_doors(rd) if d[3]]
    if not doors:
        return [], ""
    flags = [f"rnd_dr_{x}_{y}" for x, y, kind, _own in doors if kind == "door"]
    lines = ["@export", "def RegistLocationTT():"] + [f"    SetFragile({x}, {y}, {DOOR_HP[kind]})" for x, y, kind, _o in doors]
    if flags:
        lines += ["", "@export", "def RegistLocationFlags():"] + [f'    regist("{f}")' for f in flags]
    for x, y, kind, _own in doors:
        if kind == "door":
            lines += ["", f'@on_location(x={x}, y={y}, action="door", name="rnd_dr_{x}_{y}")', f"def rnd_door_{x}_{y}():",
                      "    InstantDoorOpen(EventGetX(), EventGetY())", f'    set("rnd_dr_{x}_{y}")']
    return flags, "\n".join(lines)


#: Radiant Dawn terrains that Path of Radiance has under the same name but with other move costs: Radiant Dawn's
#: river is waded (its 3-7, 3-8 and 4-1 stand foot soldiers in it), Path of Radiance's only flown or sailed over.
RD_SAME_NAME = {"川": "沼"}


def por_terrain(name: str) -> str:
    if name in RD_SAME_NAME:
        return RD_SAME_NAME[name]
    if name in POR_TERRAIN:
        return name
    if name in RD_TERRAIN:
        return RD_TERRAIN[name]
    raise RdMapError(f"no Path of Radiance terrain for {name!r}")


# ---------------------------------------------------------------------------------------------------- map.bin

# Path of Radiance's object flags (mapbuilddesc bytes A, B, C, effect) for the ground and the water, as its maps
# have them, and a plain object's C byte. Radiant Dawn's C bit 0x08 (a roof or building footprint) is kept.
POR_GROUND_FLAGS = (192, 0, 1, 26)
POR_WATER_FLAGS = (192, 0, 0, 154)  # PoR's water has C 2 with its .ga; the animation is left out here
PLAIN_C, ROOF_C = 0x01, 0x08
#: Path of Radiance's light angles (bmap10's; Radiant Dawn's light is a vector).
POR_LIGHT_ANGLES = (-50, -25)


class _Pool:
    """map.bin's string pool: each string once."""

    def __init__(self, encoding: str):
        self.encoding = encoding
        self.strings: dict[str, int] = {}
        self.blob = bytearray()

    def offset(self, text: str) -> int:
        if text not in self.strings:
            self.strings[text] = len(self.blob)
            self.blob += text.encode(self.encoding) + b"\x00"
        return self.strings[text]


def _pad4(b: bytes) -> bytes:
    return b + b"\x00" * (-len(b) % 4)


def _grid_bytes(grid, x_size: int, y_size: int) -> bytes:
    return _pad4(b"".join(struct.pack(">H", grid[x][y]) for y in range(y_size) for x in range(x_size)))


def _link_bytes(grid, x_size: int, y_size: int) -> bytes:
    recs = [(x, y, grid[x][y]) for y in range(y_size) for x in range(x_size) if grid[x][y] != -1]
    return _pad4(struct.pack(">H", len(recs)) + b"".join(struct.pack(">BBB", *r) for r in recs))


def _rd_object_flags(obj: map_file.MapObject, files: dict) -> tuple[int, int, int, int]:
    if map_file.is_base_terrain_object(obj, files):
        return POR_GROUND_FLAGS
    if obj.effect_type == 146 or "map_water" in _materials(files, obj.filename):
        return POR_WATER_FLAGS
    return (0, 0, PLAIN_C | (obj.flag_bits_c & ROOF_C), 0)


def _materials(files: dict, name: str) -> frozenset:
    gs = files.get(name + ".gs")
    if gs is None:
        return frozenset()
    try:
        return frozenset(m.name for m in gs_file.read_gs(gs).materials)
    except Exception:
        return frozenset()


def convert_map_bin(rd: bytes, files: dict, old: str, new: str) -> bytes:
    """A Radiant Dawn ``map.bin`` (of map folder ``old``) in Path of Radiance's layout, its model names
    ``old`` -> ``new``."""
    m = map_file.read_map_bytes(rd)
    if m.layout.game != "fe10":
        raise RdMapError("not a Radiant Dawn map.bin")
    cap = m.capacity
    xs, ys = cap.x_size, cap.y_size
    if len(m.build_desc) > 127:
        raise RdMapError(f"{len(m.build_desc)} objects: Path of Radiance's placements index at most 127")
    pool = _Pool(map_file.TERRAIN_ENCODING)
    rd_pointers = {HEADER_SIZE + p for p in map_file._pointer_offsets(rd)}
    sections: list[tuple[str, bytes, list[tuple[int, int]]]] = []  # name, payload, (field, pool offset)

    sections.append(("mapcapacity", struct.pack(">HHHHf", xs, ys, len(m.build_desc), len(m.build_inst),
                                                cap.scale_unit), []))
    desc, ptrs = bytearray(), []
    door_squares = {(x, y) for x, y, _k, own in rd_doors(rd) if own}
    door_descs = {b.desc_index for b in m.build_inst if (b.x, b.y) in door_squares}
    for i, obj in enumerate(m.build_desc):
        fa, fb, fc, effect = _rd_object_flags(obj, files)
        if i in door_descs:
            fc |= DOOR_C
        desc += struct.pack(">ffffffBBBB", obj.offset_x, obj.offset_y, obj.offset_z, obj.size_x, obj.size_y,
                            obj.size_z, fa, fb, fc, effect)
        ptrs.append((32 * i + 28, pool.offset(obj.filename.replace(old, new))))
        desc += b"\x00\x00\x00\x00"
    sections.append(("mapbuilddesc", bytes(desc), ptrs))
    inst = bytearray()
    for b in m.build_inst:
        inst += struct.pack(">bbBbbbbb", b.x, b.y, b.angle % 256, b.desc_index, b.x2, b.y2, b.end_x2, b.end_y2)
        inst += bytes(v % 256 for v in b.unused)
    sections.append(("mapbuildinst", bytes(inst), []))

    def panels(index_name, panel_name, index, uniq, terrain):
        if index is None:
            return
        sections.append((index_name, _grid_bytes(index, xs, ys), []))
        body, p = bytearray(), []
        for k, u in enumerate(uniq):
            body += struct.pack(">hhhh", u.top_left_elevation, u.top_right_elevation, u.bottom_left_elevation,
                                u.bottom_right_elevation)
            word = u.terrain_type_ptr
            if u.address + 8 in rd_pointers:
                name = map_file.pointer_string(rd, word)
                p.append((12 * k + 8, pool.offset(terrain(name))))
                word = 0
            body += struct.pack(">I", word)
        sections.append((panel_name, bytes(body), p))

    # (a door's square is open ground under it: the roof layer, or the port while it is shut, closes it)
    def ground(name):
        return "床" if name in DOOR_TERRAIN else por_terrain(name)
    panels("panelindex", "uniquepanel", m.panel_index, m.unique_panel, ground)
    panels("panelindexRoof", "uniquepanelRoof", m.panel_index_roof, m.unique_panel_roof, por_terrain)
    panels("panelindexBase", "uniquepanelBase", m.panel_index_base, m.unique_panel_base, ground)

    light = m.light
    sections.append(("maplight", struct.pack(">BbbBBBBBBBBB", 1, *POR_LIGHT_ANGLES, light.set1_model_red,
                                             light.set1_model_green, light.set1_model_blue, light.set1_light_red,
                                             light.set1_light_green, light.set1_light_blue, 0, 0, 0), []))
    fog = m.fog
    sections.append(("mapfog", struct.pack(">BBbbBBBB", fog.enabled, fog.mode_code,
                                           min(fog.start_distance, 127), min(fog.end_distance, 127), fog.red, fog.green, fog.blue, 0), []))
    g = m.grid
    sections.append(("mapgrid", struct.pack(">BBBB", g.unknown, g.red, g.green, g.blue), []))
    e = m.extra
    sections.append(("mapextra", struct.pack(">BBBBBBBBI", e.panel_offset_x, e.panel_offset_y, -(-xs // 2),
                                             -(-ys // 2), e.texture_projection_extent_x2, e.grid_buffer,
                                             *e.unused, por_map_flags(e.unknown_tail)), []))
    if m.link is not None:
        sections.append(("maplink", _link_bytes(m.link, xs, ys), []))
    if m.link_at is not None:
        sections.append(("maplinkAt", _link_bytes(m.link_at, xs, ys), []))
    return build_map_container(sections, bytes(pool.blob))


def build_map_container(sections, pool: bytes) -> bytes:
    """A Path of Radiance ``map.bin``: the sections in order, the string pool, the pointer list, the section
    table in name order. ``sections`` are ``(name, payload, [(field offset, pool offset)])``."""
    body, addresses, pointers = bytearray(), {}, []
    for name, payload, _ in sections:
        addresses[name] = len(body)
        body += _pad4(payload)
    pool_at = len(body)
    for name, payload, fields in sections:
        for at, off in fields:
            struct.pack_into(">I", body, addresses[name] + at, pool_at + off)
            pointers.append(addresses[name] + at)
    body += _pad4(pool)
    names = sorted(addresses)
    blob, name_at = bytearray(), {}
    for n in names:
        name_at[n] = len(blob)
        blob += n.encode("ascii") + b"\x00"
    tail = struct.pack(f">{len(pointers)}I", *sorted(pointers))
    tail += b"".join(struct.pack(">II", addresses[n], name_at[n]) for n in names) + bytes(blob)
    head = struct.pack(">IIII", HEADER_SIZE + len(body) + len(tail), len(body), len(pointers), len(names))
    return head + b"\x00" * 16 + bytes(body) + tail


# ---------------------------------------------------------------------------------------------------- models

RD_BLEND_MASK, RD_BLEND_ADD, RD_BLEND_SUBTRACT = 0xE000, 0x2000, 0x4000
RD_DEPTH_MASK, RD_DEPTH_OFF = 0x30, 0x20
SHAPE_ADDITIVE, SHAPE_SUBTRACTIVE, SHAPE_NO_DEPTH = 0x40, 0x80, 0x100


def port_gs(data: bytes) -> bytes:
    """A Radiant Dawn ``.gs`` with its materials' draw modes as Path of Radiance shape flags (the material word
    means other things to Path of Radiance: 0x4000 there draws untextured)."""
    gs = gs_file.read_gs(data)
    bits = []
    for m in gs.materials:
        word = (m.unk0[0] << 8) | m.unk0[1]
        blend = word & RD_BLEND_MASK
        b = SHAPE_ADDITIVE if blend == RD_BLEND_ADD else SHAPE_SUBTRACTIVE if blend == RD_BLEND_SUBTRACT else 0
        bits.append(b | (SHAPE_NO_DEPTH if word & RD_DEPTH_MASK == RD_DEPTH_OFF else 0))
    if not any(bits) and all(m.unk0 == (0, 0) for m in gs.materials):
        return data
    gs.materials = [replace(m, unk0=(0, 0)) for m in gs.materials]
    gs.chunk_lists = tuple([replace(c, flags=c.flags | bits[c.material_index]) for c in chunks]
                           for chunks in gs.chunk_lists)
    return gs_file.write_gs(gs)


RD_INDEX_STEP = 16


def port_g(data: bytes) -> bytes:
    """A Radiant Dawn ``.g`` with Path of Radiance's bone numbering at ``+0xEC`` (Radiant Dawn: index x 16)."""
    skel = skeleton.read_skeleton_file(data)
    if len(skel.bones) < 2 or skel.bones[1].unknown_shorts[0] != RD_INDEX_STEP:
        return data
    bones = [replace(b, unknown_shorts=(i, b.unknown_shorts[1])) for i, b in enumerate(skel.bones)]
    return skeleton.write_skeleton_file(replace(skel, bones=bones))


#: The map flags' fog bits (``sceneryPickFogAndWeather``): 0x80000 and 0xc0000 are Path of Radiance's fog of war
#: (on Hard), 0x40000 Radiant Dawn's own, which Path of Radiance never uses (its mode 3 hides nothing and keeps the
#: Fog and Weather switch from rolling fog).
_RD_ONLY_FOG = 0x40000


_WEATHER = 0x1f << 20
_NO_SKY_WEATHER = 14  # Path of Radiance's indoor weather: BattleSkyData has no sky for it


def por_map_flags(flags: int) -> int:
    """A Radiant Dawn map's flags (``mapextra`` +8) for Path of Radiance: Radiant Dawn's own fog value cleared,
    and its weather 14 made clear (0). Path of Radiance gives weather 14 to its indoor maps only, with no battle
    sky, and a borrowed map's battles use the default outdoor scenes, which need one (a null sky name crashes
    the battle). Weather kinds past Path of Radiance's 0x11 the game already reads as clear."""
    if flags & 0xc0000 == _RD_ONLY_FOG:
        flags &= ~0xc0000
    if (flags & _WEATHER) >> 20 == _NO_SKY_WEATHER:
        flags &= ~_WEATHER
    return flags


#: A model's shape flag the engine never draws (``model.SHAPE_FLAG_HIDDEN``).
SHAPE_HIDDEN = 0x400
#: The placement effect of Radiant Dawn's drifting sheets (sandstorm and smoke ``smok0x``, sparkles
#: ``kirakira01``): their look is their ``.ga`` animation, which is left out, and still they are solid sheets
#: of colour over the ground.
RD_SHEET_EFFECT = 37


def frozen_sheets(files: dict) -> set[str]:
    """The models of a Radiant Dawn map that are hidden once converted (:data:`RD_SHEET_EFFECT`; smoke)."""
    m = map_file.read_map_bytes(files["map.bin"])
    animated = {n[:-3] for n in files if n.endswith(".ga")}
    return {o.filename for o in m.build_desc
            if o.filename in animated and (o.effect_type == RD_SHEET_EFFECT or o.filename.startswith("smok"))}


def hide_model(data: bytes) -> bytes:
    """A ``.gs`` none of whose shapes is drawn."""
    gs = gs_file.read_gs(data)
    gs.chunk_lists = tuple([replace(c, flags=c.flags | SHAPE_HIDDEN) for c in chunks] for chunks in gs.chunk_lists)
    return gs_file.write_gs(gs)


def convert_map(map_cmp: bytes, old: str, new: str) -> bytes:
    """A Radiant Dawn ``map.cmp`` as a Path of Radiance one (LZ10 around the pack)."""
    raw = lz10.decompress(map_cmp)
    entries = pak.read_pak_entries(raw)
    files = {e.name: pak.read_pak_file_content(raw, e) for e in entries}
    hidden = frozen_sheets(files)
    out = []
    for e in entries:
        name, data = e.name, files[e.name]
        if name.endswith(".ga"):
            continue
        if name == "map.bin":
            data = convert_map_bin(data, files, old, new)
        elif name.endswith(".gs"):
            data = hide_model(port_gs(data)) if name[:-3] in hidden else port_gs(data)
        elif name.endswith(".g"):
            data = port_g(data)
        out.append((name.replace(old, new), data))
    return lz10.compress(pak.pack_pak(out))


# ---------------------------------------------------------------------------------------------------- units

# Radiant Dawn classes as (Path of Radiance unpromoted, promoted) of the same kind: a Radiant Dawn enemy of a class
# here marks a square for the slot's enemies (the others are left out), and a slot's unit that cannot stand on its
# square may take one of these classes of its tier (_reclass).
_SW, _LA, _AX, _BO = ("JID_SWORDER", "JID_SWORDMASTER"), ("JID_SOLDIER", "JID_HALBERDIER"), \
    ("JID_FIGHTER", "JID_WARRIOR"), ("JID_ARCHER", "JID_SNIPER")
_AR, _MG, _PR, _TH = ("JID_ARMOR", "JID_GENERAL"), ("JID_MAGE", "JID_SAGE"), ("JID_PRIEST", "JID_BISHOP"), \
    ("JID_THIEF", "JID_THIEF")
_KS, _KL, _KA, _KB = ("JID_SOCIALKNIGHT_S", "JID_PALADIN_S"), ("JID_SOCIALKNIGHT_L", "JID_PALADIN_L"), \
    ("JID_SOCIALKNIGHT_A", "JID_PALADIN_A"), ("JID_SOCIALKNIGHT_B", "JID_PALADIN_B")
_PG, _DK = ("JID_PEGASUSKNIGHT/F", "JID_PEGASUSKNIGHT/F"), ("JID_DRAGONKNIGHT", "JID_DRAGONMASTER")
_CAT, _TIG, _HAW, _CRO, _DRA = (("JID_CAT", "JID_CAT"), ("JID_TIGER", "JID_TIGER"), ("JID_HAWK", "JID_HAWK"),
                                ("JID_CROW", "JID_CROW"), ("JID_REDDRAGON", "JID_REDDRAGON"))
RD_ROLES: dict[str, Optional[tuple[str, str]]] = {
    **{j: _SW for j in ("JID_MYRMIDON", "JID_SWORDMASTER", "JID_SWORDMASTER_SP", "JID_SWORDMASTER_F", "JID_BLADE",
                        "JID_TRUEBLADE", "JID_SWORDER", "JID_BRAVE")},
    **{j: _LA for j in ("JID_SOLDIER", "JID_HALBERDIER", "JID_HALBERDIER_SP", "JID_SENTINEL")},
    **{j: _AX for j in ("JID_FIGHTER", "JID_WARRIOR", "JID_WARRIOR_SP", "JID_REAVER")},
    **{j: _BO for j in ("JID_ARCHER", "JID_SNIPER", "JID_SNIPER_SP", "JID_MARKSMAN")},
    **{j: _AR for j in ("JID_LANCEARMOR", "JID_AXARMOR", "JID_SWORDARMOR", "JID_SWORDARMOR_F", "JID_GREATDUX",
                        "JID_GREATDUX_SP", "JID_GLORYDUX", "JID_GLORYDUX_SP", "JID_BLADEDUX", "JID_BLADEDUX_SP",
                        "JID_BLADEDUX_F", "JID_MARSHAL_Z")},
    **{j: _MG for j in ("JID_FIREMAGE", "JID_THUNDERMAGE", "JID_WINDMAGE", "JID_FIRESAGE", "JID_THUNDERSAGE",
                        "JID_WINDSAGE", "JID_FIRESAGE_SP", "JID_THUNDERSAGE_SP", "JID_WINDSAGE_SP", "JID_LIGHTMAGE",
                        "JID_LIGHTSAGE", "JID_DARKMAGE", "JID_DARKSAGE", "JID_DRUID", "JID_DRUID_SP",
                        "JID_SUMMONER", "JID_CHANCELLOR")},
    **{j: _PR for j in ("JID_PRIEST", "JID_PRIEST_F", "JID_CLERIC", "JID_BISHOP", "JID_BISHOP_SP", "JID_SAINT",
                        "JID_SAINT_SP")},
    **{j: _TH for j in ("JID_THIEF", "JID_ROGUE", "JID_WHISPER")},
    **{j: _KS for j in ("JID_SWORDKNIGHT", "JID_BLADEKNIGHT", "JID_BLADEKNIGHT_SP", "JID_SILVERKNIGHT",
                        "JID_DARKKNIGHT")},
    **{j: _KL for j in ("JID_LANCEKNIGHT", "JID_LANCEKNIGHT_F", "JID_GREATKNIGHT", "JID_GREATKNIGHT_SP",
                        "JID_GREATKNIGHT_F", "JID_GOLDKNIGHT", "JID_HOLYLANCER")},
    **{j: _KA for j in ("JID_AXEKNIGHT", "JID_GLORYKNIGHT", "JID_GLORYKNIGHT_SP", "JID_GLORYKNIGHT_F")},
    **{j: _KB for j in ("JID_BOWKNIGHT", "JID_ARROWKNIGHT", "JID_ARROWKNIGHT_SP")},
    **{j: _PG for j in ("JID_PEGASUSKNIGHT", "JID_FALCONKNIGHT", "JID_FALCONKNIGHT_SP", "JID_SERAPHKNIGHT")},
    **{j: _DK for j in ("JID_DRAGONKNIGHT", "JID_DRAGONKNIGHT_F", "JID_DRAGONMASTER", "JID_DRAGONMASTER_SP",
                        "JID_DRAGONMASTER_F", "JID_DRAGONLORD")},
    **{j: _CAT for j in ("JID_CAT", "JID_BEASTTRIBE_C", "JID_BEASTTRIBE_C/F")},
    **{j: _TIG for j in ("JID_TIGER", "JID_BEASTTRIBE_T", "JID_LION_CA", "JID_KINGLION", "JID_WOLF",
                         "JID_BEASTTRIBE_W", "JID_QUEENWOLF")},
    **{j: _HAW for j in ("JID_HAWK", "JID_BIRDTRIBE_H")},
    **{j: _CRO for j in ("JID_CROW", "JID_BIRDTRIBE_C")},
    **{j: _DRA for j in ("JID_REDDRAGON", "JID_DRAGONTRIBE_R", "JID_WHITEDRAGON", "JID_DRAGONTRIBE_W")},
}
#: Radiant Dawn's third tier (``_SP`` and the like): the unit counts as one tier above a second-tier one.
_THIRD = re.compile(r"_SP$|GLORY|GREATDUX|BLADEDUX|ARROWKNIGHT|BLADEKNIGHT|FALCON|DRAGONMASTER|SAINT|"
                    r"TRUEBLADE|MARKSMAN|SILVERKNIGHT|GOLDKNIGHT|SERAPH|DRAGONLORD|CHANCELLOR")
_SECOND = re.compile(r"SWORDMASTER|HALBERDIER|WARRIOR|SNIPER|SAGE|BISHOP|ROGUE|GREATKNIGHT|HOLYLANCER|"
                     r"DARKKNIGHT|BLADE$|SUMMONER")
COMMANDER = 0x04  # a unit's flags: the boss
ENEMY_ARMY, PLAYER_ARMY = 0x11, 0x0A  # GroupData: the header byte PoR's enemy and player sections carry
MIN_ENEMIES, MIN_SQUARES = 6, 6  # a map with fewer (an escape, a duel) is no battle for a chapter
#: A player square's record. The game puts a record's own unit there only when it is Ike; every other player record
#: takes the next reserve unit that is not Ike (formationRecordSpawn), so the first square names Ike, as every Path of
#: Radiance map does, and the rest name nobody.
NO_UNIT_PID = "PID_RND_NOBODY"


def rd_tier(jid: str) -> int:
    return 3 if _THIRD.search(jid) else 2 if _SECOND.search(jid) else 1


@dataclass
class _Rd:
    group: str  # the PoR section name without the rank letter
    rank: str  # c, n, h
    values: list
    role: tuple
    strength: int  # rd tier * 20 + level, to order units


def _half(rd_dir: Path, old: str) -> Optional[str]:
    """A map two battles share (bmap0107: chapter 1-6's two halves, groups ``a_teki``, ``b_mikata``...): the letter
    of the half with the most starting enemies, which is the one brought over; None for a map of one battle."""
    path = rd_dir / "dispos_n.bin"
    if not path.exists():
        return None
    counts: dict[str, int] = {}
    plain = False
    for s in dispo.parse_dispo(path.read_bytes()).sections:
        if s.is_link:
            continue
        m = re.fullmatch(rf"{old}_(?:([a-z])_)?teki_n", s.name)
        if m and m.group(1):
            counts[m.group(1)] = counts.get(m.group(1), 0) + len(s.units)
        elif m:
            plain = True
    return None if plain or not counts else max(sorted(counts), key=lambda h: counts[h])


def _rd_units(rd_dir: Path, old: str, half: Optional[str] = None):
    """The Radiant Dawn map's units by kind: (enemies [_Rd], player squares [(x, y)]). On a map two battles share,
    one half's: ``half``'s, else the one with the most enemies (:func:`_half`)."""
    enemies, squares = [], []
    F = dispo.FIELD
    half = half or _half(rd_dir, old)
    for rank in ("c", "n", "h"):
        path = rd_dir / f"dispos_{rank}.bin"
        if not path.exists():
            continue
        doc = dispo.parse_dispo(path.read_bytes())
        for s in doc.sections:
            if s.is_link:
                continue
            m = re.fullmatch(rf"{old}_(.+)_{rank}", s.name)
            if not m:
                continue
            kind = m.group(1)
            if half is not None:
                other = re.match(r"([a-z])_(teki|mikata)", kind)
                if other and other.group(1) != half:
                    continue
                if other:
                    kind = kind[2:]
            if kind.startswith("mikata"):
                # (where they end up: Radiant Dawn walks some in from past the map's edge)
                if rank in ("c", "n"):
                    squares += [(u[F["pos2_x"]], u[F["pos2_y"]]) for u in s.units]
                continue
            if shuffle._EVENT_GROUP.search(kind) or kind.endswith("ev") or not re.match(r"(teki|z\d)", kind):
                continue
            group = "first" if kind.startswith("teki") else kind
            for u in s.units:
                if u[F["faction"]] != 1:
                    continue
                jid = u[F["jid"]] if isinstance(u[F["jid"]], str) else ""
                role = RD_ROLES.get(jid)
                if role is None:
                    continue
                enemies.append(_Rd(group, rank, list(u), role, rd_tier(jid) * 20 + int(u[F["level"]])))
    seen, unique = set(), []
    for sq in squares:
        if sq not in seen:
            seen.add(sq)
            unique.append(sq)
    return enemies, unique


#: The Radiant Dawn units a difficulty's squares come from (Radiant Dawn has no Maniac placements: Hard's).
RD_SOURCES = {"n": ("c", "n"), "h": ("c", "h"), "m": ("c", "h")}
RANKS = ("n", "h", "m")
#: The slot's battle triggers that stay in a Radiant Dawn battle: its own enemies' talks, battle quotes, deaths.
SLOT_TRIGGERS = frozenset({"on_talk", "on_battle", "on_death"})
#: How far (squares) from the army's start an added enemy square must be, tried in turn.
_KEEP_AWAY = (6, 3, 0)
_COLUMNS = {"sword": "Sword", "knife": "Sword", "lance": "Lance", "axe": "Axe", "bow": "Bow", "flame": "Fire",
            "thunder": "Thunder", "wind": "Wind", "rod": "Staff"}


@dataclass(frozen=True)
class _Site:
    """A Radiant Dawn enemy's squares: where it starts and where it goes."""
    x: int
    y: int
    x2: int
    y2: int
    strength: int = 0
    boss: bool = False


def _site(e: _Rd) -> _Site:
    F = dispo.FIELD
    v = e.values
    return _Site(v[F["pos_x"]], v[F["pos_y"]], v[F["pos2_x"]], v[F["pos2_y"]], e.strength,
                 bool(v[F["flags"]] & COMMANDER))


class PorData:
    """What placing Path of Radiance units needs from its data: classes, items and the terrains' move costs."""

    def __init__(self, por_files: Path):
        raw = (por_files / "FE8Data.bin").read_bytes()
        try:
            data = fe8data.read_fe8data(raw)
        except Exception:  # noqa: BLE001 - the compressed form
            raw = lz10.decompress(raw)
            data = fe8data.read_fe8data(raw)
        self.classes = {c.jid: c for c in data.classes if c.jid}
        self.items = {i.iid: i for i in data.items if i.iid}
        self.terrain = {}
        for t in fe8data.read_terrain_types(raw):
            self.terrain.setdefault(t.name, t)
        self.tiers = {j: fe8data.class_tier(c, data.classes) for j, c in self.classes.items()}

    def tier(self, jid) -> int:
        return self.tiers.get(jid, 1) if isinstance(jid, str) else 1

    def can_wield(self, jid: str, iid) -> bool:
        """Whether class ``jid`` may use item ``iid`` (anything that is not a weapon or staff: yes)."""
        item = self.items.get(iid) if isinstance(iid, str) else None
        column = _COLUMNS.get(item.weapon_type or "") if item is not None else None
        if column is None:
            return True
        ranks = self.classes[jid].weapon_ranks or ""
        k = fe8data.WEAPON_TYPE_NAMES.index(column)
        return k < len(ranks) and ranks[k] != "-"


class Ground:
    """The converted map's squares: which a class can stand on."""

    def __init__(self, map_bin: bytes, data: PorData):
        self.grid = map_file.terrain_grid(map_bin)
        parsed = map_file.read_map_bytes(map_bin)
        cap, extra = parsed.capacity, parsed.extra
        self.w, self.h = cap.x_size, cap.y_size
        b = extra.grid_buffer if extra is not None and 0 < extra.grid_buffer * 2 < min(self.w, self.h) else 0
        self.box = (b, self.w - b, b, self.h - b)
        self.data = data
        #: While enemies are placed: the ground the army walks to (:func:`army_ground`); an enemy that cannot fly
        #: then goes only where it stands on or beside it
        self.reach: Optional[set] = None

    def inside(self, x: int, y: int) -> bool:
        x0, x1, y0, y1 = self.box
        return x0 <= x < x1 and y0 <= y < y1

    def stands(self, jid, x: int, y: int) -> bool:
        return self.inside(x, y) and self.walks(jid, x, y)

    def walks(self, jid, x: int, y: int) -> bool:
        """Whether a unit of class ``jid`` can be on a square of the map, past its grid or not (where the story
        walks people)."""
        if not (0 <= x < self.w and 0 <= y < self.h):
            return False
        cls = self.data.classes.get(jid) if isinstance(jid, str) else None
        t = self.data.terrain.get(self.grid[x][y])
        if cls is None or t is None or not t.move_costs or cls.movement_type >= len(t.move_costs):
            return t is not None
        return t.move_costs[cls.movement_type] != 255

    def fits(self, jid, site: _Site) -> bool:
        """A unit of class ``jid`` can stand where the site starts and where it goes (a start past the map's
        edge, where a unit walks in from, is the goal's), and while enemies are placed, the army can get to it."""
        start = (site.x, site.y) if self.inside(site.x, site.y) else (site.x2, site.y2)
        return self.stands(jid, *start) and self.stands(jid, site.x2, site.y2) and self.joins(jid, site.x2, site.y2)

    def flies(self, jid) -> bool:
        cls = self.data.classes.get(jid) if isinstance(jid, str) else None
        return cls is not None and cls.movement_type == FLIER_MOVE_TYPE

    def joins(self, jid, x: int, y: int) -> bool:
        """While enemies are placed: a unit of class ``jid`` on the square can meet the army (it flies, or the square
        is on the army's ground or beside it)."""
        if self.reach is None or self.flies(jid):
            return True
        return any(q in self.reach for q in ((x, y), (x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)))


@dataclass
class SlotAlly:
    """A group of the chapter's own allies that joins its battle: characters who come to the army (Titania on
    Chapter 2's third turn), or green units to recruit (Mist and Rolf, placed by Chapter 9's scene after the
    preparations). ``when``: ``"prep"`` for the scene's, else the decorator line of the trigger that brings them,
    whose body (``body``) is carried over to the borrowed map (:func:`ally_trigger`)."""
    group: str
    header: int
    units: list
    when: str
    body: list = field(default_factory=list)


@dataclass
class SlotArmy:
    """A chapter's own enemies, by difficulty: those its battle starts with, and its reinforcement waves
    ``(turn, phase, {rank: units})`` on its own turns; and its allies who join the battle (:class:`SlotAlly`)."""
    start: dict
    waves: list
    allies: list = field(default_factory=list)
    #: enemy groups the slot's own kept triggers place by name (``(name, {rank: units})``: the last chapter's
    #: Ashnard in his second form); they keep their names, on any free squares (the trigger moves them)
    carried: list = field(default_factory=list)


def _rank_groups(lines: list[str]) -> dict[str, list[str]]:
    """The groups placement calls name, by difficulty (Rank: the difficulty's; SetMode: one each; a group of its
    own difficulty: that one only; any other: every difficulty)."""
    out = {r: [] for r in RANKS}
    for ln in lines:
        m = shuffle._CALL.match(ln)
        if not m or "Dispos" not in m.group(1):
            continue
        name, groups = m.group(1), re.findall(r'"([^"]*)"', m.group(2))
        if not groups or any(shuffle._EVENT_GROUP.search(g) or "_mikata" in g for g in groups):
            continue
        if name.endswith("SetMode"):
            pairs = list(zip(RANKS, groups))
        elif name.endswith("Rank"):
            pairs = [(r, f"{groups[0]}_{r}") for r in RANKS]
        else:
            own = re.search(r"_([nhm])$", groups[0])
            pairs = [(own.group(1), groups[0])] if own else [(r, groups[0]) for r in RANKS]
        for r, g in pairs:
            if g not in out[r]:
                out[r].append(g)
    return out


def _sections(por_files: Path, battle_map: str) -> dict[str, dict[str, list]]:
    """A Path of Radiance map's sections by file: ``{"c": {name: units}, "n": ..., "h": ..., "m": ...}``."""
    raw = lz10.decompress((por_files / "zmap" / battle_map / "dispos.cmp").read_bytes())
    out = {}
    for e in pak.read_pak_entries(raw):
        m = re.fullmatch(r"dispos_([cnhm])\.bin", e.name)
        if m:
            doc = dispo.parse_dispo(pak.read_pak_file_content(raw, e))
            out[m.group(1)] = {s.name: s.units for s in doc.sections if not s.is_link}
    return out


def _section_headers(por_files: Path, battle_map: str) -> dict[str, int]:
    raw = lz10.decompress((por_files / "zmap" / battle_map / "dispos.cmp").read_bytes())
    out = {}
    for e in pak.read_pak_entries(raw):
        if re.fullmatch(r"dispos_[cnhm]\.bin", e.name):
            for s in dispo.parse_dispo(pak.read_pak_file_content(raw, e)).sections:
                if not s.is_link and isinstance(s.header, int):
                    out.setdefault(s.name, s.header)
    return out


def _area_only_flags(script: "shuffle._Script", body: list[str]) -> list[str]:
    """The flags ``body`` waits for (``if not get(...)``, or ``and get(...)`` in a longer condition) that only the
    script's area triggers set."""
    out = []
    text = "\n".join(body)
    for flag in re.findall(r'^\s*if not get\("([^"]+)"\):', text, re.M) + re.findall(r' and get\("([^"]+)"\)', text):
        setters = [sp for sp in script.spans if f'set("{flag}")' in "\n".join(script.text(sp))]
        if setters and all("on_area" in script.decorators(sp) for sp in setters):
            out.append(flag)
    return out


def _drop_returns_left(body: list[str]) -> list[str]:
    """``body`` without the ``return 0`` lines whose ``if`` was taken out (one indent deeper than the line before)."""
    out = []
    for ln in body:
        prev = out[-1] if out else "    "
        deeper = len(ln) - len(ln.lstrip()) > len(prev) - len(prev.lstrip())
        if ln.strip() == "return 0" and not prev.rstrip().endswith(":") and (deeper or prev.strip() == "return 0"):
            continue
        out.append(ln)
    return out


#: The triggers whose allies come over (turns, and after an action); an area's squares are the old map's
ALLY_TRIGGERS = frozenset({"before_phase", "on_phase", "after_action"})


def slot_allies(por_files: Path, script: "shuffle._Script", battle_map: str) -> list[SlotAlly]:
    """``script``'s allies who join its battle on ``battle_map``: the groups of units not its enemies (and not the
    army's own squares) that its scene after the preparations places, or its turn triggers."""
    F = dispo.FIELD
    files = _sections(por_files, battle_map)
    headers = _section_headers(por_files, battle_map)

    def allies_in(lines: list[str]) -> list[tuple[str, list]]:
        out = []
        for call in _DISPOS_CALL.finditer("\n".join(lines)):
            for name in re.findall(r'"([^"]+)"', call.group(1)):
                if "mikata" in name or any(name == g for g, _u in out):
                    continue
                us = files.get("c", {}).get(name) or []
                friends = [list(u) for u in us if u[F["faction"]] != 1]
                if us and len(friends) == len(us):
                    out.append((name, friends))
        return out

    found = []
    opening2 = script.span("Opening2")
    if opening2 is not None:
        # (the scene's stand-ins, PID_<name>_EV, leave with it)
        scene = script.flat_body(opening2)
        # (Chapter 3's places Marcia only to send her off the map: she flies in later)
        gone = set(re.findall(r'UnitEscapeByPID\("([^"]+)"\)', "\n".join(scene)))
        for g, us in allies_in(scene):
            us = [u for u in us if not str(u[F["pid"]]).endswith("_EV") and u[F["pid"]] not in gone]
            if us:
                found.append(SlotAlly(g, headers.get(g, 0), us, "prep"))
    for span in script.spans:
        if not shuffle._is_battle(script, span) or not (script.decorators(span) & ALLY_TRIGGERS):
            continue
        body = script.flat_body(span)
        groups = allies_in(body)
        if groups:
            when = "\n".join(script.lines[ln - 1].strip() for ln in span.decorator_lines)
            # a flag the trigger waits for that only the old map's areas set (Greil's arrival in Chapter 7, set
            # when the army walks into the fort): the gate goes and the trigger comes on turn 3
            gates = _area_only_flags(script, body)
            if gates:
                body = [ln for ln in body if not any(re.match(rf'^\s*if not get\("{re.escape(f)}"\):', ln) for f in gates)]
                # (Marcia's arrival in Chapter 3: `if not get(<came>) and get(<the army walked in>):`)
                body = [re.sub("|".join(rf' and get\("{re.escape(f)}"\)' for f in gates), "", ln) for ln in body]
                body = _drop_returns_left(body)
                when = re.sub(r"turn_from=0, turn_to=0", "turn_from=3, turn_to=3", when)
            for k, (g, us) in enumerate(groups):
                # (one ally per group; the trigger's body goes with the first of its groups)
                found.append(SlotAlly(g, headers.get(g, 0), us, when, body if k == 0 else []))
    return found


def carried_groups(por_files: Path, script: "shuffle._Script", battle_map: str, triggers: frozenset[str]) -> list:
    """The groups of enemies and others ``script``'s battle triggers of kinds ``triggers`` place (for
    :attr:`SlotArmy.carried`)."""
    F = dispo.FIELD
    files = _sections(por_files, battle_map)
    lines = [ln for span in script.spans if shuffle._is_battle(script, span) and script.decorators(span) & triggers
             for ln in script.flat_body(span)]
    out = []
    for call in _DISPOS_CALL.finditer("\n".join(lines)):
        for group in re.findall(r'"([^"]+)"', call.group(1)):
            by_rank = {r: [list(u) for u in (files.get(r, {}).get(f"{group}_{r}") or files.get(r, {}).get(group) or [])
                           if u[F["faction"]] != 0] for r in RANKS}
            if any(by_rank.values()) and all(g != group for g, _b in out):
                out.append((group, by_rank))
    return out


def slot_army(por_files: Path, script: "shuffle._Script", battle_map: str) -> SlotArmy:
    """``script``'s own enemies on its own map ``battle_map``: the groups its battle starts with (its opening's
    set-up and FinalDisposition) and the enemy groups its turns bring, every unit as it is."""
    F = dispo.FIELD
    files = _sections(por_files, battle_map)

    def units(rank: str, name: str) -> list:
        found = files.get(rank, {}).get(name) or files.get("c", {}).get(name) or []
        return [list(u) for u in found if u[F["faction"]] == 1]

    lines = shuffle._battle_setup(script, battle_map)
    final = script.span("FinalDisposition")
    if final is not None:
        lines += script.flat_body(final)
    named = _rank_groups(lines)
    start = {r: [u for g in named[r] for u in units(r, g)] for r in RANKS}

    def base(name: str) -> str:
        return re.sub(r"_[cnhm]$", "", name[len(battle_map) + 1:]) if name.startswith(battle_map + "_") else name

    started = {base(g) for gs in named.values() for g in gs}
    enemy = {base(n) for f in files.values() for n, us in f.items()
             if us and all(u[F["faction"]] == 1 for u in us) and not shuffle._EVENT_GROUP.search(n)}
    waves = []
    for turn, phase, groups in reinforcements(script.source, battle_map, enemy - started - {"first"}):
        by_rank = {r: [u for g in groups for u in (units(r, f"{battle_map}_{g}_{r}") or
                                                   units(r, f"{battle_map}_{g}_c") or
                                                   units(r, f"{battle_map}_{g}"))] for r in RANKS}
        if any(by_rank.values()):
            waves.append((turn, phase, by_rank))
    return SlotArmy(start, waves, slot_allies(por_files, script, battle_map))


def _place(u: list, site: _Site) -> list:
    F = dispo.FIELD
    u = list(u)
    u[F["pos_x"]], u[F["pos_y"]], u[F["pos2_x"]], u[F["pos2_y"]] = site.x, site.y, site.x2, site.y2
    return u


def _reclass(u: list, site: _Site, ground: Ground) -> bool:
    """Give ``u`` a class of its tier that can stand on ``site`` and use its weapons (``RD_ROLES``' classes, in
    their order), as the site asks; False when none can."""
    F = dispo.FIELD
    data = ground.data
    jid = u[F["jid"]]
    tier = data.tier(jid)
    if tier == 0:
        return False  # a laguz keeps its kind
    items = [u[F[f"item{i}"]] for i in range(8) if isinstance(u[F[f"item{i}"]], str)]
    candidates = list(dict.fromkeys(j for role in RD_ROLES.values() for j in role if j))
    for other in candidates:
        if other in data.classes and data.tier(other) == tier and ground.fits(other, site) and \
                all(data.can_wield(other, i) for i in items):
            u[F["jid"]] = other
            return True
    return False


def _strength(u: list, data: PorData) -> int:
    F = dispo.FIELD
    return max(1, data.tier(u[F["jid"]])) * 20 + int(u[F["level"]])


def _near(ground: Ground, seeds: list[tuple[int, int]], away: list[tuple[int, int]], taken: set) -> list:
    """The map's squares nearest the seeds first, at least a few squares from the army's start."""
    if not seeds:
        seeds = [((ground.box[0] + ground.box[1]) // 2, (ground.box[2] + ground.box[3]) // 2)]
    squares = [(x, y) for x in range(ground.w) for y in range(ground.h) if ground.inside(x, y) and (x, y) not in taken]
    if getattr(ground, "reach", None) is not None:
        # (while enemies are placed: squares the army gets to, else a far square would hide every near one)
        squares = [s for s in squares if ground.joins(None, *s)]
    for keep in _KEEP_AWAY:
        far = [s for s in squares if all(abs(s[0] - a) + abs(s[1] - b) >= keep for a, b in away)]
        if far:
            return sorted(far, key=lambda s: (min(abs(s[0] - a) + abs(s[1] - b) for a, b in seeds), s))
    return []


def place_start(units: list, sites: list[_Site], ground: Ground, away: list[tuple[int, int]]) -> list:
    """The slot's starting enemies on the Radiant Dawn map's: the boss on its boss's square, then the strongest
    square to come takes the strongest unit that can stand there; squares none can stand on are used last, the
    strongest unit left taking a class of its tier that can; units beyond the map's squares go on the free squares
    nearest them."""
    F = dispo.FIELD
    data = ground.data
    boss = next((u for u in units if u[F["flags"]] & COMMANDER), None)
    rest = sorted((u for u in units if u is not boss), key=lambda u: -_strength(u, data))
    order = sorted(sites, key=lambda s: (not s.boss, -s.strength))
    out, taken = [], set()

    def put(u, site):
        out.append(_place(u, site))
        taken.add((site.x2, site.y2))

    def nearest(u, around):
        for x, y in _near(ground, around, away, taken):
            if ground.stands(u[F["jid"]], x, y) and ground.joins(u[F["jid"]], x, y):
                return _Site(x, y, x, y)
        return None

    if boss is not None:
        site = order.pop(0) if order else None
        if site is None or not ground.fits(boss[F["jid"]], site):
            site = nearest(boss, [(site.x2, site.y2)] if site else [(s.x2, s.y2) for s in sites])
        if site is not None:
            put(boss, site)
    unfit = []
    for site in order:
        if not rest:
            break
        if (site.x2, site.y2) in taken:
            continue
        u = next((u for u in rest if ground.fits(u[F["jid"]], site)), None)
        if u is None:
            unfit.append(site)
            continue
        rest.remove(u)
        put(u, site)
    # squares none of the units left can stand on, when there are units left: the strongest takes a class that can
    for site in unfit:
        if not rest:
            break
        u = rest[0]
        if _reclass(u, site, ground):
            rest.remove(u)
            put(u, site)
    for u in rest:
        site = nearest(u, [(s.x2, s.y2) for s in sites])
        if site is not None:
            put(u, site)
    return out


def place_wave(units: list, sites: list[_Site], ground: Ground, away: list[tuple[int, int]]) -> list:
    """A reinforcement wave of the slot on a Radiant Dawn wave's squares, in turn (they walk in from where
    Radiant Dawn's do; the game moves a unit whose square is taken to the nearest free one)."""
    F = dispo.FIELD
    out = []
    if getattr(ground, "reach", None) is not None:
        # (sites the army cannot get to, as the other half's of a map two battles share, are left: squares nearest
        # the others, or the map's middle, that it can)
        sites = [s for s in sites if ground.joins(None, s.x2, s.y2)]
    for k, u in enumerate(units):
        u = list(u)
        ring = sites[k % len(sites):] + sites[:k % len(sites)] if sites else []
        site = next((s for s in ring if ground.fits(u[F["jid"]], s)), None)
        if site is None and ring and _reclass(u, ring[0], ground):
            site = ring[0]
        if site is None:
            for x, y in _near(ground, [(s.x2, s.y2) for s in sites], away, set()):
                if ground.stands(u[F["jid"]], x, y) and ground.joins(u[F["jid"]], x, y):
                    site = _Site(x, y, x, y)
                    break
        if site is not None:
            out.append(_place(u, site))
    return out


def convert_units(rd_dir: Path, old: str, new: str, ground: Ground, armies: dict[str, SlotArmy], rd_waves):
    """The map's ``dispos.cmp`` for Path of Radiance (the pack of ``dispos_c/n/h/m.bin``): the army's squares
    (Radiant Dawn's), and for each slot (``armies``, by its script's name) its own enemies on Radiant Dawn's:
    ``<map>_first_<slot>_<rank>`` and ``<map>_z<k>_<slot>_<rank>``. Returns ``(bytes, {slot: (first group,
    [(turn, phase, group)], boss square or None)}, player squares)``; ``rd_waves`` are Radiant Dawn's
    ``(turn, phase, [group])``."""
    enemies, squares = _rd_units(rd_dir, old)
    return place_armies(enemies, squares, RD_SOURCES, old, new, ground, armies, rd_waves)


#: The movement type of the classes that fly
FLIER_MOVE_TYPE = 9
#: Terrains that open in the battle (doors and gates): the army gets past them
OPENS = frozenset(("扉", "城門"))


def army_ground(ground: Ground, squares: list) -> set:
    """The squares of the playable grid a unit on foot can walk to from the army's ``squares``, through doors and
    gates (a locked room's enemies are met once it opens)."""
    def open_(x, y):
        return ground.stands(_FOOT, x, y) or (ground.inside(x, y) and ground.grid[x][y] in OPENS)
    seen = {q for q in squares if open_(*q)}
    todo = list(seen)
    while todo:
        x, y = todo.pop()
        for q in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if q not in seen and open_(*q):
                seen.add(q)
                todo.append(q)
    return seen


def walkable_from(ground: Ground, squares: list) -> set:
    """The squares of the playable grid a unit on foot can walk to from ``squares``."""
    seen = {q for q in squares if ground.stands(_FOOT, *q)}
    todo = list(seen)
    while todo:
        x, y = todo.pop()
        for q in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if q not in seen and ground.stands(_FOOT, *q):
                seen.add(q)
                todo.append(q)
    return seen


def place_allies(units: list, ground: Ground, squares: list, taken: set) -> list:
    """An ally group beside the army: each unit on the free square nearest the army's squares that its class stands
    on and the army can walk to (a flier is talked to from beside it; ``taken`` grows with them)."""
    F = dispo.FIELD
    out = []
    walk = walkable_from(ground, squares)
    for u in units:
        near = _near(ground, squares, [], taken | set(squares))
        for x, y in [q for q in near if q in walk] + [q for q in near if q not in walk]:
            if ground.stands(u[F["jid"]], x, y):
                taken.add((x, y))
                out.append(_place(u, _Site(x, y, x, y)))
                break
    return out


#: A unit on foot, for the player squares
_FOOT = "JID_RANGER"


def onto_grid(squares: list, ground: Ground) -> list:
    """The player squares, each one past the playable grid (or that a unit on foot cannot stand on) moved to the
    nearest free one inside it that it can: Radiant Dawn's grid border does not bound its armies' squares the way
    Path of Radiance's does (rd0407a's first player group stands wholly past it), and a unit past the grid never
    gets a turn."""
    x0, x1, y0, y1 = ground.box
    inside = [(x, y) for y in range(y0, y1) for x in range(x0, x1) if ground.stands(_FOOT, x, y)]
    good = {q for q in squares if ground.stands(_FOOT, *q)}
    out: list = []
    for x, y in squares:  # (in order: the first square is the commander's)
        if (x, y) in good:
            if (x, y) not in out:
                out.append((x, y))
            continue
        free = [q for q in inside if q not in out and q not in good]
        if free:
            out.append(min(free, key=lambda q: (abs(q[0] - x) + abs(q[1] - y), q[1], q[0])))
    return out


def place_armies(enemies: list, squares: list, sources: dict, old: str, new: str, ground: Ground,
                 armies: dict[str, SlotArmy], map_waves, allies_out: Optional[dict] = None,
                 least: tuple[int, int] = (MIN_ENEMIES, MIN_SQUARES)):
    """:func:`convert_units` from a map's enemies (``_Rd``: their groups, ranks and squares), player squares and
    waves ``(turn, phase, [group])``, whichever game they come from; ``sources``: the ranks each difficulty's
    squares come from."""
    squares = onto_grid(squares, ground)
    if len([e for e in enemies if e.group == "first" and e.rank in sources["n"]]) < least[0]:
        raise RdMapError(f"{old}: fewer than {least[0]} starting enemies to bring over")
    if len(squares) < least[1]:
        raise RdMapError(f"{old}: fewer than {MIN_SQUARES} player squares")
    rd_waves = map_waves
    F = dispo.FIELD
    per_rank: dict[str, list] = {r: [] for r in RANKS}
    ally_sections: list = []
    battles = {}
    reach = army_ground(ground, squares)
    for slot, army in armies.items():
        # (enemies only where the army can get to them: Chapter 13's map's enemy ship holds the crows of its chapter)
        ground.reach = reach
        tag = slot.lower()
        first = f"{new}_first_{tag}"
        waves = []
        boss_square = None
        for r in RANKS:
            mine = [e for e in enemies if e.rank in sources[r]]
            starts = [_site(e) for e in mine if e.group == "first"]
            placed = place_start(army.start[r], starts, ground, squares)
            per_rank[r].append((f"{first}_{r}", placed))
            if r == RANKS[0]:
                boss_square = next(((u[F["pos2_x"]], u[F["pos2_y"]]) for u in placed if u[F["flags"]] & COMMANDER), None)
            edge = sorted(starts, key=lambda s: -min(abs(s.x2 - a) + abs(s.y2 - b) for a, b in squares))
            for k, (turn, phase, by_rank) in enumerate(army.waves):
                if rd_waves:
                    groups = rd_waves[k % len(rd_waves)][2]
                    sites = [_site(e) for e in mine if e.group in groups] or edge
                else:
                    sites = edge[:max(1, len(edge) // 2)]
                name = f"{new}_z{k + 1:02d}_{tag}"
                per_rank[r].append((f"{name}_{r}", place_wave(by_rank[r], sites, ground, squares)))
                if r == RANKS[0]:
                    waves.append((turn, phase, name))
        battles[slot] = (first, waves, boss_square)
        ground.reach = None
        for name, by_rank in army.carried:
            for r in RANKS:
                if by_rank.get(r):
                    taken = {(u[F["pos2_x"]], u[F["pos2_y"]]) for _n, us in per_rank[r] for u in us}
                    per_rank[r].append((name if name.endswith(f"_{r}") else f"{name}_{r}",
                                        place_allies(by_rank[r], ground, squares[::-1], taken)))
        # its allies who join, beside the army's squares (in the common file, with their own group's header)
        taken = {(u[F["pos2_x"]], u[F["pos2_y"]]) for _n, us in per_rank[RANKS[0]] for u in us}
        placed_allies = []
        for k, ally in enumerate(army.allies):
            name = f"{new}_a{k + 1:02d}_{tag}_c"
            ally_sections.append((name, ally.header or PLAYER_ARMY, place_allies(ally.units, ground, squares, taken)))
            placed_allies.append((ally, name))
        if allies_out is not None:
            allies_out[slot] = placed_allies
    packed = []
    for rank in ("c", "n", "h", "m"):
        sections = []
        if rank == "c":
            sq = []
            for k, (x, y) in enumerate(squares[:48]):
                u = [0] * len(dispo.FIELD_LAYOUT)
                u[F["pid"]] = "PID_IKE" if k == 0 else NO_UNIT_PID
                u[F["seq_attack"]], u[F["seq_move"]], u[F["seq_heal"]] = "SEQ_ALLUNITATTACK100", \
                    "SEQ_NEARESTUNITMOVE", "SEQ_NOHEAL"
                u[F["mtype"]] = "MTYPE_NORMAL"
                u[F["pos_x"]], u[F["pos_y"]], u[F["pos2_x"]], u[F["pos2_y"]] = x, y, x, y
                # Ike leads the army (FLAG_COMMANDER), as on every Path of Radiance map
                u[F["level"]], u[F["flags"]] = 1, 0x45 if k == 0 else 0x41
                sq.append(u)
            sections.append((f"{new}_mikata_c", PLAYER_ARMY, sq))
            sections += ally_sections
        else:
            sections += [(name, ENEMY_ARMY, units) for name, units in per_rank[rank]]
        packed.append((f"dispos_{rank}.bin", build_dispos(new, rank, sections)))
    return lz10.compress(pak.pack_pak(packed)), battles, squares


def build_dispos(map_name: str, rank: str, sections) -> bytes:
    """A Path of Radiance dispos file: the date link, then ``(name, army byte, units)`` sections."""
    docs = [dispo.DocSection(f"{map_name}_date_{rank}", "2026/12/09 00:00:00")]
    for name, army, units in sections:
        # (an army byte, or a whole header: an ally group keeps its own)
        header = army if army > 0xff else (4 << 16) | (1 << 8) | army
        docs.append(dispo.DocSection(name, header, [dispo.DispoUnitValues(u) for u in units]))
    labels = []
    for s in docs:
        for text in ([s.header] if s.is_link else []) + [x for u in s.units for x in u if isinstance(x, str)]:
            if text not in labels:
                labels.append(text)
    blob, offsets = bytearray(), []
    for s in docs:
        offsets.append(len(blob))
        blob += s.name.encode("ascii") + b"\x00"
    doc = dispo.DispoDocument(docs, list(range(len(docs))), offsets, bytes(blob), labels, b"\x00" * 16, "fe9")
    return dispo.build_dispo(doc)


# ---------------------------------------------------------------------------------------------------- the battle

_DISPOS_CALL = re.compile(r'\b(?:Dispos|DisposRank|DisposSetMode|InstantDispos|InstantDisposRank|'
                          r'InstantDisposSetMode)\(([^)]*)\)')


def reinforcements(rd_source: str, old: str, groups: set[str]) -> list[tuple[int, str, list[str]]]:
    """Radiant Dawn's turn reinforcements of the map: ``(turn, phase, [group])`` for every ``before_phase`` /
    ``on_phase`` trigger of one turn that places a reinforcement group we brought over."""
    out = []
    for m in re.finditer(r"^@(before_phase|on_phase)\(([^)]*)\)\n(def \w+\(\):\n(?:(?:    .*)?\n)*)", rd_source, re.M):
        args = dict(re.findall(r'(\w+)=("[^"]*"|-?\d+|None)', m.group(2)))
        t_from, t_to = args.get("turn_from"), args.get("turn_to")
        if t_from is None or t_from in ("None",) or t_from != t_to:
            continue
        phase = (args.get("phase") or '"enemy"').strip('"')
        found = []
        for call in _DISPOS_CALL.finditer(m.group(3)):
            for name in re.findall(r'"([^"]+)"', call.group(1)):
                g = re.sub(rf"^{old}_", "", re.sub(r"_[cnh]$", "", name))
                if g in groups and g != "first" and g not in found:
                    found.append(g)
        if found and int(t_from) >= 2:
            out.append((int(t_from), phase if phase in ("player", "enemy", "ally") else "enemy", found))
    # the waves Radiant Dawn brings by other means (an area, an event): wave n (z0n, z0n_k...) on turn 1 + 2n,
    # after the last scheduled one
    placed = {g for _t, _p, gs in out for g in gs}
    waves: dict[int, list[str]] = {}
    for g in sorted(groups - placed - {"first"}):
        m = re.match(r"z(\d+)", g)
        if m:
            waves.setdefault(int(m.group(1)), []).append(g)
    last = max((t for t, _p, _g in out), default=1)
    for k, n in enumerate(sorted(waves)):
        out.append((max(2, 1 + 2 * n, last + 2 * (k + 1)) if out else max(2, 1 + 2 * n), "enemy", waves[n]))
    return sorted(out, key=lambda r: r[0])


#: Lines of an ally's trigger that do not come over: the camera, and moves to the old map's squares
_ALLY_DROP = re.compile(r"^\s*(CopyMapCamera|PastMapCamera|InstantFocus\w*|InstantSetMapCamera|CreateEventCamera|"
                        r"SetEventCamera\w*|StartEventCamera|EventCameraWait|DeleteEventCamera|UnitSetPos\w*|"
                        r"UnitMove(Dir|Pos)\w*|UnitWalkDir|DisposContinue|UnitFocusOff|UnitFocusByPID|FocusHardWait|"
                        r"Focus\w*|SetOutLink|MapCamera\w*|BuildInst\w*)\(")


def ally_trigger(ally: SlotAlly, renames: dict[str, str], name: str) -> list[str]:
    """``ally``'s trigger on a borrowed map: its decorator and conditions, flags and talks as they are, its groups
    placed under their new names (``renames``), the others' placements and the camera left out."""
    out = ally.when.splitlines() + [f"def {name}():"]
    for ln in ally.body:
        if _ALLY_DROP.match(ln):
            continue
        # (a unit found by an old map square: on this map any unit, the army's too, can stand there)
        ln = re.sub(r"UnitGetByPos\([^)]*\)", "0", ln)
        call = _DISPOS_CALL.search(ln)
        if call:
            groups = re.findall(r'"([^"]+)"', call.group(1))
            if not any(g in renames for g in groups):
                continue
            ln = re.sub(r"\b\w*Dispos\w*\([^)]*\)", f'InstantDispos("{renames[next(g for g in groups if g in renames)]}")', ln)
        out.append(ln)
    # (an `if` left with nothing under it gets a line)
    fixed = []
    for i, ln in enumerate(out):
        fixed.append(ln)
        if ln.rstrip().endswith(":") and not ln.startswith(("def ", "@")):
            indent = len(ln) - len(ln.lstrip())
            nxt = out[i + 1] if i + 1 < len(out) else ""
            if len(nxt) - len(nxt.lstrip()) <= indent or not nxt.strip():
                fixed.append(" " * (indent + 4) + "WaitF(1)")
    return fixed + [""]


def battle_source(new: str, first: str, waves, prep: bool, setup=(), extra: str = "", flags=(),
                  goal: bool = True, allies=()) -> str:
    """The Radiant Dawn battle as a Path of Radiance map chapter's script (for :func:`shuffle.splice`): its map
    loaded, the player's squares, the slot's starting enemies (group ``first``), its reinforcement waves
    ``(turn, phase, group)`` on its own turns, and the rout goal (``goal``; the map randomizer's borrowed battles
    add their own, :mod:`borrow`). ``setup``: lines run after the map loads (a borrowed map's ballistae);
    ``extra``: functions of the map's own (its villages and chests); ``flags``: more flags for Startup."""
    def placed(g):
        return f'DisposSetMode("{g}_n", "{g}_h", "{g}_m")'
    lines = ["@export", "def Startup():", '    regist("rnd_rd_battle")'] + [f'    regist("{f}")' for f in flags] + [""]
    lines += ["@export", "def FinalDisposition():", f'    InstantDisposSetMode("{first}_n", "{first}_h", "{first}_m")', "",
              "@export", "def RestoreSallyDisposition():", f'    SallySetByGroup("{new}_mikata_c")', "",
              "@export", "def Opening0():", f'    MapLoad("{new}")'] + [f"    {ln.strip()}" for ln in setup] + \
             ['    UnitForcedSallyByPID("PID_IKE")']
    # the slot's allies: those its scene after the preparations placed come as the battle starts (after the
    # preparations, or with the map when it has none); the others by their own triggers
    at_start = [f'    InstantDispos("{group}")' for ally, group in allies if ally.when == "prep"]
    lines += (at_start if not prep else []) + [""]
    if prep:
        lines += ["@export", "def Opening2():", "    WaitF(1)"] + at_start + [""]
    renames = {ally.group: group for ally, group in allies}
    for k, (ally, _group) in enumerate(allies):
        if ally.when != "prep" and ally.body:
            lines += ally_trigger(ally, renames, f"rnd_ally{k + 1}")
    for k, (turn, phase, group) in enumerate(waves):
        lines += [f'@before_phase(turn_from={turn}, turn_to={turn}, phase="{phase}")', f"def rnd_rd_z{k}():",
                  f"    {placed(group)}", ""]
    if goal:
        lines += ["@after_action", "def rnd_rd_rout():", "    if ForceGetCount(1) == 0:", f"        {COMPLETE}", ""]
    if extra:
        lines += [extra.rstrip("\n"), ""]
    return "\n".join(lines)


# ---------------------------------------------------------------------------------------------------- the pools

#: The Radiant Dawn maps each shuffle pool can fight on (by size and how far into the story).
RD_POOLS: tuple[tuple[str, ...], ...] = (
    ("bmap0104", "bmap0106"),
    ("bmap0103", "bmap0105", "bmap0108"),
    ("bmap0203", "bmap0301", "bmap0307"),
    ("bmap0306", "bmap0308", "bmap0401"),
    ("bmap0402", "bmap0405", "bmap0406"),
)


def rd_name(rd_map: str) -> str:
    """The converted map's folder and name: ``bmap0105`` -> ``rd0105``."""
    return "rd" + rd_map[4:]


def _map_bin(map_cmp: bytes) -> bytes:
    raw = lz10.decompress(map_cmp)
    return next(pak.read_pak_file_content(raw, e) for e in pak.read_pak_entries(raw) if e.name.endswith("map.bin"))


def build_all(por_files: Path, rd_files: Path, out_dir: Path) -> list[str]:
    """Write every converted map and every spliced script; return the port's kRdPool rows."""
    chapters = shuffle._chapters(por_files)
    data = PorData(por_files)
    rows, made_from = [], []
    for pool_index, (pool, rd_maps) in enumerate(zip(shuffle.POOLS, RD_POOLS)):
        sources = {s: shuffle._source(por_files, s) for s in pool}
        scripts = {s: shuffle._Script.of(s, sources[s][1]) for s in pool}
        armies = {s: slot_army(por_files, scripts[s], chapters[s].map_name) for s in pool}
        for rd_map in rd_maps:
            new = rd_name(rd_map)
            rd_dir = rd_files / "zmap" / rd_map
            folder = out_dir / "zmap" / "rnd" / new
            folder.mkdir(parents=True, exist_ok=True)
            map_cmp = convert_map((rd_dir / "map.cmp").read_bytes(), rd_map, new)
            (folder / "map.cmp").write_bytes(map_cmp)
            rd_script = rd_files / "Scripts" / f"C{rd_map[4:]}.cmb"
            rd_source = decompile(read_cmb(rd_script.read_bytes()), rd_script.name)[0] if rd_script.exists() else ""
            enemies, _squares = _rd_units(rd_dir, rd_map)
            rd_waves = reinforcements(rd_source, rd_map, {e.group for e in enemies})
            dispos, battles, _squares = convert_units(rd_dir, rd_map, new, Ground(_map_bin(map_cmp), data), armies,
                                                      rd_waves)
            (folder / "dispos.cmp").write_bytes(dispos)
            made_from.append(f"{new} " + " ".join(sorted({chapters[slot].map_name for slot in pool})))
            rows.append(f'    {{{pool_index}, "{new}"}},')
            for slot in pool:
                raw, _source = sources[slot]
                prep = scripts[slot].span("Opening2") is not None
                first, waves, _boss = battles[slot]
                battle = shuffle._Script.of(new, battle_source(new, first, waves, prep))
                spliced = shuffle.splice(scripts[slot], battle, new, slot_triggers=SLOT_TRIGGERS)
                data_cmb = write_cmb(compile_source(spliced, base=raw).script)
                path = out_dir / "Scripts" / "rnd" / f"{slot}_on_{new}.cmb"
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data_cmb)
    # which Path of Radiance maps' units each dispos.cmp holds: the port's map-goals patch makes it from theirs
    (out_dir / "zmap" / "rnd" / "sources.txt").write_bytes(("\n".join(made_from) + "\n").encode())
    return rows


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(__doc__.strip().splitlines()[-4].strip())
        return 2
    print("\n".join(build_all(Path(argv[0]), Path(argv[1]), Path(argv[2]))))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
