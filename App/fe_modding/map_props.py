"""Props on a chapter map: export, import, replace and place.

A prop is a static model in ``zmap/<map>/map.cmp`` (``<name>.gs`` with a
one-bone ``<name>.g``, textures in the shared ``texpack.tpl``) described by
one ``mapbuilddesc`` record and placed by ``mapbuildinst`` records.

- Model coordinates: one tile is 5 units; the placed tile's corner is the
  origin and the model turns around the tile centre ``(2.5, 2.5)``.
- ``mapbuilddesc`` holds the model's bounding box: ``offset`` its minimum
  corner, ``size`` its maximum corner.
- ``mapbuildinst`` holds the tile, an angle byte (``degrees = 360 - angle *
  360 / 256``), the tiles the object covers after rotation, and a height
  float (``pos_y = -5 * height``); :func:`place_prop` sets the height to the
  surface units stand on at the tile (its ground panel layer: the terrain,
  or a ship's or bridge's deck), as vanilla props sit.

A prop does not change what its tiles are for movement: the tiles' terrain
types (``map_file.set_tile_terrains``) do. Door models are the exception:
a closed door's tiles take their roof-layer terrain, so placing, moving,
turning, swapping or removing an instance keeps 扉 in the roof layer under
every door (``map_file.sync_door_terrain``).
"""

from __future__ import annotations

import io
import json
import struct
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np

from . import map_heights, water_kit
from .formats import animation, gltf_export, gltf_import, gs_file, lz10, map_file, model, pak, skeleton, tpl
from .game_files import as_path

#: Material names the map loader gives projected-texture callbacks.
CALLBACK_MATERIALS = frozenset(
    {"map_base", "map_wall", "map_water", "kbground", "kbground0", "kbground1", "kbground2", "kbground3", "kbwater"}
)
TEXTURE_SIZE = 512


def read_map_container(path: Path) -> tuple[list[pak.PakEntry], dict[str, bytes]]:
    """A chapter's ``map.cmp`` (LZ10 around a pack) as entries and files."""
    raw = lz10.decompress(Path(path).read_bytes())
    entries = pak.read_pak_entries(raw)
    return entries, {e.name: pak.read_pak_file_content(raw, e) for e in entries}


def texpack_name(files: dict[str, bytes]) -> str:
    name = next((n for n in files if n.lower() == "texpack.tpl"), None)
    if name is None:
        raise gltf_import.GltfImportError("This map has no texpack.tpl.")
    return name


def used_texture_ids(files: dict[str, bytes], skip: set[str] = frozenset()) -> set[int]:
    """Texture ids used by every model in the pack except ``skip`` names."""
    return {
        t.tex_id
        for n, d in files.items()
        if n.lower().endswith(".gs") and n not in skip
        for m in gs_file.read_gs(d).materials
        for t in m.textures
    }


def compact_texpack(files: dict[str, bytes]) -> tuple[int, int]:
    """Drop every ``texpack.tpl`` image no model of the pack uses and
    renumber the texture ids of every model to match; the kept images keep
    their order and bytes. Returns ``(images removed, bytes saved)``."""
    name = texpack_name(files)
    count = len(tpl.read_tpl_image_info(io.BytesIO(files[name])))
    used = used_texture_ids(files)
    keep = [i for i in range(count) if i in used]
    if len(keep) == count:
        return 0, 0
    before = len(files[name])
    files[name] = tpl.select_images(files[name], keep)
    mapping = {old: new for new, old in enumerate(keep) if old != new}
    for file_name in [n for n in files if n.lower().endswith(".gs")]:
        files[file_name] = gs_file.remap_texture_ids(files[file_name], mapping)
    return count - len(keep), before - len(files[name])


def _place_images(files: dict[str, bytes], gs: gs_file.GsFile, images: list, base: int) -> None:
    """Put a build's images into ``texpack.tpl`` and point ``gs`` at them:
    an image identical to one already there (a re-imported export) reuses
    it, the others are appended. The build numbered them from ``base``."""
    name = texpack_name(files)
    existing = tpl.read_tpl_images(io.BytesIO(files[name]))
    pixels = [(e.size, e.convert("RGBA").tobytes()) for e in existing]
    ids: dict[int, int] = {}
    new = []
    for k, image in enumerate(images):
        key = (image.size, image.convert("RGBA").tobytes())
        if key in pixels:
            ids[base + k] = pixels.index(key)
        else:
            new.append(k)
    if new:
        added = [(*gltf_import.texture_for_tpl(images[k], TEXTURE_SIZE), tpl.WRAP_REPEAT) for k in new]
        files[name], first = tpl.append_images(files[name], added, tpl.typical_mip_count(files[name]))
        ids.update({base + k: first + j for j, k in enumerate(new)})
    for material in gs.materials:
        material.textures = [replace(t, tex_id=ids.get(t.tex_id, t.tex_id)) for t in material.textures]


def prop_names(files: dict[str, bytes], data: map_file.MapData) -> list[str]:
    """Placeable objects that have a model: every non-terrain object's name."""
    return [o.filename for o in data.build_desc if not map_file.is_base_terrain_object(o, files) and f"{o.filename}.gs" in files]


#: ``mapbuilddesc`` flag byte c bit 1: ``load_map_data`` loads ``<name>.ga``
#: onto the object's actor (``gactor_update_map_sprite_resource``) when set.
FLAG_C_ANIMATED = 0x02


def export_prop_glb(files: dict[str, bytes], name: str) -> bytes:
    """A prop's model as ``.glb`` in its own coordinates, with the first
    texture of each material; an animated prop (a ``.ga`` with bone tracks)
    comes with its skeleton and animation."""
    gs_model = model.read_model_bytes(files[f"{name}.gs"])
    used = {m.textures[0].tex_id for m in gs_model.materials if m.textures}
    images = tpl.read_tpl_images(io.BytesIO(files[texpack_name(files)]))
    textures = {i: image for i, image in enumerate(images) if i in used}
    bones, animations = [], []
    ga = files.get(f"{name}.ga")
    if ga is not None and f"{name}.g" in files:
        anim = animation.read_animation_bytes(ga)
        if anim.curves:
            bones = skeleton.read_skeleton(io.BytesIO(files[f"{name}.g"]))
            animations = [(name, anim)]
    return gltf_export.export_glb([(name, gs_model)], bones, textures, animations)


