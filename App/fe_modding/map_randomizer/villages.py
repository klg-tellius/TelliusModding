"""Villages for the FE9 PC Port map randomizer's Map Events: the map's own villages move, and new ones appear.

A Path of Radiance village is always laid out the same way: a house model three squares wide and two deep (its
corner on the block's top-left square, angle 0) whose map object carries the visitable bits (``mapbuilddesc``
flag byte c ``0x2b``: ``BuildDestruction`` finds it near the square in front), the burnt house
``des_house_crimea_01`` on the same squares (shown when bandits burn it), and a ``stone_01`` doorstep on the
square in front of the house's middle. That square is the visit square: the script's ``@on_location(...,
action="visit")`` and ``action="destroy_house"`` events are on it. The six house squares are ruins terrain (廃墟).

The port moves a map's villages (house, burnt house, doorstep, the squares' terrain and the two events) at runtime
onto one of the map's free spots, and can add new ones. A new village needs its models in the map file, so every
map variant the port can load for a Path of Radiance battle carries ``KITS`` parked village kits (house, burnt
house, doorstep, each on square ``PARK``, hidden by the port until one is placed): :func:`add_kits`, run by
markers.py and borrow.py on the maps they write and by :func:`build_all` on ``zmap/r<nn>_v/`` (the chapter's own
map with the kits). The house is the map's own visitable house, else a copy of one of its plain three-by-two
houses made visitable, else one copied from another map of the same land (``DONORS``).

Each chapter script variant gets the kits' events (:func:`add_placeholders`): a visit and a destroy_house event on
placeholder square ``PLACEHOLDERS[k]``, which the port moves onto the doorstep of the kit it places (or switches
off, by setting the event's flag, when the kit stays parked). The visit plays the port's villager line
(``MS_RNDVIL_<k>``) and gives ``IID_RNDVIL<k>``, an item the port picks by the seed. ``zmap/r<nn>_v/``'s script
is ``Scripts/rnd/<script>_vil.cmb``: the chapter's own with the placeholders.

The spots (:func:`spots`) are worked out here, where the map's units and events are known: three-by-three blocks
of flat open ground (the house and the doorstep) that no object, unit or event is on, the doorstep reachable on
foot from the player's start and at least ``START_GAP`` squares from it. The port picks among them by the seed
and keeps the villages apart.

    python -m fe_modding.map_randomizer.villages FILES_DIR OUT_DIR

writes ``zmap/r<nn>_v/`` and ``Scripts/rnd/<script>_vil.cmb`` under OUT_DIR and prints the port's spot table.
"""
from __future__ import annotations

import re
import struct
import sys
from collections import deque
from dataclasses import replace
from pathlib import Path

from fe_modding import map_heights, map_props
from fe_modding.formats import animation, dispo, fe8data, lz10, map_file, pak
from fe_modding.formats.cmb import compile_source, decompile, read_cmb, write_cmb

#: Parked village kits per map
KITS = 2
#: Where the kits wait (hidden): the goal flags' square (markers.PARK)
PARK = (0, 0)
#: The kits' event squares until the port moves them (port/replace/map_randomizer.cpp kVillageSquare): inside the
#: game's 64-square tables, off every Path of Radiance battle map
PLACEHOLDERS = ((56, 56), (57, 57))
#: A visitable house's bits in its flag byte c (a plain house has 0x21, a village's 0x2b or Gallia's 0x0b): the
#: bits ``BuildDestruction`` looks for (0xa00 of the flags word)
VISITABLE = 0x0A
BURNT = "des_house_crimea_01"
DOORSTEP = "stone_01"
#: The map the burnt house and the doorstep come from
BASE_DONOR = "bmap02"
#: A house per land, from a map that has it: (map, model). Chapter maps by number (bmap<nn>).
DONORS = {"crimea": ("bmap02", "house_crimea_01"), "gallia": ("bmap10", "house_garia_01"),
          "daein": ("bmap21", "house_dayne_01")}
