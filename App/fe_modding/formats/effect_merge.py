"""Merge two Path of Radiance effect packs (``yme/EID_*.cmp``) into one.

A tome can then show two spells at once - for example a dark orb with a flame wrapped round it -
without any engine change: the battle plays one effect, and that effect now holds both. The second
("extra") pack is appended to the first ("base") one:

- ``.g``: the extra bones go after the base bones. Bone records link by index (parent, next sibling,
  first child, :mod:`skeleton`); the indices move with the bones, and the extra skeleton's root chain
  hangs off the end of the base's root chain (the roots are siblings of bone 0).
- ``.gs``: the vertex arrays (positions, normals, UVs, colours) are concatenated; each extra shape's
  display list has its array indices moved (a strip vertex is an optional matrix byte, then 16-bit
  position, normal, optional colour, UV and optional second-UV indices, as :mod:`model` reads them).
  Arrays stored with another fixed-point fraction are rescaled to the base's. Extra materials point
  at the extra images after the base images; extra meshes and shapes at the moved bones and materials;
  each shape list keeps the base shapes first.
- ``.tpl``: the extra images follow the base images, each keeping its own header (wrap, filters).
- ``.ga``: the extra curves move to the moved bones; the material alpha and colour tracks (footer
  slots 1 and 2) are merged by material. The base keeps its events (hit, miss, end, sounds), its
  particle emitters (slot 8) and its length; the extra pack's events, particles and texture-scroll
  tracks are not carried over. ``delay`` shifts the extra pack in time (frames, may be negative), so
  its impact can be lined up with the base's hit.
"""

from __future__ import annotations

import io
import struct
from dataclasses import replace

from . import animation as A
from . import effects, gs_file, skeleton, tpl
from .effect_port import _regroup

STRIP_MAGIC = 0x98


class EffectMergeError(Exception):
    pass


# -- .g ------------------------------------------------------------------------------------------

def merge_skeletons(base: bytes, extra: bytes) -> bytes:
    a = skeleton.read_skeleton_file(base)
    b = skeleton.read_skeleton_file(extra)
    offset = len(a.bones)

    def moved(index: int) -> int:
        return index + offset if index >= 0 else index

    names = {bone.name for bone in a.bones}
    bones = list(a.bones)
    for bone in b.bones:
        sibling, child, flags = bone.unknown_ints
        name = bone.name if bone.name not in names else f"x_{bone.name}"
        names.add(name)
        bones.append(replace(bone, name=name, parent_index=moved(bone.parent_index),
                             unknown_ints=(moved(sibling), moved(child), flags),
                             unknown_shorts=(bone.unknown_shorts[0] + offset, bone.unknown_shorts[1])))
    # the base's last root (no next sibling) now continues with the extra's first root
    last = 0
    while bones[last].unknown_ints[0] >= 0:
        last = bones[last].unknown_ints[0]
    sibling, child, flags = bones[last].unknown_ints
    bones[last] = replace(bones[last], unknown_ints=(offset, child, flags))
    return skeleton.write_skeleton_file(skeleton.SkeletonFile(a.root_name, bones))


# -- .gs -----------------------------------------------------------------------------------------

def _remap_display_list(data: bytes, shape: gs_file.GsChunk, offsets: dict[str, int]) -> bytes:
    fmt2 = shape.attr_mask >> 8 & 0xFF
    fields = ["pos", "norm"] + (["color"] if fmt2 & 0x10 else []) + ["uv"] + (["uv"] if fmt2 & 0x80 else [])
    matrix_byte = bool(shape.flags & 2)
    out = bytearray(data)
    at = 0
    while at + 3 <= len(out) and out[at] == STRIP_MAGIC:
        (count,) = struct.unpack_from(">H", out, at + 1)
        at += 3
        for _ in range(count):
            if matrix_byte:
                at += 1
            for name in fields:
                (value,) = struct.unpack_from(">H", out, at)
                struct.pack_into(">H", out, at, value + offsets[name])
                at += 2
    return bytes(out)


def _rescaled(values: list[tuple[int, ...]], frac_from: int, frac_to: int) -> list[tuple[int, ...]]:
    if frac_from == frac_to:
        return list(values)
    factor = 2.0 ** (frac_to - frac_from)
    out = []
    for value in values:
        scaled = tuple(round(v * factor) for v in value)
        if any(not -0x8000 <= v <= 0x7FFF for v in scaled):
            raise EffectMergeError("the extra pack's vertices do not fit the base's fixed-point range")
        out.append(scaled)
    return out