def _animated_build(gltf_data: bytes, name: str, base_dir: Path | None, loop: bool, index_step: int = 1):
    """``(build, .g bytes, .ga bytes, warnings)`` for a skinned, animated
    glTF: a new skeleton in the map-model convention vanilla animated props
    use (``none`` root, pivot bones, multi-matrix shapes), the mesh weighted
    to it and the glTF's first animation, looping when ``loop``."""
    new_skeleton, warnings = gltf_import.build_skeleton(gltf_data, base_dir, index_step=index_step)
    g_bytes = skeleton.write_skeleton_file(new_skeleton)
    names = gltf_import.list_animations(gltf_data, base_dir)
    ga, anim_warnings = gltf_import.import_animation(gltf_data, g_bytes, animation_name=names[0], base_dir=base_dir)
    warnings += anim_warnings
    if len(names) > 1:
        warnings.append(f"The glTF has {len(names)} animations; the prop plays the first, {names[0]}.")
    anim = animation.read_animation_bytes(ga)
    words = list(anim.header.words)
    if loop:
        words[4], words[5] = 1, 0  # loop flag, loop start frame
    anim = animation.GaAnimation(animation.GaHeader(tuple(words)), anim.groups, anim.curves, anim.events, anim.footer)
    ga = animation.write_animation(anim)
    build = gltf_import.import_skinned_build(gltf_data, g_bytes, base_dir=base_dir, name=name, animations=(anim,))
    warnings.append(
        f"Animated prop: {len(new_skeleton.bones)} bones, {names[0]} over {words[6]} frames"
        + (", looping." if loop else ", played once.")
    )
    return build, g_bytes, ga, warnings + list(build.warnings)


def _one_bone_skeleton(files: dict[str, bytes], data: map_file.MapData) -> bytes:
    """A prop skeleton to copy: vanilla props use one identity bone."""
    for o in data.build_desc:
        g = files.get(f"{o.filename}.g")
        if g is not None and not map_file.is_base_terrain_object(o, files):
            return g
    for o in data.build_desc:
        g = files.get(f"{o.filename}.g")
        if g is not None:
            return g
    raise gltf_import.GltfImportError("No model skeleton in this map to copy.")


def import_prop(
    entries: list[pak.PakEntry],
    files: dict[str, bytes],
    gltf_data: bytes,
    name: str,
    base_dir: Path | None = None,
    loop: bool = True,
    scale_tiles: float | None = None,
) -> list[str]:
    """Add the glTF as prop ``name``, or replace prop ``name``'s model when
    it exists. Updates ``entries``/``files`` (the unpacked ``map.cmp``) in
    place and returns warnings.

    A glTF with a skin and an animation becomes an animated prop: its own
    skeleton, the mesh weighted to it, the first animation as ``<name>.ga``
    (looping unless ``loop`` is False) and flag c bit 1 set so the map
    loader plays it. A static glTF over an animated prop drops the ``.ga``
    and the bit."""
    if not name or not all(c.isalnum() or c == "_" for c in name) or not name.isascii():
        raise gltf_import.GltfImportError(f"A prop name is ASCII letters, digits or _ (got {name!r}).")
    data = map_file.read_map_bytes(files["map.bin"])
    existing = next((o for o in data.build_desc if o.filename == name), None)
    if existing is not None and map_file.is_base_terrain_object(existing, files):
        raise gltf_import.GltfImportError(f"{name} is the map's terrain; use the terrain import.")

    scene = gltf_import.read_gltf(gltf_data, base_dir)
    warnings = list()
    for material in scene.materials:
        if material.name in CALLBACK_MATERIALS:
            warnings.append(f"Material {material.name} renamed {material.name}_mesh.")
            material.name += "_mesh"
    animated = _has_skin_and_animation(gltf_data, base_dir)
    if scale_tiles is not None and scale_tiles <= 0:
        raise gltf_import.GltfImportError("The prop size must be greater than zero tiles.")
    if animated and scale_tiles is not None:
        raise gltf_import.GltfImportError("Tile-size scaling is currently available for static props only.")
    ga_bytes = None
    if animated:
        # the map's own skeletons say how this game numbers bones (16 per bone on Radiant Dawn)
        step = (skeleton.RD_INDEX_STEP if data.layout.game == "fe10" else 1)
        build, skeleton_bytes, ga_bytes, more = _animated_build(gltf_data, name, base_dir, loop, step)
        warnings += more
        for material in build.gs.materials:
            if material.name in CALLBACK_MATERIALS:
                material.name += "_mesh"
        _place_images(files, build.gs, build.images, 0)
    else:
        if scale_tiles is not None:
            points = [p for triangles in scene.triangles.values() for triangle in triangles
                      for p in triangle.positions]
            span = max(max(p[0] for p in points) - min(p[0] for p in points),
                       max(p[2] for p in points) - min(p[2] for p in points)) if points else 0.0
            if span <= 0:
                raise gltf_import.GltfImportError("The prop has no horizontal size to scale.")
            factor = scale_tiles * map_file.TILE_UNITS / span
            for triangles in scene.triangles.values():
                for triangle in triangles:
                    triangle.positions = tuple(tuple(value * factor for value in point)
                                               for point in triangle.positions)
            warnings.append(f"Scaled the prop's widest side to {scale_tiles:g} tiles.")
        base = len(tpl.read_tpl_image_info(io.BytesIO(files[texpack_name(files)])))
        build = gltf_import.build_static_gs(scene, bone=0, name=name, tex_id_base=base)
        warnings += build.warnings
        _place_images(files, build.gs, build.images, base)
        was_animated = existing is not None and existing.flag_bits_c & FLAG_C_ANIMATED
        skeleton_bytes = (files.get(f"{name}.g") if not was_animated else None) or _one_bone_skeleton(files, data)
        if f"{name}.ga" in files:
            del files[f"{name}.ga"]
            entries[:] = [e for e in entries if e.name != f"{name}.ga"]
    written = [(f"{name}.gs", gs_file.write_gs(build.gs)), (f"{name}.g", skeleton_bytes)]
    if ga_bytes is not None:
        written.append((f"{name}.ga", ga_bytes))
    for file_name, content in written:
        if file_name not in files:
            entries.append(pak.PakEntry(file_name, 0, 0))
        files[file_name] = content
    # The replaced model's images, if no other model uses them, go.
    compact_texpack(files)

    lo, hi = build.gs.bbox_min, build.gs.bbox_max
    bounds = {"offset_x": lo[0], "offset_y": lo[1], "offset_z": lo[2], "size_x": hi[0], "size_y": hi[1], "size_z": hi[2]}
    map_bin = files["map.bin"]
    flag_c = 1 | (FLAG_C_ANIMATED if animated else 0)
    if existing is None:
        obj = map_file.MapObject(**bounds, flag_bits_a=0, flag_bits_b=0, flag_bits_c=flag_c, effect_type=0, filename=name)
        map_bin, _index = map_file.add_build_object(map_bin, obj)
    else:
        for field_name, value in bounds.items():
            map_bin = map_file.patch_object_field(map_bin, existing, field_name, float(value))
        new_c = (existing.flag_bits_c & ~FLAG_C_ANIMATED) | (FLAG_C_ANIMATED if animated else 0)
        if new_c != existing.flag_bits_c:
            map_bin = map_file.patch_object_field(map_bin, existing, "flag_bits_c", new_c)
        updated = map_file.read_map_bytes(map_bin)
        desc_index = next(i for i, obj in enumerate(updated.build_desc) if obj.filename == name)
        new_obj = updated.build_desc[desc_index]
        if map_file.footprint_tiles(existing) != map_file.footprint_tiles(new_obj):
            records = map_file.instance_records(map_bin)
            for i, inst in enumerate(updated.build_inst):
                if inst.desc_index == desc_index:
                    records[i] = map_file.instance_record(
                        new_obj, desc_index, inst.x, inst.y, inst.angle, inst.height()
                    )
            map_bin = map_file.set_build_instances(map_bin, records)
    files["map.bin"] = map_bin
    if max(hi[0] - lo[0], hi[2] - lo[2]) > 60:
        warnings.append("The prop is wider than 12 tiles; props are modelled at 5 units per tile.")
    return warnings


