"""Seize flags for the FE9 PC Port map randomizer's battle goals.

A vanilla seize chapter shows its seize square with a flat flag piece, ``ascendancy_01``, a build instance on
that square (arrive, defend and escape chapters have ``attainment_01``, ``defense_01`` and ``secession_01``).
A chapter that gets a seize goal from the randomizer has none, so for each chapter of ``goals.GOALS`` that can
get one, this writes the map with ``ascendancy_01`` (copied from Chapter 1's map, ``bmap02``) on the seize
square:

* ``zmap/r<nn>_s/`` (for ``bmap<nn>``) from the map's own folder;
* ``zmap/r<nn>_<k>s/`` from each chest and ballista layout ``zmap/r<nn>_<k>/`` already in OUT_DIR
  (``fe_modding.map_randomizer.props``' output: run it first).

A chapter whose own flag is already on the seize square (Chapter 20's arrive square) has that flag turned into
a seize flag. With battle goals on, the port loads the ``s`` folder when the seed gives the chapter its seize
goal.

A defend, arrive or escape goal's square is chosen by the port once the battle starts, so those flags
(``defense_01``, ``attainment_01``, ``secession_01``) are parked on square ``PARK`` of ``zmap/r<nn>_g/`` (the
chapter's map with the flags of the goals it can get) and of every borrowed map (:func:`with_goal_flags`); the port
hides them when the map is built and moves the chosen goal's onto its square (port/replace/map_randomizer.cpp
placeGoalFlag). (A vanilla seize or arrive chapter given another goal hides its flag in the goal's script:
``goals.hide_marker``.)

    python -m fe_modding.map_randomizer.markers FILES_DIR OUT_DIR
"""
from __future__ import annotations

import sys
from pathlib import Path

from fe_modding import map_props
from fe_modding.formats import lz10, map_file, pak
from fe_modding.map_randomizer import villages
from fe_modding.map_randomizer.goals import GOALS
from fe_modding.map_randomizer.props import folder_name

DONOR_MAP = "bmap02"
SEIZE_FLAG = "ascendancy_01"
# the goal flags of the vanilla maps (each is hideable: mapbuilddesc flag 0x80000)
GOAL_FLAGS = ("ascendancy_", "attainment_", "defense_", "secession_")
#: Each goal's flag and the map it is copied from: Path of Radiance's, and Radiant Dawn's own for a converted
#: Radiant Dawn map (from the donor's conversion; the patches list the donors as sources, so no game data ships)
FLAG_OF = {"seize": ("bmap02", SEIZE_FLAG), "defend": ("bmap06", "defense_01"), "arrive": ("bmap06_2", "attainment_01"),
           "escape": ("bmap07", "secession_01")}
RD_FLAG_OF = {"seize": ("bmap0108", "setu01"), "defend": ("bmap0106", "buei01"), "arrive": ("bmap0103", "tttu01"),
              "escape": ("bmap0102", "rdtu01")}
ALL_GOALS = ("seize", "defend", "arrive", "escape")
#: Where the flags the port moves wait (hidden)
PARK = (0, 0)


def _read(path: Path) -> tuple[list[pak.PakEntry], dict[str, bytes]]:
    raw = lz10.decompress(path.read_bytes())
    entries = pak.read_pak_entries(raw)
    return entries, {e.name: pak.read_pak_file_content(raw, e) for e in entries}


def flags_at(files: dict[str, bytes], square: tuple[int, int]) -> list[int]:
    """The instances of goal flags on ``square``."""
    data = map_file.read_map_bytes(files["map.bin"])
    return [k for k, inst in enumerate(data.build_inst)
            if (inst.x, inst.y) == square and data.build_desc[inst.desc_index].filename.startswith(GOAL_FLAGS)]


def add_seize_flag(entries: list[pak.PakEntry], files: dict[str, bytes], donor: dict[str, bytes],
                   square: tuple[int, int]) -> None:
    """Put a seize flag on ``square``: the map's own flag there becomes one, or a new one is placed."""
    data = map_file.read_map_bytes(files["map.bin"])
    if not any(o.filename == SEIZE_FLAG for o in data.build_desc):
        map_props.copy_prop(donor, SEIZE_FLAG, entries, files)
        data = map_file.read_map_bytes(files["map.bin"])
    index = next(i for i, o in enumerate(data.build_desc) if o.filename == SEIZE_FLAG)
    own = flags_at(files, square)
    if own:
        map_props.set_instance_object(files, own[0], index)
    else:
        map_props.place_prop(files, SEIZE_FLAG, *square)


_donors: dict = {}