#: The land of a battle map without a house of its own (the rest are Crimea's, Begnion's or Gallia's borders,
#: which use Crimean houses on the disc too)
LAND = {**{f"bmap{n:02d}": "gallia" for n in (9, 10)}, **{f"bmap{n:02d}": "daein" for n in range(18, 24)}}
#: Maps that never get a village: indoors (castles, prisons), and the ships at sea
NO_VILLAGES = {"bmap08", "bmap11", "bmap13", "bmap14", "bmap17", "bmap22", "bmap23", "bmap28", "bmap29"}
INFANTRY = 1  # movement type (fe8data.MOVEMENT_TYPE_NAMES)
#: Terrain a village never goes on (besides impassable, object and healing terrain)
STORY_TERRAIN = {"宝箱", "扉", "民家", "村", "門", "城門", "玉座", "制圧", "到達", "アーチ", "投石器", "台座", "砦",
                 "階段", "橋", "出口", "廃墟"}
#: The most height difference across a spot (one step)
FLAT = 220
#: A doorstep's least distance from a square of the player's start
START_GAP = 4
#: The most spots kept per map (spread out)
MOST_SPOTS = 24


def _members(map_cmp: bytes) -> tuple[list[pak.PakEntry], dict[str, bytes]]:
    raw = lz10.decompress(map_cmp)
    entries = pak.read_pak_entries(raw)
    return entries, {e.name: pak.read_pak_file_content(raw, e) for e in entries}


def _pack(entries: list[pak.PakEntry], files: dict[str, bytes]) -> bytes:
    return lz10.compress(pak.pack_pak([(e.name, files[e.name]) for e in entries], [e.reserved for e in entries]))


# -- kits ----------------------------------------------------------------------------------------------------------

_donor_cache: dict = {}


def _donor(files_dir: Path, name: str) -> dict[str, bytes]:
    key = (str(files_dir), name)
    if key not in _donor_cache:
        _donor_cache[key] = _members((files_dir / "zmap" / name / "map.cmp").read_bytes())[1]
    return _donor_cache[key]


def _house_for(files_dir: Path, map_name: str, entries, files) -> str:
    """The visitable house model the map's kits use (added to the map when it has none)."""
    data = map_file.read_map_bytes(files["map.bin"])
    visitable = [o for o in data.build_desc if o.filename.startswith("house") and o.flag_bits_c & VISITABLE == VISITABLE]
    # (a house's shape: an unturned copy of it on the map covers three squares by two)
    shaped = {data.build_desc[i.desc_index].filename for i in data.build_inst
              if i.angle == 0 and (i.end_x2 - i.x2, i.end_y2 - i.y2) == (2, 1)}
    # (only a house with an animation: the visitable bits include 'animated' (0x200 of the flags word), so the game
    # opens the house's .ga; a house without one cannot load as a village)
    own = [o for o in data.build_desc if o.filename.startswith("house") and o.filename in shaped
           and f"{o.filename}.ga" in files]
    if visitable:
        return visitable[0].filename
    if own:
        # one of its own houses, made visitable under a new name (the same model and textures)
        name = map_props.free_prop_name(files, data, own[0].filename + "_v")
        for ext in ("gs", "g", "ga"):
            if f"{own[0].filename}.{ext}" in files:
                entries.append(pak.PakEntry(f"{name}.{ext}", 0, 0))
                files[f"{name}.{ext}"] = files[f"{own[0].filename}.{ext}"]
        files["map.bin"], _ = map_file.add_build_object(
            files["map.bin"], replace(own[0], filename=name, flag_bits_c=own[0].flag_bits_c | VISITABLE))
        return name
    donor_map, model = DONORS[LAND.get(map_name, "crimea")]
    return map_props.copy_prop(_donor(files_dir, donor_map), model, entries, files)


def add_kits(files_dir: Path, map_name: str, entries: list[pak.PakEntry], files: dict[str, bytes]) -> None:
    """Park ``KITS`` village kits (house, burnt house, doorstep) on ``PARK`` of the map (``files``: its unpacked
    ``map.cmp``; ``map_name``: the battle map it is, ``bmap<nn>``). Maps of ``NO_VILLAGES`` get none."""
    if map_name in NO_VILLAGES:
        return
    house = _house_for(files_dir, map_name, entries, files)
    data = map_file.read_map_bytes(files["map.bin"])
    for model in (BURNT, DOORSTEP):
        if not any(o.filename == model for o in data.build_desc):
            map_props.copy_prop(_donor(files_dir, BASE_DONOR), model, entries, files)
    data = map_file.read_map_bytes(files["map.bin"])
    index = {o.filename: i for i, o in enumerate(data.build_desc)}
    records = map_file.instance_records(files["map.bin"])
    x, y = PARK
    for _k in range(KITS):
        # (the squares covered as the vanilla villages' are: three by two, the doorstep one; the port sets the height)
        for model, (w, d) in ((house, (3, 2)), (BURNT, (3, 2)), (DOORSTEP, (1, 1))):
            records.append(struct.pack(">bbBbbbbbf", x, y, 0, index[model], x, y, x + w - 1, y + d - 1, 0.0))
    files["map.bin"] = map_file.set_build_instances(files["map.bin"], records)
    if map_name == STEFAN_MAP:
        add_stefan_marker(files_dir, entries, files)