def _has_skin_and_animation(gltf_data: bytes, base_dir: Path | None) -> bool:
    try:
        return bool(gltf_import.list_animations(gltf_data, base_dir)) and _gltf_has_skin(gltf_data)
    except gltf_import.GltfImportError:
        return False


def _gltf_has_skin(gltf_data: bytes) -> bool:
    if gltf_data[:4] == b"glTF":
        length = struct.unpack_from("<I", gltf_data, 12)[0]
        doc = json.loads(gltf_data[20 : 20 + length])
    else:
        doc = json.loads(gltf_data)
    return bool(doc.get("skins"))


def terrain_triangles(files: dict[str, bytes], data: map_file.MapData) -> np.ndarray:
    """The land terrain's triangles, for placing props on its surface."""
    for o in data.build_desc:
        if map_file.is_base_terrain_object(o, files) and "water" not in o.filename.lower() and f"{o.filename}.gs" in files:
            m = model.read_model_bytes(files[f"{o.filename}.gs"])
            tris = [
                [v.position for v in (s[k], s[k + 1], s[k + 2])]
                for chunk in m.chunks
                for s in chunk.strips
                for k in range(len(s) - 2)
            ]
            return np.array(tris, dtype=float).reshape(-1, 3, 3)
    return np.zeros((0, 3, 3))


def tile_heights(files: dict[str, bytes], data: map_file.MapData, tiles) -> list[float]:
    """The instance height value (``pos_y = -5 * height``) of the terrain
    surface at the centre of each tile ``(x, y)``; 0 off the terrain."""
    terrain = next((o.filename for o in data.build_desc if map_file.is_base_terrain_object(o, files) and "water" not in o.filename.lower()), "")
    ox, oy = map_heights.terrain_origin(data, terrain)
    centres = [(map_heights.TILE_SIZE * (x - ox) + 2.5, map_heights.TILE_SIZE * (y - oy) + 2.5) for x, y in tiles]
    surfaces = map_heights.surface_heights(terrain_triangles(files, data), centres)
    return [0.0 if np.isnan(s) else -s / map_heights.TILE_SIZE for s in surfaces]


def standing_heights(files: dict[str, bytes], data: map_file.MapData, tiles) -> list[float]:
    """The instance height value of the surface units stand on at each tile ``(x, y)``: the
    middle of the tile's ground panel layer (``uniquepanelBase``), which is the terrain or the
    deck of a ship or bridge over it and is what tile height edits change; the terrain mesh
    (:func:`tile_heights`) where the map has no ground layer for the tile. On a ship the mesh
    under the tile is the sea floor, so a prop put there by mesh height ends up under the deck
    (bmap13's ship: ground layer and deck both at 16.1, mesh -6 to -14)."""
    tiles = list(tiles)
    mesh = tile_heights(files, data, tiles)
    out = []
    for tile, fallback in zip(tiles, mesh):
        corners = map_heights.tile_corners(data, tile).get("ground")
        if corners is None:
            out.append(fallback)
        else:
            surface = sum(corners) / 4 / map_heights.ELEVATION_PER_UNIT
            out.append(-surface / map_heights.TILE_SIZE)
    return out


def sync_doors(files: dict[str, bytes], before: bytes | None = None,
               index_map: dict[int, int | None] | None = None) -> list[str]:
    """Give every door model's tiles the roof-layer 扉 that makes them block
    movement while closed (``map_file.sync_door_terrain``); returns its warnings.
    On Radiant Dawn every house, door, tent... keeps its own closed terrain where it
    stands: ``before`` is the map.bin before the edit and ``index_map`` each
    instance's index before it (``None`` for a new one)."""
    files["map.bin"], warnings = map_file.sync_door_terrain(files["map.bin"], before, index_map)
    return warnings


def place_prop(files: dict[str, bytes], name: str, x: int, y: int, angle: int = 0) -> int:
    """Add an instance of prop ``name`` on tile ``(x, y)`` (placement
    coordinates, the same as the map's tile grid) on the surface units stand
    on there (:func:`standing_heights`). Returns the new instance's index."""
    data = map_file.read_map_bytes(files["map.bin"])
    index = next((i for i, o in enumerate(data.build_desc) if o.filename == name), None)
    if index is None:
        raise map_file.MapFileError(f"No object {name!r} on this map.")
    (height,) = standing_heights(files, data, [(x, y)])
    before = files["map.bin"]
    records = map_file.instance_records(before)
    records.append(map_file.instance_record(data.build_desc[index], index, x, y, angle, height))
    files["map.bin"] = map_file.set_build_instances(before, records)
    sync_doors(files, before, {i: i for i in range(len(records) - 1)})
    return len(records) - 1