def merge_gs(base: bytes, extra: bytes, *, bone_offset: int, texture_offset: int) -> bytes:
    a = gs_file.read_gs(base)
    b = gs_file.read_gs(extra)
    if a.composite is not None or b.composite is not None:
        raise EffectMergeError("CPU-skinned (composite) effect meshes are not supported")
    pos_frac = min(a.pos_frac, b.pos_frac)
    uv_frac = min(a.uv_frac, b.uv_frac)
    if a.norm_frac != b.norm_frac:
        raise EffectMergeError("the two packs store normals with different precisions")
    positions = _rescaled(a.positions, a.pos_frac, pos_frac)
    uvs = _rescaled(a.uvs, a.uv_frac, uv_frac)
    offsets = {"pos": len(positions), "norm": len(a.normals), "color": len(a.colors), "uv": len(uvs)}
    materials = list(a.materials) + [
        replace(m, textures=[replace(t, tex_id=t.tex_id + texture_offset) for t in m.textures]) for m in b.materials]
    meshes = list(a.meshes) + [replace(m, bone=m.bone + bone_offset if m.bone >= 0 else m.bone) for m in b.meshes]
    lists = []
    for base_list, extra_list in zip(a.chunk_lists, b.chunk_lists):
        moved = [replace(c,
                         mesh_index=c.mesh_index + len(a.meshes) if c.mesh_index is not None else None,
                         material_index=c.material_index + len(a.materials),
                         bone=c.bone + bone_offset if c.bone >= 0 else c.bone,
                         bone_subset=[i + bone_offset for i in c.bone_subset] if c.bone_subset else c.bone_subset,
                         display_list=_remap_display_list(c.display_list, c, offsets))
                 for c in extra_list]
        lists.append(list(base_list) + moved)
    merged = replace(
        a,
        bbox_min=tuple(min(x, y) for x, y in zip(a.bbox_min, b.bbox_min)),
        bbox_max=tuple(max(x, y) for x, y in zip(a.bbox_max, b.bbox_max)),
        pos_frac=pos_frac, uv_frac=uv_frac,
        positions=positions + _rescaled(b.positions, b.pos_frac, pos_frac),
        normals=list(a.normals) + list(b.normals),
        uvs=uvs + _rescaled(b.uvs, b.uv_frac, uv_frac),
        colors=list(a.colors) + list(b.colors),
        materials=materials, meshes=meshes, chunk_lists=tuple(lists))
    return gs_file.write_gs(merged)


# -- .tpl ----------------------------------------------------------------------------------------

def concat_tpl(base: bytes, extra: bytes) -> bytes:
    """One TPL holding ``base``'s images, then ``extra``'s, each with its own header and pixel data."""
    images = []
    for data in (base, extra):
        for info in tpl.read_tpl_image_info(io.BytesIO(data)):
            if info.palette_offset:
                raise EffectMergeError("palette images are not supported")
            (header_offset,) = struct.unpack_from(">I", data, 12 + 8 * info.index)
            header = bytearray(data[header_offset:header_offset + 0x24])
            images.append((header, data[info.data_addr:info.data_addr + info.mip_data_length]))
    count = len(images)
    headers_at = 12 + 8 * count
    blobs_at = headers_at + 0x24 * count
    out = bytearray(struct.pack(">III", tpl.MAGIC, count, 12))
    headers, blobs = bytearray(), bytearray()
    for i, (header, pixels) in enumerate(images):
        blobs += bytes(-(blobs_at + len(blobs)) % 32)
        struct.pack_into(">I", header, 8, blobs_at + len(blobs))
        blobs += pixels
        out += struct.pack(">II", headers_at + 0x24 * i, 0)
        headers += header
    return bytes(out + headers + blobs)


# -- .ga -----------------------------------------------------------------------------------------

def _shift_keys(keys, delay: int):
    """``(frame, value)`` keys moved by ``delay``; keys pushed before frame 0 collapse onto it."""
    shifted = [(f + delay, v) for f, v in keys]
    before = [k for k in shifted if k[0] < 0]
    kept = [k for k in shifted if k[0] >= 0]
    if before and (not kept or kept[0][0] > 0):
        kept.insert(0, (0, before[-1][1]))
    return kept