#: Chapter 15's desert, where Stefan waits: a flat stone (a village doorstep) marks his trigger square and a palm tree
#: (the desert's own) stands beside it, parked on ``PARK`` until the port places them with him (map_randomizer.cpp placeStefan)
STEFAN_MAP = "bmap16"
STEFAN_MARKER = (("bmap02", "stone_01", "stefan_stone"), ("bmap16", "tree_coco_01", "stefan_palm"))


def add_stefan_marker(files_dir: Path, entries: list[pak.PakEntry], files: dict[str, bytes]) -> None:
    for donor_map, model, name in STEFAN_MARKER:
        map_props.copy_prop(_donor(files_dir, donor_map), model, entries, files, name)
    data = map_file.read_map_bytes(files["map.bin"])
    index = {o.filename: i for i, o in enumerate(data.build_desc)}
    records = map_file.instance_records(files["map.bin"])
    x, y = PARK
    for _donor_map, _model, name in STEFAN_MARKER:
        records.append(struct.pack(">bbBbbbbbf", x, y, 0, index[name], x, y, x, y, 0.0))
    files["map.bin"] = map_file.set_build_instances(files["map.bin"], records)


#: Radiant Dawn maps' kits, from RD's Crimean village map (converted): a house its burnt version stands on, and a
#: flower bed for the doorstep, renamed as the port looks for them (house*, des_house*, stone*)
RD_DONOR = "bmap0202"
RD_HOUSE = ("house_crm01", "house_rdvil")
RD_BURNT = ("des_crm01", "des_house_rdvil")
RD_DOORSTEP = ("flwr02", "stone_rdvil")
_rd_donor_cache: dict[str, dict[str, bytes]] = {}


def _rd_donor(rd_files: Path) -> dict[str, bytes]:
    from fe_modding.map_randomizer import rd_maps
    key = str(rd_files)
    if key not in _rd_donor_cache:
        cmp_ = rd_maps.convert_map((rd_files / "zmap" / RD_DONOR / "map.cmp").read_bytes(), RD_DONOR,
                                   rd_maps.rd_name(RD_DONOR))
        donor = _members(cmp_)[1]
        # (a visitable house is also an animated one: the game opens its .ga, so it must have one)
        donor[f"{RD_HOUSE[0]}.ga"] = house_clip()
        _rd_donor_cache[key] = donor
    return _rd_donor_cache[key]


def house_clip() -> bytes:
    """A house's idle clip, laid out as Path of Radiance's village houses' (``house_crimea_01.ga``): bone 1
    (``pCube1``, the only bone of both games' house models) turns on Y from 145 to 0 degrees over frames 1-30,
    and event code 1807 at frame 15. The bits ``BuildDestruction`` wants on a house (0xa00 of its flags) include the
    'animated' bit (0x200), so ``chapterMapLoad`` opens ``<house>.ga`` and a house without one cannot load."""
    curve = animation.AnimCurve(bone_index=1, channel=4, scale_shift=7, end_frame=30,
                                keyframes=[animation.Keyframe(1, 145 << 7), animation.Keyframe(30, 0)])
    events = [animation.EventKey(frame=15, codes=(1807,))]
    footer = animation.GaFooter()
    footer.blocks[0] = animation.write_event_block(events)
    footer.order = [0]
    anim = animation.GaAnimation(header=animation.GaHeader(words=(84, 0, 0, 17, 0, 1, 60, 1, 48, 64, 0, 76)),
                                 groups=[animation.BoneGroup(bone_index=1, channel_mask=16, first_curve=0, curve_count=1)],
                                 curves=[curve], events=events, footer=footer)
    return animation.write_animation(anim)