def move_instance(files: dict[str, bytes], index: int, x: int, y: int) -> None:
    """Move instance ``index`` to tile ``(x, y)``. Its covered-tiles
    rectangle moves with it and it keeps its height above the ground (a prop
    raised or sunk on purpose stays so)."""
    data = map_file.read_map_bytes(files["map.bin"])
    inst = data.build_inst[index]
    dx, dy = x - inst.x, y - inst.y
    old_ground, new_ground = standing_heights(files, data, [(inst.x, inst.y), (x, y)])
    height = inst.height() + new_ground - old_ground
    before = files["map.bin"]
    records = map_file.instance_records(before)
    records[index] = struct.pack(
        ">bbBbbbbbf", x, y, inst.angle % 256, inst.desc_index,
        inst.x2 + dx, inst.y2 + dy, inst.end_x2 + dx, inst.end_y2 + dy, height,
    )
    files["map.bin"] = map_file.set_build_instances(before, records)
    sync_doors(files, before)


def rotate_instance(files: dict[str, bytes], index: int, angle: int) -> None:
    """Turn instance ``index`` to ``angle`` (the stored byte: 0, 64, 128,
    192 for quarter turns), recomputing its covered-tiles rectangle."""
    data = map_file.read_map_bytes(files["map.bin"])
    inst = data.build_inst[index]
    before = files["map.bin"]
    records = map_file.instance_records(before)
    records[index] = map_file.instance_record(data.build_desc[inst.desc_index], inst.desc_index, inst.x, inst.y, angle, inst.height())
    files["map.bin"] = map_file.set_build_instances(before, records)
    sync_doors(files, before)


def set_instance_object(files: dict[str, bytes], index: int, desc_index: int) -> None:
    """Select a different object and recompute the instance's tile footprint."""
    data = map_file.read_map_bytes(files["map.bin"])
    inst = data.build_inst[index]
    obj = data.build_desc[desc_index]
    before = files["map.bin"]
    records = map_file.instance_records(before)
    records[index] = map_file.instance_record(obj, desc_index, inst.x, inst.y, inst.angle, inst.height())
    files["map.bin"] = map_file.set_build_instances(before, records)
    sync_doors(files, before)


def remove_instance(files: dict[str, bytes], index: int) -> None:
    before = files["map.bin"]
    records = map_file.instance_records(before)
    del records[index]
    files["map.bin"] = map_file.set_build_instances(before, records)
    sync_doors(files, before, {i: i if i < index else i + 1 for i in range(len(records))})


# -- props of every map --------------------------------------------------------------


@dataclass(frozen=True)
class PropInfo:
    """One prop of one map, for the catalog of every map's props."""

    map_name: str
    path: Path
    name: str
    obj: map_file.MapObject
    instances: int
    animated: bool

    @property
    def footprint(self) -> tuple[int, int]:
        return map_file.footprint_tiles(self.obj)


_catalog_cache: dict[Path, tuple[tuple[int, int], list[PropInfo]]] = {}


def map_paths(disc: Path) -> list[Path]:
    """Every chapter map (``zmap/<map>/map.cmp``) of an extracted disc."""
    return sorted((as_path(disc) / "files" / "zmap").glob("*/map.cmp"))


def map_props_info(path: Path) -> list[PropInfo]:
    """The props of one ``map.cmp``, cached until the file changes."""
    path = as_path(path)
    stat = path.stat()
    stamp = (stat.st_mtime_ns, stat.st_size)
    cached = _catalog_cache.get(path)
    if cached is not None and cached[0] == stamp:
        return cached[1]
    _entries, files = read_map_container(path)
    data = map_file.read_map_bytes(files["map.bin"])
    counts: dict[int, int] = {}
    for inst in data.build_inst:
        counts[inst.desc_index] = counts.get(inst.desc_index, 0) + 1
    names = set(prop_names(files, data))
    props = [
        PropInfo(path.parent.name, path, o.filename, o, counts.get(i, 0), f"{o.filename}.ga" in files and map_file.has_ga_animation(o))
        for i, o in enumerate(data.build_desc)
        if o.filename in names
    ]
    _catalog_cache[path] = (stamp, props)
    return props


def prop_catalog(disc: Path, progress=None) -> list[PropInfo]:
    """Every prop of every map; ``progress(done, total)`` after each map. A
    map that can't be read is skipped."""
    paths = map_paths(disc)
    props: list[PropInfo] = []
    for k, path in enumerate(paths):
        try:
            props += map_props_info(path)
        except Exception:  # noqa: BLE001 - one broken map must not hide the others
            pass
        if progress is not None:
            progress(k + 1, len(paths))
    return props


def _prop_key(files: dict[str, bytes], name: str) -> tuple:
    """What makes a prop what it is, whatever map holds it: its files (the
    model with its texture ids blanked) and the images it uses, in order."""
    gs = files[f"{name}.gs"]
    offsets = gs_file.texture_id_offsets(gs)
    blank = bytearray(gs)
    ids = []
    for offset in offsets:
        ids.append(struct.unpack_from(">H", gs, offset)[0])
        struct.pack_into(">H", blank, offset, 0)
    keys = tpl.image_keys(files[texpack_name(files)])
    images = tuple(keys[i] if i < len(keys) else i for i in ids)
    return bytes(blank), files.get(f"{name}.g"), files.get(f"{name}.ga"), images


def same_prop(source_files: dict[str, bytes], source_name: str, files: dict[str, bytes], name: str) -> bool:
    """Whether prop ``name`` of ``files`` is prop ``source_name`` of
    ``source_files`` (same model, skeleton, animation and images)."""
    if f"{name}.gs" not in files:
        return False
    return _prop_key(source_files, source_name) == _prop_key(files, name)


def free_prop_name(files: dict[str, bytes], data: map_file.MapData, name: str) -> str:
    """``name``, or ``name_2``, ``name_3``... if the map already uses it."""
    used = {o.filename for o in data.build_desc} | {n.rsplit(".", 1)[0] for n in files}
    candidate, k = name, 2
    while candidate in used:
        candidate, k = f"{name}_{k}", k + 1
    return candidate