def por_donors(files_dir: Path) -> dict[str, tuple[dict[str, bytes], str]]:
    """Each goal's flag and the unpacked Path of Radiance map it comes from."""
    key = ("por", str(files_dir))
    if key not in _donors:
        _donors[key] = {g: (_read(files_dir / "zmap" / m / "map.cmp")[1], flag) for g, (m, flag) in FLAG_OF.items()}
    return _donors[key]


def rd_donors(rd_files: Path) -> dict[str, tuple[dict[str, bytes], str]]:
    """Each goal's Radiant Dawn flag and its map's conversion (unpacked)."""
    from fe_modding.map_randomizer import rd_maps
    key = ("rd", str(rd_files))
    if key not in _donors:
        out = {}
        for g, (m, flag) in RD_FLAG_OF.items():
            cmp_ = rd_maps.convert_map((rd_files / "zmap" / m / "map.cmp").read_bytes(), m, rd_maps.rd_name(m))
            raw = lz10.decompress(cmp_)
            out[g] = ({e.name: pak.read_pak_file_content(raw, e) for e in pak.read_pak_entries(raw)}, flag)
        _donors[key] = out
    return _donors[key]


def add_parked_flags(entries: list[pak.PakEntry], files: dict[str, bytes], donors, goal_kinds) -> None:
    """Park the flag of each goal of ``goal_kinds`` on ``PARK`` (its model copied from ``donors`` when the map has
    none)."""
    for goal in goal_kinds:
        donor, flag = donors[goal]
        data = map_file.read_map_bytes(files["map.bin"])
        if not any(o.filename == flag for o in data.build_desc):
            map_props.copy_prop(donor, flag, entries, files)
        map_props.place_prop(files, flag, *PARK)


def with_goal_flags(map_cmp: bytes, donors, goal_kinds=ALL_GOALS) -> bytes:
    """A borrowed map's ``map.cmp`` with every goal's flag parked on it (``donors``: :func:`por_donors` or
    :func:`rd_donors`)."""
    raw = lz10.decompress(map_cmp)
    entries = pak.read_pak_entries(raw)
    files = {e.name: pak.read_pak_file_content(raw, e) for e in entries}
    add_parked_flags(entries, files, donors, goal_kinds)
    return lz10.compress(pak.pack_pak([(e.name, files[e.name]) for e in entries], [e.reserved for e in entries]))


def chapters() -> list:
    """The chapters that can get a seize goal and have no seize flag on its square."""
    return [g for g in GOALS.values() if "seize" in g.goals]


def _write(target: Path, entries: list[pak.PakEntry], files: dict[str, bytes], dispos: bytes) -> None:
    target.mkdir(parents=True, exist_ok=True)
    packed = pak.pack_pak([(e.name, files[e.name]) for e in entries], [e.reserved for e in entries])
    (target / "map.cmp").write_bytes(lz10.compress(packed))
    (target / "dispos.cmp").write_bytes(dispos)


def build_all(files_dir: Path, out_dir: Path) -> list[str]:
    """Write the seize-flag maps under ``out_dir``; returns their folders (``zmap/r<nn>_...``)."""
    _e, donor = _read(files_dir / "zmap" / DONOR_MAP / "map.cmp")
    written = []
    for chapter in chapters():
        name = "bmap" + chapter.script[1:]
        sources = [("", files_dir / "zmap" / name)]
        sources += sorted((folder.name.rsplit("_", 1)[1], folder)
                          for folder in (out_dir / "zmap").glob(folder_name(name, "[0-9]")) if (folder / "map.cmp").exists())
        for layout, folder in sources:
            entries, files = _read(folder / "map.cmp")
            add_seize_flag(entries, files, donor, chapter.seize)
            villages.add_kits(files_dir, name, entries, files)
            rel = f"zmap/{folder_name(name, layout + 's')}"
            _write(out_dir / rel, entries, files, (folder / "dispos.cmp").read_bytes())
            written.append(rel)
    # the flags of the goals whose square the port chooses
    for chapter in GOALS.values():
        kinds = [g for g in ("defend", "arrive", "escape") if g in chapter.goals]
        if not kinds:
            continue
        name = "bmap" + chapter.script[1:]
        entries, files = _read(files_dir / "zmap" / name / "map.cmp")
        add_parked_flags(entries, files, por_donors(files_dir), kinds)
        villages.add_kits(files_dir, name, entries, files)
        rel = f"zmap/{folder_name(name, 'g')}"
        _write(out_dir / rel, entries, files, (files_dir / "zmap" / name / "dispos.cmp").read_bytes())
        written.append(rel)
    return written


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__)
        return 2
    for rel in build_all(Path(argv[0]), Path(argv[1])):
        print(rel)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