def add_rd_kits(rd_files: Path, entries: list[pak.PakEntry], files: dict[str, bytes]) -> None:
    """Park ``KITS`` village kits on a converted Radiant Dawn map (``files``: its unpacked ``map.cmp``), made from
    :data:`RD_DONOR`'s house, burnt house and flower bed; the house is made visitable."""
    donor = _rd_donor(rd_files)
    for source, name in (RD_HOUSE, RD_BURNT, RD_DOORSTEP):
        data = map_file.read_map_bytes(files["map.bin"])
        if not any(o.filename == name for o in data.build_desc):
            map_props.copy_prop(donor, source, entries, files, name)
    data = map_file.read_map_bytes(files["map.bin"])
    house = next(o for o in data.build_desc if o.filename == RD_HOUSE[1])
    files["map.bin"] = map_file.patch_object_field(files["map.bin"], house, "flag_bits_c", house.flag_bits_c | VISITABLE)
    data = map_file.read_map_bytes(files["map.bin"])
    index = {o.filename: i for i, o in enumerate(data.build_desc)}
    records = map_file.instance_records(files["map.bin"])
    x, y = PARK
    for _k in range(KITS):
        for model, (w, d) in ((RD_HOUSE[1], (3, 2)), (RD_BURNT[1], (3, 2)), (RD_DOORSTEP[1], (1, 1))):
            records.append(struct.pack(">bbBbbbbbf", x, y, 0, index[model], x, y, x + w - 1, y + d - 1, 0.0))
    files["map.bin"] = map_file.set_build_instances(files["map.bin"], records)


def rd_indoor(rd_files: Path, rd_map: str) -> bool:
    """True for a Radiant Dawn battle map (``bmap<nnnn>``) that is indoors, so gets no village: one with castle
    interior pieces (``indr*``), or with weather 14 (Path of Radiance gives that to its indoor maps only)."""
    from fe_modding.map_randomizer import rd_maps
    raw = rd_maps._map_bin((rd_files / "zmap" / rd_map / "map.cmp").read_bytes())
    data = map_file.read_map_bytes(raw)
    return (any(o.filename.startswith("indr") for o in data.build_desc)
            or (data.extra.unknown_tail >> 20) & 0x1f == rd_maps._NO_SKY_WEATHER)


def with_rd_kits(rd_files: Path, map_cmp: bytes) -> bytes:
    """A converted Radiant Dawn ``map_cmp`` with the village kits parked on it (:func:`add_rd_kits`)."""
    entries, files = _members(map_cmp)
    add_rd_kits(rd_files, entries, files)
    return _pack(entries, files)


def rd_map_spots(map_cmp: bytes, por_files: Path, dispos_cmp: bytes, source: str) -> list[tuple[int, int]]:
    """The spots of a converted Radiant Dawn map (its units: ``dispos_cmp``, the slots' armies placed on it; its
    events: ``source``, a battle script made for it)."""
    types = {t.name: t for t in fe8data.read_terrain_types((por_files / "FE8Data.bin").read_bytes())}
    return spots(_members(map_cmp)[1], types, source, dispos_cmp)


def with_kits(files_dir: Path, map_name: str, map_cmp: bytes) -> bytes:
    """``map_cmp`` with the village kits parked on it (:func:`add_kits`)."""
    if map_name in NO_VILLAGES:
        return map_cmp
    entries, files = _members(map_cmp)
    add_kits(files_dir, map_name, entries, files)
    return _pack(entries, files)


# -- script --------------------------------------------------------------------------------------------------------

def visit_flag(k: int) -> str:
    return f"rnd_vil{k + 1}"