def copy_prop(
    source_files: dict[str, bytes],
    source_name: str,
    entries: list[pak.PakEntry],
    files: dict[str, bytes],
    name: str | None = None,
) -> str:
    """Copy prop ``source_name`` of another map (its unpacked ``map.cmp``)
    into ``entries``/``files`` as prop ``name`` (default: the same name):
    its model, skeleton and animation, its ``mapbuilddesc`` record (bounds,
    flags, effect type) and the ``texpack.tpl`` images it uses, byte for
    byte (an image the map already has is shared). Returns the name."""
    name = name or source_name
    if not name or not all(c.isalnum() or c == "_" for c in name) or not name.isascii():
        raise map_file.MapFileError(f"A prop name is ASCII letters, digits or _ (got {name!r}).")
    source_data = map_file.read_map_bytes(source_files["map.bin"])
    obj = next((o for o in source_data.build_desc if o.filename == source_name), None)
    if obj is None or f"{source_name}.gs" not in source_files or map_file.is_base_terrain_object(obj, source_files):
        raise map_file.MapFileError(f"{source_name} is not a prop of that map.")
    data = map_file.read_map_bytes(files["map.bin"])
    if any(o.filename == name for o in data.build_desc) or f"{name}.gs" in files:
        raise map_file.MapFileError(f"This map already has an object named {name}.")

    gs = source_files[f"{source_name}.gs"]
    used = sorted({struct.unpack_from(">H", gs, offset)[0] for offset in gs_file.texture_id_offsets(gs)})
    source_tpl = source_files[texpack_name(source_files)]
    source_keys = tpl.image_keys(source_tpl)
    target_name = texpack_name(files)
    target_keys = tpl.image_keys(files[target_name])
    mapping: dict[int, int] = {}
    new: list[int] = []
    for tex_id in used:
        if tex_id >= len(source_keys):
            continue
        if source_keys[tex_id] in target_keys:
            mapping[tex_id] = target_keys.index(source_keys[tex_id])
        else:
            new.append(tex_id)
    if new:
        files[target_name], first = tpl.copy_images(files[target_name], source_tpl, new)
        mapping.update({tex_id: first + k for k, tex_id in enumerate(new)})

    written = {f"{name}.gs": gs_file.remap_texture_ids(gs, mapping)}
    for ext in ("g", "ga"):
        if f"{source_name}.{ext}" in source_files:
            written[f"{name}.{ext}"] = source_files[f"{source_name}.{ext}"]
    for file_name, content in written.items():
        if file_name not in files:
            entries.append(pak.PakEntry(file_name, 0, 0))
        files[file_name] = content
    files["map.bin"], _index = map_file.add_build_object(files["map.bin"], replace(obj, filename=name))
    return name


# -- water ---------------------------------------------------------------------------

#: Map flag (``mapextra`` tail word, map state ``+0x64``) that installs the
#: ``map_water`` multi-pass callback (``setup_map_texture_material_callbacks``);
#: set on every vanilla map with water and on none without.
MAP_FLAG_WATER = 0x20
#: A water object's ``mapbuilddesc`` flags and type byte on every vanilla map.
WATER_FLAGS = (0xC0, 0x00, 0x02)
WATER_EFFECT_TYPE = 154
#: Terrain types a water surface normally covers (river, sea, waterway, pond, moat).
WATER_TERRAINS = frozenset({"川", "海", "水路", "池", "堀"})


def water_names(files: dict[str, bytes], data: map_file.MapData) -> list[str]:
    """Water objects: base objects whose model has a ``map_water`` material."""
    names = []
    for o in data.build_desc:
        gs = files.get(f"{o.filename}.gs")
        if gs is not None and map_file.is_base_terrain_object(o, files) and o.filename not in names:
            if any(m.name == "map_water" for m in gs_file.read_gs(gs).materials):
                names.append(o.filename)
    return names


def _water_triangles(gs_bytes: bytes) -> np.ndarray:
    m = model.read_model_bytes(gs_bytes)
    tris = [[v.position for v in (s[k], s[k + 1], s[k + 2])] for c in m.chunks for s in c.strips for k in range(len(s) - 2)]
    return np.array(tris, dtype=float).reshape(-1, 3, 3)


def water_terrain_mismatch(files: dict[str, bytes]) -> tuple[int, int]:
    """``(tiles covered by water whose terrain type is not a water type,
    water-type tiles no water covers)`` over the whole map grid."""
    data = map_file.read_map_bytes(files["map.bin"])
    grid = map_file.terrain_grid(files["map.bin"])
    names = water_names(files, data)
    if grid is None:
        return 0, 0
    terrain = next((o.filename for o in data.build_desc if map_file.is_base_terrain_object(o, files) and o.filename not in names), "")
    tris = [_water_triangles(files[f"{n}.gs"]) for n in names]
    tris = np.concatenate(tris) if tris else np.zeros((0, 3, 3))
    covered = water_kit.covered_tiles(tris, len(grid), len(grid[0]), map_heights.terrain_origin(data, terrain))
    wet = np.array([[t in WATER_TERRAINS for t in column] for column in grid], bool)
    return int((covered & ~wet).sum()), int((~covered & wet).sum())


def import_water(
    entries: list[pak.PakEntry],
    files: dict[str, bytes],
    gltf_data: bytes,
    name: str | None = None,
    base_dir: Path | None = None,
    donor: dict[str, bytes] | None = None,
) -> list[str]:
    """Replace water object ``name`` with the glTF surface, or, when the map
    has no water, add ``<map>_water0`` built from ``donor`` (another map's
    unpacked ``map.cmp``: its water ``.g``, ``.ga`` scroll animation and two
    water images are copied). Model the surface in the terrain's
    coordinates (5 units per tile from the terrain's corner; vanilla water
    sits at y = -2). Every material becomes ``map_water``, keeping the water
    material's colours (alpha 127) and texture records; a glTF image
    replaces the first record's image. Returns warnings."""
    return import_water_scene(entries, files, gltf_import.read_gltf(gltf_data, base_dir), name, donor=donor)


