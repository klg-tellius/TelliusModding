"""Chest and ballista layouts of Path of Radiance's battle maps, for the FE9 PC Port's map randomizer.

Each story battle map with chests or ballistae gets ``LAYOUTS`` other layouts, ``zmap/r<nn>_<k>/`` (for ``bmap<nn>``)
(``map.cmp`` with the props moved, ``dispos.cmp`` as the map's own): every chest and ballista moved up to
``RADIUS`` squares, onto flat open ground nobody starts on, that no event uses and no other prop is on. A prop
that finds no such square stays. With Map Objects on, the port loads one of them by the seed in place of the
map's folder and moves the script's chest events and ``SetShooter`` squares with it (port/replace/
map_randomizer.cpp holds the moves, this module's ``cpp_rows`` output).

A prop is moved whole: the models on its squares (``treasure_01``; a ballista's ``shooter``/``sling`` model and
the ``plinth`` its user stands on, two squares) and the squares' terrain, which trades places with the
terrain where it goes.

    python -m fe_modding.map_randomizer.props FILES_DIR OUT_DIR

writes the layouts under OUT_DIR (laid out as the disc's files/) and prints the port's table.
"""
from __future__ import annotations

import random
import re
import sys
from dataclasses import dataclass
from pathlib import Path

from fe_modding import map_heights, map_props
from fe_modding.formats import dispo, fe8data, lz10, map_file, pak
from fe_modding.formats.cmb import decompile, read_cmb

LAYOUTS = 3
RADIUS = 4
INFANTRY = 1  # movement type (fe8data.MOVEMENT_TYPE_NAMES)
#: Models that belong to a prop and move with it.
PROP_MODELS = ("treasure", "shooter", "sling", "plinth")
#: Terrain a prop never goes on (besides impassable, object and healing terrain).
STORY_TERRAIN = {"宝箱", "扉", "民家", "村", "門", "城門", "玉座", "制圧", "到達", "アーチ", "投石器", "台座", "砦",
                 "階段", "橋", "出口"}
#: The chapters whose battle map (bmapNN) can change: the story chapters but the Prologue, Chapter 1 and the duel.
CHAPTERS = [n for n in range(2, 32) if n != 29]


@dataclass(frozen=True)
class Move:
    map: str
    layout: int  # 1..LAYOUTS
    x: int  # an event square (a chest's, a ballista's SetShooter square) ...
    y: int
    new_x: int  # ... and where it goes
    new_y: int


def _script_squares(source: str):
    chests = {(int(x), int(y)) for x, y in re.findall(r'@on_location\(x=(\d+), y=(\d+), action="chest"', source)}
    shooters = {(int(x), int(y)) for x, y in re.findall(r"SetShooter\((\d+), (\d+),", source)}
    events = {(int(x), int(y)) for x, y in re.findall(r"@on_location\(x=(\d+), y=(\d+),", source)}
    return chests, shooters, events


def _unit_squares(dispos_cmp: bytes) -> set[tuple[int, int]]:
    contents = {e.name: pak.read_pak_file_content(raw, e) for raw in [lz10.decompress(dispos_cmp)]
                for e in pak.read_pak_entries(raw)}
    out = set()
    for data in contents.values():
        for section in dispo.read_dispo_bytes(data):
            for unit in section.units:
                f = {dispo.field_name(fl.index): fl.value for fl in unit.fields if dispo.field_name(fl.index)}
                out.add((f["pos_x"], f["pos_y"]))
                out.add((f["pos2_x"], f["pos2_y"]))
    return out


class _Map:
    def __init__(self, files: dict, terrain_types: dict):
        self.files = files
        self.data = map_file.read_map_bytes(files["map.bin"])
        self.grid = map_file.terrain_grid(files["map.bin"])
        self.width, self.height = len(self.grid), len(self.grid[0])
        self.types = terrain_types
        names = [d.filename for d in self.data.build_desc]
        self.inst_names = [names[i.desc_index] for i in self.data.build_inst]
        self.taken = {(i.x, i.y) for i in self.data.build_inst}

    def props_at(self, square) -> list[int]:
        return [k for k, inst in enumerate(self.data.build_inst)
                if (inst.x, inst.y) == square and self.inst_names[k].startswith(PROP_MODELS)]

    def open_ground(self, square) -> bool:
        x, y = square
        if not (1 <= x < self.width - 1 and 1 <= y < self.height - 1):
            return False
        name = self.grid[x][y]
        t = self.types.get(name)
        if t is None or name in STORY_TERRAIN or t.flag7 or t.heal or not t.move_costs:
            return False
        if t.move_costs[INFANTRY] >= 255:
            return False
        corners = map_heights.tile_corners(self.data, square).get("ground")
        return corners is None or len(set(corners)) == 1