def add_placeholders(source: str) -> str:
    """The script with the kits' visit and destroy_house events on their placeholder squares, their flags registered
    in its Startup (an event's flag only switches it off once registered: unregistered, ``set`` does nothing and the
    house could be visited again and again)."""
    flags = [f'    regist("{visit_flag(k)}")' for k in range(len(PLACEHOLDERS))]
    lines = source.rstrip("\n").splitlines()
    at = next((i for i, ln in enumerate(lines) if ln.startswith("def Startup(")), None)
    if at is not None:
        lines[at + 1:at + 1] = flags
    else:
        lines += ["", "", "@export", "def Startup():"] + flags
    out = "\n".join(lines) + "\n"
    for k, (x, y) in enumerate(PLACEHOLDERS):
        flag = visit_flag(k)
        out += (f'\n\n# the map randomizer\'s village {k + 1}\n'
                f'@on_location(x={x}, y={y}, action="visit", name="{flag}")\n'
                f'def rnd_village{k + 1}():\n'
                f'    var v0 = MindGetMe()\n'
                f'    ENVQuietOn()\n'
                f'    BGMQuietOn(0)\n'
                f'    TalkEvent("MS_RNDVIL_{k + 1}")\n'
                f'    BGMQuietOff(0)\n'
                f'    ENVQuietOff()\n'
                f'    VisitOut(v0, EventGetX(), EventGetY())\n'
                f'    if Comeback():\n'
                f'        Fade(2, 166)\n'
                f'        FadeWait()\n'
                f'    MindGetItem("IID_RNDVIL{k + 1}")\n'
                f'    set("{flag}")\n'
                f'\n\n@on_location(x={x}, y={y}, action="destroy_house", name="{flag}")\n'
                f'def rnd_village{k + 1}_burn():\n'
                f'    BuildDestruction(EventGetX(), EventGetY())\n'
                f'    set("{flag}")\n')
    return out


def village_script(original: bytes, script: str) -> bytes:
    """The chapter's own script (``original``: Scripts/<script>.cmb) with the placeholders."""
    raw = read_cmb(original)
    source, _ = decompile(raw, f"{script}.cmb")
    return write_cmb(compile_source(add_placeholders(source), base=raw).script)


# -- spots ---------------------------------------------------------------------------------------------------------

def _unit_squares(dispos_cmp: bytes) -> tuple[set, list]:
    """Every square a unit starts on or comes to, and the player's start squares (where they start and where
    they go)."""
    units, start = set(), []
    raw = lz10.decompress(dispos_cmp)
    for entry in pak.read_pak_entries(raw):
        for section in dispo.read_dispo_bytes(pak.read_pak_file_content(raw, entry)):
            for unit in section.units:
                f = {dispo.field_name(fl.index): fl.value for fl in unit.fields if dispo.field_name(fl.index)}
                units.add((f["pos_x"], f["pos_y"]))
                units.add((f["pos2_x"], f["pos2_y"]))
                if "mikata" in section.name:
                    # (both squares: a unit can start off the playable area and walk in)
                    start.append((f["pos_x"], f["pos_y"]))
                    start.append((f["pos2_x"], f["pos2_y"]))
    return units, start


def spots(files: dict[str, bytes], types: dict, source: str, dispos_cmp: bytes,
          keep_clear: set = frozenset()) -> list[tuple[int, int]]:
    """The doorsteps a village can have on this map (its house on the three squares two and one rows above)."""
    data = map_file.read_map_bytes(files["map.bin"])
    grid = map_file.terrain_grid(files["map.bin"])
    width, height = len(grid), len(grid[0])
    covered = set()
    for inst in data.build_inst:
        x0, x1 = sorted((inst.x2, inst.end_x2))
        y0, y1 = sorted((inst.y2, inst.end_y2))
        if (x1 - x0 + 1) * (y1 - y0 + 1) * 4 > width * height:
            continue  # (the map's ground and water)
        covered |= {(x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)}
        covered.add((inst.x, inst.y))
    units, start = _unit_squares(dispos_cmp)
    events = {(int(a), int(b)) for a, b in re.findall(r"@on_location\(x=(\d+), y=(\d+)", source or "")}
    busy = covered | units | events | set(keep_clear)
    # the playable area: the map less its border (mapextra byte 5, the game's sceneryBorderWidth); a Radiant Dawn
    # map's border can be walkable ground
    border = data.extra.grid_buffer

    def inside(x, y):
        return border <= x < width - border and border <= y < height - border

    def walkable(square):
        x, y = square
        if not inside(x, y):
            return False
        t = types.get(grid[x][y])
        return t is not None and bool(t.move_costs) and t.move_costs[INFANTRY] < 255

    reach = {s for s in start if walkable(s)}
    queue = deque(reach)
    while queue:
        x, y = queue.popleft()
        for n in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if n not in reach and walkable(n):
                reach.add(n)
                queue.append(n)

    def open_ground(square):
        x, y = square
        if not (1 <= x < width - 1 and 1 <= y < height - 1) or not inside(x, y):
            return False
        name = grid[x][y]
        t = types.get(name)
        return (t is not None and name not in STORY_TERRAIN and not t.flag7 and not t.heal and bool(t.move_costs)
                and t.move_costs[INFANTRY] <= 1)

    def corners(square):
        c = map_heights.tile_corners(data, square).get("ground")
        return set(c) if c else {0}

    found = []
    for x in range(1, width - 1):
        for y in range(3, height - 1):
            door = (x, y)
            squares = [(x + i, y - j) for i in (-1, 0, 1) for j in (1, 2)] + [door]
            if any(s in busy or not open_ground(s) for s in squares):
                continue
            heights = set().union(*(corners(s) for s in squares))
            if max(heights) - min(heights) > FLAT or door not in reach:
                continue
            if any(abs(x - sx) + abs(y - sy) < START_GAP for sx, sy in start):
                continue
            found.append(door)
    # spread out: two squares apart at least, then thinned evenly
    spread = []
    for d in found:
        if all(abs(d[0] - e[0]) >= 3 or abs(d[1] - e[1]) >= 3 for e in spread):
            spread.append(d)
    if len(spread) > MOST_SPOTS:
        step = len(spread) / MOST_SPOTS
        spread = [spread[int(i * step)] for i in range(MOST_SPOTS)]
    return spread