def import_water_scene(
    entries: list[pak.PakEntry],
    files: dict[str, bytes],
    scene: gltf_import.ImportedScene,
    name: str | None = None,
    donor: dict[str, bytes] | None = None,
) -> list[str]:
    """:func:`import_water` from an already read glTF scene. A new name on
    a map that has water copies the look of the map's first water body
    (sharing its images); ``donor`` is needed only on a map without any."""
    data = map_file.read_map_bytes(files["map.bin"])
    waters = water_names(files, data)
    warnings: list[str] = []
    texpack = texpack_name(files)
    if name is None:
        name = waters[0] if waters else None
    if name is not None and name in waters:
        source_files, source_name, new = files, name, False
    elif waters and donor is None:
        source_files, source_name, new = files, waters[0], True
    else:
        if donor is None:
            raise gltf_import.GltfImportError("This map has no water: pick a map with water to copy its animation and textures from.")
        donor_data = map_file.read_map_bytes(donor["map.bin"])
        donor_waters = water_names(donor, donor_data)
        if not donor_waters:
            raise gltf_import.GltfImportError("The chosen map has no water either.")
        terrain = next((o.filename for o in data.build_desc if map_file.is_base_terrain_object(o, files)), None)
        if terrain is None:
            raise gltf_import.GltfImportError("This map has no base terrain object.")
        name = name or f"{terrain}_water0"
        source_files, source_name, new = donor, donor_waters[0], True
    if not all(c.isalnum() or c == "_" for c in name) or not name.isascii():
        raise gltf_import.GltfImportError(f"A water name is ASCII letters, digits or _ (got {name!r}).")

    source_material = next(m for m in gs_file.read_gs(source_files[f"{source_name}.gs"]).materials if m.name == "map_water")
    records = [replace(t) for t in source_material.textures]
    if new and source_files is not files:  # the donor's water images go after this map's images
        donor_tpl = source_files[texpack_name(source_files)]
        donor_images = tpl.read_tpl_images(io.BytesIO(donor_tpl))
        donor_info = tpl.read_tpl_image_info(io.BytesIO(donor_tpl))
        ids = sorted({t.tex_id for t in records})
        added = [
            (donor_images[i], donor_info[i].format if donor_info[i].format in tpl._DIRECT_ENCODERS else tpl.FORMAT_RGBA8,
             tpl.WRAP_REPEAT)
            for i in ids
        ]
        files[texpack], first = tpl.append_images(files[texpack], added, tpl.typical_mip_count(donor_tpl))
        records = [replace(t, tex_id=first + ids.index(t.tex_id)) for t in records]

    # every vanilla water is drawn in the blend pass (chunk flags 0x7000, alpha 127): copy the source's
    # pass, blend bits and culling, or the rebuilt water is an opaque dark sheet
    source_gs = gs_file.read_gs(source_files[f"{source_name}.gs"])
    source_chunk = next((c for chunks in source_gs.chunk_lists for c in chunks), None)
    if source_chunk is not None:
        modes = {v: k for k, v in gltf_import.ALPHA_MODE_PASS.items()}
        for material in scene.materials:
            material.alpha_mode = modes.get((source_chunk.flags >> 13 & 3) - 1, material.alpha_mode)
            material.shape_flags = source_chunk.flags & 0x3E0
            material.double_sided = source_chunk.flags & 0x1800 == gltf_import.FLAG_CULL_NONE
    base = len(tpl.read_tpl_image_info(io.BytesIO(files[texpack])))
    build = gltf_import.build_static_gs(scene, bone=0, name=name, tex_id_base=base)
    warnings += build.warnings
    _place_images(files, build.gs, build.images, base)
    for material in build.gs.materials:
        own = [t for t in material.textures]
        material.name = "map_water"
        material.color0, material.color1, material.color2 = source_material.color0, source_material.color1, source_material.color2
        material.unk0, material.unk1 = source_material.unk0, source_material.unk1
        material.textures = [replace(t) for t in records]
        if own and records:
            material.textures[0] = replace(records[0], tex_id=own[0].tex_id)
    if len(build.gs.materials) > 1:
        warnings.append(f"{len(build.gs.materials)} materials: each becomes map_water with the water textures.")

    for file_name, content in (
        (f"{name}.gs", gs_file.write_gs(build.gs)),
        (f"{name}.g", source_files[f"{source_name}.g"]),
        (f"{name}.ga", source_files[f"{source_name}.ga"]),
    ):
        if file_name not in files:
            entries.append(pak.PakEntry(file_name, 0, 0))
        files[file_name] = content
    compact_texpack(files)

    lo, hi = build.gs.bbox_min, build.gs.bbox_max
    bounds = {"offset_x": lo[0], "offset_y": lo[1], "offset_z": lo[2], "size_x": hi[0], "size_y": hi[1], "size_z": hi[2]}
    map_bin = files["map.bin"]
    if new:
        a, b, c = WATER_FLAGS
        obj = map_file.MapObject(**bounds, flag_bits_a=a, flag_bits_b=b, flag_bits_c=c, effect_type=WATER_EFFECT_TYPE, filename=name)
        map_bin, index = map_file.add_build_object(map_bin, obj)
        data = map_file.read_map_bytes(map_bin)
        extra = data.extra
        records_out = map_file.instance_records(map_bin)
        records_out.append(map_file.instance_record(data.build_desc[index], index, -extra.panel_offset_x, -extra.panel_offset_y, 0, 0.0))
        map_bin = map_file.set_build_instances(map_bin, records_out)
        extra = map_file.read_map_bytes(map_bin).extra
        if not extra.unknown_tail & MAP_FLAG_WATER:
            map_bin = map_file.patch_extra_field(map_bin, extra, "unknown_tail", extra.unknown_tail | MAP_FLAG_WATER)
            warnings.append("The map's water flag (0x20) was set so the game animates the new water.")
    else:
        existing = next(o for o in data.build_desc if o.filename == name)
        for field_name, value in bounds.items():
            map_bin = map_file.patch_object_field(map_bin, existing, field_name, float(value))
        data = map_file.read_map_bytes(map_bin)
        index = next(i for i, o in enumerate(data.build_desc) if o.filename == name)
        if not any(inst.desc_index == index for inst in data.build_inst):  # taken off earlier: place it again
            records_out = map_file.instance_records(map_bin)
            records_out.append(map_file.instance_record(data.build_desc[index], index, -data.extra.panel_offset_x,
                                                        -data.extra.panel_offset_y, 0, 0.0))
            map_bin = map_file.set_build_instances(map_bin, records_out)
    files["map.bin"] = map_bin
    dry, uncovered = water_terrain_mismatch(files)
    if dry or uncovered:
        warnings.append(
            f"{dry} tiles under the water are not a water terrain type, and {uncovered} water-type tiles have no water "
            "over them: paint them with the Build tab's Paint terrain tool (River, Sea...) so movement matches."
        )
    return warnings