def _prop_groups(m: _Map, chests, shooters):
    """Each prop as (its event square, every square it covers)."""
    groups = []
    for square in sorted(chests):
        if m.props_at(square):
            groups.append((square, [square]))
    for square in sorted(shooters):
        x, y = square
        model = next(((x + dx, y + dy) for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))
                      if any(m.inst_names[k].startswith(("shooter", "sling")) for k in m.props_at((x + dx, y + dy)))),
                     None)
        if model is not None:
            groups.append((square, [square, model]))
    return groups


def layout(files: dict, terrain_types: dict, source: str, units: set, seed: str) -> tuple[dict, list[tuple]]:
    """``files`` (the map.cmp's members) with the props moved, and the moves ``(x, y, new_x, new_y)`` of the
    event squares."""
    m = _Map(files, terrain_types)
    chests, shooters, events = _script_squares(source)
    rng = random.Random(seed)
    busy = set(units) | events | {sq for _e, squares in _prop_groups(m, chests, shooters) for sq in squares}
    moves, terrain = [], {}
    for event, squares in _prop_groups(m, chests, shooters):
        candidates = []
        for dx in range(-RADIUS, RADIUS + 1):
            for dy in range(-RADIUS, RADIUS + 1):
                if (dx, dy) == (0, 0) or abs(dx) + abs(dy) > RADIUS:
                    continue
                targets = [(x + dx, y + dy) for x, y in squares]
                if all(t not in busy and t not in m.taken and m.open_ground(t) for t in targets):
                    candidates.append((dx, dy))
        if not candidates:
            continue
        dx, dy = rng.choice(candidates)
        for x, y in squares:
            for k in m.props_at((x, y)):
                map_props.move_instance(files, k, x + dx, y + dy)
            terrain[(x + dx, y + dy)] = m.grid[x][y]
            terrain.setdefault((x, y), m.grid[x + dx][y + dy])
            busy.add((x + dx, y + dy))
        moves.append((event[0], event[1], event[0] + dx, event[1] + dy))
    if terrain:
        files["map.bin"] = map_file.set_tile_terrains(files["map.bin"], terrain)
    return files, moves


def folder_name(name: str, suffix) -> str:
    """The folder of a layout of map ``bmap<nn>``: ``r<nn>_<suffix>``. Short: the game's loader builds
    folder + member name in 41 bytes (``residentSlotClaim``), and the longest member name is 27 characters."""
    return f"r{name[4:]}_{suffix}"


def build_all(files_dir: Path, out_dir: Path) -> list[Move]:
    types = {t.name: t for t in fe8data.read_terrain_types((files_dir / "FE8Data.bin").read_bytes())}
    out = []
    for n in CHAPTERS:
        name = f"bmap{n:02d}"
        folder = files_dir / "zmap" / name
        source, _ = decompile(read_cmb((files_dir / "Scripts" / f"C{n:02d}.cmb").read_bytes()))
        raw = lz10.decompress((folder / "map.cmp").read_bytes())
        entries = pak.read_pak_entries(raw)
        dispos_cmp = (folder / "dispos.cmp").read_bytes()
        units = _unit_squares(dispos_cmp)
        for k in range(1, LAYOUTS + 1):
            files = {e.name: pak.read_pak_file_content(raw, e) for e in entries}
            files, moves = layout(files, types, source, units, f"{name}/{k}")
            if not moves:
                break
            target = out_dir / "zmap" / folder_name(name, k)
            target.mkdir(parents=True, exist_ok=True)
            packed = pak.pack_pak([(e.name, files[e.name]) for e in entries], [e.reserved for e in entries])
            (target / "map.cmp").write_bytes(lz10.compress(packed))
            (target / "dispos.cmp").write_bytes(dispos_cmp)
            out += [Move(name, k, *mv) for mv in moves]
    return out


def cpp_rows(moves: list[Move]) -> str:
    return "".join(f'    {{"{m.map}", {m.layout}, {m.x}, {m.y}, {m.new_x}, {m.new_y}}},\n' for m in moves)


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__)
        return 2
    print(cpp_rows(build_all(Path(argv[0]), Path(argv[1]))), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