# -- the whole set -------------------------------------------------------------------------------------------------

def _chapter_maps(files_dir: Path):
    """(script, battle map) of every story chapter whose battle map can have villages."""
    records = fe8data.read_chapter_data((files_dir / "FE8Data.bin").read_bytes())
    for r in records:
        if not r.script or not re.fullmatch(r"C\d\d", r.script) or not r.map_name:
            continue
        if not (2 <= int(r.script[1:]) <= 30) or r.map_name in NO_VILLAGES:
            continue
        if not (files_dir / "zmap" / r.map_name / "map.cmp").exists():
            continue
        yield r.script, r.map_name


def map_spots(files_dir: Path, map_name: str, scripts: list[str], types: dict | None = None) -> list[tuple[int, int]]:
    """The spots of a Path of Radiance battle map, clear of the events of ``scripts`` (its chapter's, and the
    seize squares the goal variants can add)."""
    from fe_modding.map_randomizer.goals import GOALS
    types = types or {t.name: t for t in fe8data.read_terrain_types((files_dir / "FE8Data.bin").read_bytes())}
    folder = files_dir / "zmap" / map_name
    _e, files = _members((folder / "map.cmp").read_bytes())
    source = ""
    clear = set()
    for script in scripts:
        source += decompile(read_cmb((files_dir / "Scripts" / f"{script}.cmb").read_bytes()), f"{script}.cmb")[0]
        if script in GOALS and GOALS[script].seize is not None:
            clear.add(GOALS[script].seize)
    return spots(files, types, source, (folder / "dispos.cmp").read_bytes(), clear)


def build_all(files_dir: Path, out_dir: Path) -> dict[str, list[tuple[int, int]]]:
    """Write ``zmap/r<nn>_v/`` and ``Scripts/rnd/<script>_vil.cmb`` for every chapter map that can have villages;
    returns each map's spots."""
    from fe_modding.map_randomizer.props import folder_name
    types = {t.name: t for t in fe8data.read_terrain_types((files_dir / "FE8Data.bin").read_bytes())}
    out = {}
    for script, map_name in _chapter_maps(files_dir):
        found = map_spots(files_dir, map_name, [script], types)
        if not found and map_name != STEFAN_MAP:  # (Stefan's map has his marker parked)
            continue
        if found:
            out[map_name] = found
        folder = files_dir / "zmap" / map_name
        target = out_dir / "zmap" / folder_name(map_name, "v")
        target.mkdir(parents=True, exist_ok=True)
        (target / "map.cmp").write_bytes(with_kits(files_dir, map_name, (folder / "map.cmp").read_bytes()))
        (target / "dispos.cmp").write_bytes((folder / "dispos.cmp").read_bytes())
        path = out_dir / "Scripts" / "rnd" / f"{script}_vil.cmb"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(village_script((files_dir / "Scripts" / f"{script}.cmb").read_bytes(), script))
    return out


def cpp_rows(found: dict[str, list[tuple[int, int]]]) -> str:
    return "".join(f'    {{"{m}", {x}, {y}}},\n' for m, squares in sorted(found.items()) for x, y in squares)


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__)
        return 2
    print(cpp_rows(build_all(Path(argv[0]), Path(argv[1]))), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