def remove_water(files: dict[str, bytes], name: str) -> list[str]:
    """Take water body ``name`` off the map: its instances go (its model
    stays in the pack, unused), and the map's water flag is cleared when no
    water is placed any more. Returns warnings."""
    data = map_file.read_map_bytes(files["map.bin"])
    indices = {i for i, o in enumerate(data.build_desc) if o.filename == name}
    records = map_file.instance_records(files["map.bin"])
    kept = [r for r, inst in zip(records, data.build_inst) if inst.desc_index not in indices]
    files["map.bin"] = map_file.set_build_instances(files["map.bin"], kept)
    data = map_file.read_map_bytes(files["map.bin"])
    placed = {data.build_desc[i.desc_index].filename for i in data.build_inst}
    warnings = [f"Water {name} was taken off the map."]
    if not placed & set(water_names(files, data)) and data.extra is not None and data.extra.unknown_tail & MAP_FLAG_WATER:
        files["map.bin"] = map_file.patch_extra_field(files["map.bin"], data.extra, "unknown_tail",
                                                      data.extra.unknown_tail & ~MAP_FLAG_WATER)
        warnings.append("The map has no water left: its water flag (0x20) was cleared.")
    return warnings


#: Footer slot of a water ``.ga`` holding its scroll table.
WATER_SCROLL_SLOT = 3
#: ``interpolate_animation_channel_uv_scale_u`` multiplies a stored value by this.
WATER_SCROLL_SCALE = 0.001


def water_scroll(ga: bytes) -> tuple[float, float, float, float] | None:
    """The four scroll values of a water ``.ga`` (footer slot 3): the
    ``map_water`` callback reads channel 0 at keys 0-3 and scales each by
    0.001 - the two textures' scroll speeds, ``(u1, v1, u2, v2)``, times the
    map's clock. ``None`` when the slot is missing (the game then uses
    1.0, 0.5, 0.5, 1.0)."""
    anim = animation.read_animation_bytes(ga)
    block = anim.footer.blocks[WATER_SCROLL_SLOT] if anim.footer else None
    if block is None:
        return None
    offset = struct.unpack_from(">H", block, 8)[0]  # channel 0's track
    count, _mode = struct.unpack_from(">HH", block, offset)
    keys = dict(struct.unpack_from(">Hh", block, offset + 4 + 4 * k) for k in range(count))
    return tuple(keys.get(k, 0) * WATER_SCROLL_SCALE for k in range(4))  # type: ignore[return-value]


def set_water_scroll(ga: bytes, values: tuple[float, float, float, float]) -> bytes:
    """``ga`` with its scroll table (keys 0-3 of channel 0) set to ``values``
    (each -32.768 to 32.767); the block keeps the vanilla layout: channel
    count 1, a runtime pointer word, the track offset, then a step track of
    four ``(key, value)`` pairs."""
    anim = animation.read_animation_bytes(ga)
    if anim.footer is None or anim.footer.blocks[WATER_SCROLL_SLOT] is None:
        raise ValueError("This animation has no water scroll table (footer slot 3).")
    raw = [round(v / WATER_SCROLL_SCALE) for v in values]
    if any(not -32768 <= r <= 32767 for r in raw):
        raise ValueError("Scroll values run from -32.768 to 32.767.")
    track = struct.pack(">HH", 4, 1) + b"".join(struct.pack(">Hh", k, r) for k, r in enumerate(raw))
    block = struct.pack(">HHIH", 1, 0, 0, 10) + track
    block += bytes(-len(block) % 4)
    anim.footer.blocks[WATER_SCROLL_SLOT] = block
    return animation.write_animation(anim)



# -- editing a prop's definition in its saved map ---------------------------------------------------

#: The editable fields of a map object (``mapbuilddesc``): its bounds and its flag bytes.
PROP_FIELDS = ("offset_x", "offset_y", "offset_z", "size_x", "size_y", "size_z",
               "flag_bits_a", "flag_bits_b", "flag_bits_c", "effect_type")

#: User-facing names for every independent bit in the four object flag bytes.
#: Reserved/ignored bits deliberately remain controls: hiding them behind a raw
#: byte made it too easy to overwrite an unrelated setting while changing one
#: known behavior.
PROP_FLAG_GROUPS = (
    ("flag_bits_a", "Map role", (
        (0x01, "Reserved A0 (never set by retail maps)"),
        (0x02, "Reserved A1 (never set by retail maps)"),
        (0x04, "Reserved A2 (never set by retail maps)"),
        (0x08, "Reserved A3 (never set by retail maps)"),
        (0x10, "Reserved A4 (never set by retail maps)"),
        (0x20, "Reserved A5 (never set by retail maps)"),
        (0x40, "Base terrain identity — first half (enable both A6 and A7)"),
        (0x80, "Base terrain identity — second half (enable both A6 and A7)"),
    )),
    ("flag_bits_b", "Visibility and goals", (
        (0x01, "Do not draw this placed object"),
        (0x02, "Start hidden"),
        (0x04, "Use flat ambient lighting (objective markers)"),
        (0x08, "Victory-objective marker"),
        (0x10, "Ignore footprint tests"),
        (0x20, "Draw in effect/overlay sub-list (castle roofs)"),
        (0x40, "Reserved B6 (never set by retail maps)"),
        (0x80, "Reserved B7 (never set by retail maps)"),
    )),
    ("flag_bits_c", "Object behavior", (
        (0x01, "Ignored legacy C0 (no known retail reader)"),
        (0x02, "Load matching .ga animation"),
        (0x04, "Advance and stagger animation"),
        (0x08, "Use object footprint"),
        (0x10, "Openable door model"),
        (0x20, "Projected-texture wall/building rendering"),
        (0x40, "Thicket model"),
        (0x80, "Ballista or catapult model"),
    )),
    ("effect_type", "Runtime and drawing", (
        (0x01, "Use second actor update pass"),
        (0x02, "Copy roof height to ground layer too"),
        (0x04, "Reserved effect 2 (never set by retail maps)"),
        (0x08, "Use extended camera-frustum test"),
        (0x10, "Ignore footprint and tile-object tests"),
        (0x20, "Effect/marker render sub-list and sort group"),
        (0x40, "Do not draw this placed object"),
        (0x80, "Exclude from tile-object lookup"),
    )),
)