def _shift_curve(curve: A.AnimCurve, delay: int, bone_offset: int) -> A.AnimCurve:
    keys = _shift_keys([(k.frame, k.value) for k in curve.keyframes], delay)
    return replace(curve, bone_index=curve.bone_index + bone_offset, end_frame=keys[-1][0],
                   keyframes=[A.Keyframe(f, v) for f, v in keys])


def write_material_tracks(tracks: dict[int, A.MaterialTrack], count: int) -> bytes:
    """A footer track table (slot 1 or 2) in the layout :func:`animation.read_material_tracks` reads."""
    head = 8 + 2 * count
    head += -head % 4
    offsets, body = [], bytearray()
    for index in range(count):
        track = tracks.get(index)
        if track is None:
            offsets.append(0xFFFF)
            continue
        offsets.append(head + len(body))
        body += struct.pack(">HH", len(track.keys), track.mode)
        body += b"".join(struct.pack(">Hh", f, v) for f, v in track.keys)
    out = struct.pack(">HHI", count, 0, 0) + struct.pack(f">{count}H", *offsets)
    return out + bytes(head - len(out)) + bytes(body)


def merge_animations(base: bytes, extra: bytes, *, bone_offset: int, base_materials: int,
                     extra_materials: int, delay: int = 0) -> bytes:
    a = A.read_animation_bytes(base)
    b = A.read_animation_bytes(extra)
    masks = {g.bone_index: g.channel_mask for g in a.groups}
    masks.update({g.bone_index + bone_offset: g.channel_mask for g in b.groups})
    curves = list(a.curves) + [_shift_curve(c, delay, bone_offset) for c in b.curves if c.keyframes]
    groups, curves = _regroup(curves, masks)
    footer = a.footer or A.GaFooter()
    blocks = list(footer.blocks)
    order = list(footer.order)
    for slot in (1, 2):
        mine = A.read_material_tracks(blocks[slot]) if blocks[slot] else {}
        theirs = A.read_material_tracks(b.footer.blocks[slot]) if b.footer and b.footer.blocks[slot] else {}
        if not mine and not theirs:
            continue
        merged = dict(mine)
        merged.update({i + base_materials: A.MaterialTrack(t.mode, tuple(_shift_keys(t.keys, delay)))
                       for i, t in theirs.items()})
        blocks[slot] = write_material_tracks(merged, base_materials + extra_materials)
        if slot not in order:
            order.append(slot)
    order.sort()
    out = A.write_animation(replace(a, groups=groups, curves=curves,
                                    footer=replace(footer, blocks=blocks, order=order)))
    layout = A.read_particle_table_layout(base)
    return A.relocate_particle_table(out, layout) if layout is not None else out


# -- whole packs ---------------------------------------------------------------------------------

def merge_effect_packs(base_pack: bytes, extra_pack: bytes, new_name: str, *, delay: int = 0) -> bytes:
    """``base_pack`` with ``extra_pack`` added to it, renamed ``new_name`` (see the module docstring)."""
    a = effects.read_effect_pack(base_pack)
    b = effects.read_effect_pack(extra_pack)
    pa = {n.rsplit(".", 1)[-1]: v for n, v in a.items()}
    pb = {n.rsplit(".", 1)[-1]: v for n, v in b.items()}
    bone_offset = len(skeleton.read_skeleton_file(pa["g"]).bones)
    texture_offset = len(tpl.read_tpl_image_info(io.BytesIO(pa["tpl"])))
    materials_a = len(gs_file.read_gs(pa["gs"]).materials)
    materials_b = len(gs_file.read_gs(pb["gs"]).materials)
    parts = dict(a)
    parts = effects.replace_part(parts, "g", merge_skeletons(pa["g"], pb["g"]))
    parts = effects.replace_part(parts, "gs", merge_gs(pa["gs"], pb["gs"], bone_offset=bone_offset,
                                                       texture_offset=texture_offset))
    parts = effects.replace_part(parts, "tpl", concat_tpl(pa["tpl"], pb["tpl"]))
    parts = effects.replace_part(parts, "ga", merge_animations(pa["ga"], pb["ga"], bone_offset=bone_offset,
                                                               base_materials=materials_a,
                                                               extra_materials=materials_b, delay=delay))
    parts = effects.rename_pack(parts, new_name)
    effects.validate_pack(parts)
    return effects.build_effect_pack(parts)