#: Radiant Dawn's map-role byte: no map-wide object bit (the ground is found by its material) and bit 6
#: starts the object hidden. Its other groups were checked against Path of Radiance's labels in Dolphin
#: (playtest L1, 2026-11-03: B0, B1 and effect bit 6 each hide 1-1's carts and market stall). The in-game
#: MAP-04 sweep (2026-11-18, each bit flipped on the Prologue's three market stalls, bmap0101) adds: A4 hides
#: them although no retail map sets it; B0 changed nothing visible there; effect bit 4 (0x10) draws them black.
_RD_MAP_ROLE = ("flag_bits_a", "Map role", (
    *PROP_FLAG_GROUPS[0][2][:4],
    (0x10, "Hide this object (Radiant Dawn; never set by retail maps)"),
    PROP_FLAG_GROUPS[0][2][5],
    (0x40, "Start hidden (Radiant Dawn)"),
    (0x80, "Reserved A7 (never set by retail maps)"),
))


def _rd_group(group, labels: dict):
    field, title, bits = group
    return field, title, tuple((bit, labels.get(bit, label)) for bit, label in bits)


RD_PROP_FLAG_GROUPS = (
    _RD_MAP_ROLE,
    _rd_group(PROP_FLAG_GROUPS[1], {
        0x01: "Do not draw this placed object (hid 1-1's carts; no visible change on the Prologue's stalls)"}),
    PROP_FLAG_GROUPS[2],
    _rd_group(PROP_FLAG_GROUPS[3], {
        0x10: "Ignore footprint and tile-object tests (Radiant Dawn: also draws the object unlit, black)"}),
)


def prop_flag_groups(game=None, *, data=None) -> tuple:
    """The object-flag groups for a map: Radiant Dawn's for an RD map (``data``, a parsed map) or game
    (``game``: a layout name ``"fe9"``/``"fe10"``, a :class:`MapLayout` or the project's ``Game``)."""
    if data is None and hasattr(game, "layout"):  # a parsed map passed by position
        data = game
    if data is not None:
        game = getattr(data, "layout", None)
    value = getattr(game, "game", game)
    value = getattr(value, "value", value)
    return RD_PROP_FLAG_GROUPS if value in ("fe10", "radiant_dawn") else PROP_FLAG_GROUPS


def merge_prop_flag_toggles(obj: map_file.MapObject, toggles) -> dict[str, int]:
    """Apply ``(field, mask, enabled)`` controls without clearing the bits no control shows."""
    values: dict[str, int] = {}
    for field, mask, enabled in toggles:
        value = values.setdefault(field, getattr(obj, field))
        values[field] = value | mask if enabled else value & ~mask
    return values


#: Flat compatibility view used by editors and third-party callers.
PROP_FLAG_TOGGLES = tuple(
    (field, mask, label)
    for field, _title, controls in PROP_FLAG_GROUPS
    for mask, label in controls
)


def write_map_container(project, path: Path, entries: list[pak.PakEntry], files: dict[str, bytes]) -> None:
    """Pack ``files`` back into ``path`` in the entries' order (keeping the
    extracted file in ``originals/``)."""
    packed = pak.pack_pak([(e.name, files[e.name]) for e in entries], [e.reserved for e in entries])
    project.write_keeping_original(Path(path), lz10.compress(packed))


def edit_prop(project, path: Path, name: str, changes: dict) -> bool:
    """Set ``changes`` (``PROP_FIELDS`` -> value) on prop ``name`` of the saved
    map ``path``; False when nothing changed."""
    unknown = set(changes) - set(PROP_FIELDS)
    if unknown:
        raise ValueError(f"Not an editable field: {', '.join(sorted(unknown))}")
    for field, value in changes.items():
        if field.startswith(("flag", "effect")) and not 0 <= int(value) <= 255:
            raise ValueError(f"{field} must be a byte (0-255).")
    entries, files = read_map_container(path)
    data = map_file.read_map_bytes(files["map.bin"])
    objs = [o for o in data.build_desc if o.filename == name]
    if not objs:
        raise ValueError(f"{Path(path).parent.name} has no object {name}.")
    out = files["map.bin"]
    for obj in objs:
        for field, value in changes.items():
            if getattr(obj, field) != value:
                out = map_file.patch_object_field(out, obj, field, value)
    if out == files["map.bin"]:
        return False
    files["map.bin"] = out
    write_map_container(project, path, entries, files)
    return True


def maps_with_same_prop(disc: Path, path: Path, name: str) -> list[Path]:
    """The other saved maps holding prop ``name`` with the same model, skeleton,
    animation and images as in ``path``."""
    _entries, source = read_map_container(path)
    out = []
    for other in map_paths(disc):
        if other == Path(path):
            continue
        try:
            if not any(p.name == name for p in map_props_info(other)):
                continue
            if same_prop(source, name, read_map_container(other)[1], name):
                out.append(other)
        except Exception:  # noqa: BLE001 - an unreadable map is just not a match
            continue
    return out


#: ``flag_bits_c`` bit 1: the object loads ``<model>.ga`` from the map pack. Seen in Dolphin (MAP-04 sweep,
#: 2026-11-18): set on objects whose pack has no such ``.ga``, the Prologue's opening event never ends.
FLAG_C_LOAD_ANIMATION = 0x02


def objects_missing_animation(files: dict[str, bytes]) -> list[str]:
    """Models of a map pack (``{name: bytes}``, ``map.bin`` among them) that ask for their ``.ga``
    animation (:data:`FLAG_C_LOAD_ANIMATION`) without the pack holding one."""
    data = map_file.read_map_bytes(files["map.bin"])
    names = {n.lower() for n in files}
    return sorted({o.filename for o in data.build_desc
                   if o.filename and o.flag_bits_c & FLAG_C_LOAD_ANIMATION and f"{o.filename.lower()}.ga" not in names})


def map_pack_files(path: Path) -> dict[str, bytes]:
    """A ``map.cmp`` (LZ10 or plain pak) as ``{name: bytes}``."""
    raw = Path(path).read_bytes()
    packed = lz10.decompress(raw) if raw[:1] == b"\x10" else raw
    return {e.name: pak.read_pak_file_content(packed, e) for e in pak.read_pak_entries(packed)}
