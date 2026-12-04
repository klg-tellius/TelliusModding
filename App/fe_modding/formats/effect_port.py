"""Port a Radiant Dawn effect pack (``yme/EID_*.cmp``) to Path of Radiance.

Both games pack an effect the same way (``.g`` skeleton, ``.gs`` meshes, ``.ga`` animation,
``.tpl`` textures), and the ``.gs`` and ``.tpl`` parts load in either game. Two parts differ:

- ``.ga``: the curves are the same, but Radiant Dawn ends the file with a linked list of
  footer slots (header byte 8 = 1) where Path of Radiance has nine fixed slots
  (:mod:`animation`). :func:`port_fe10_animation` rebuilds the nine-slot footer:

  ====================  ===========================  ==========================================
  Radiant Dawn slot     Path of Radiance slot        How
  ====================  ===========================  ==========================================
  5 events              0 events                     codes translated (see below)
  6 material alpha      1 material alpha             same table, copied
  7 material colour     2 material colour (RGB565)   same table, copied
  13 particle emitters  8 particle emitters          same table, file-absolute pointers moved
  0 bone visibility     (none)                       baked into scale curves of the bone
  8-12, 14, 15          (none)                       dropped: no Path of Radiance reader
  ====================  ===========================  ==========================================

  Event codes: 0 (the blow lands) and 1 (a miss) mean the same in both games. Radiant Dawn
  places a spell on its target itself, so the port adds code ``0x11`` (jump to the target) at
  frame 0 - without it Path of Radiance plays a tome's spell at the caster. Radiant Dawn's
  code 5 comes after the blow on every spell, where Path of Radiance's battle spells have
  code 55; the port writes 55 by default. Sound codes (1000 and up) share one numbering in
  both games, but Radiant Dawn's dark magic sounds are not in Path of Radiance's
  ``gcfesnd.bin``: ``sound_map`` replaces them. Every other code (and every code parameter,
  which Path of Radiance does not have) is dropped and listed in the notes.

- ``.g``: Radiant Dawn stores each bone's index times 16 at record ``+0xEC``, Path of Radiance
  the plain index (:data:`skeleton.RD_INDEX_STEP`); the port renumbers it.

- ``.gs``: the layout loads in both games, but the material word at ``+4`` does not mean the same.
  Radiant Dawn keeps the draw mode there (u16, read at ``0x800186C8``): blend in ``0xE000``
  (``0x2000`` additive, ``0x4000`` subtractive, ``0x6000``/``0x8000``/``0xA000`` colour-multiply
  modes, none = alpha-blended) and depth in ``0x30`` (``0x20`` no depth test or write). Path of
  Radiance reads the word as flags (``setup_gs_static_material``, ``0x80068D84``): ``0x4000`` takes
  the material-callback path, which binds no texture when no callback is attached (so the shape
  draws as a flat quad), ``0x1`` changes the TEV order. It takes the draw mode from shape flags
  instead (``0x40`` additive, ``0x80`` subtractive, ``0x100`` no depth) and, for particles, from the
  emitter's draw flags at ``+6`` (``0x1000`` additive, ``0x2000`` subtractive, ``0x4000`` no depth;
  read at ``0x8014E954``). :func:`port_fe10_gs` clears the material word and sets the shape flags;
  :func:`port_fe10_particle_blend` sets the emitter flags. Without the emitter flags an additive
  spark (a CMPR image, black background and opaque alpha) draws as a dark square.

  Texture records whose mode word has bit 0 clear go through a texture matrix
  (``bind_gs_material_texture``, ``0x80069354``): translate U/V floats at ``+8``/``+0xC``, scale U/V at
  ``+0x10``/``+0x14``, rotation at ``+0x18`` (degrees, about ``(0.5, 0.5)``). With the constants read
  from the US ``main.dol`` the matrix is ``u' = su * u + tu`` and ``v' = sv * (v - 1) + 1 - tv``: the
  scale is anchored at ``(0, 1)``. Radiant Dawn uses the same matrix: its quarter-ball images
  (bright corner at the right edge, top row) with mirror wrap and scale 2 make one whole ball only
  with that anchor, so texture records are kept as they are.

The 55, 0x11 and sound choices are untested in game.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field, replace
from typing import Iterable, Optional

from . import animation as A
from . import effects, gs_file, skeleton

#: Radiant Dawn's dark magic sound cues and the Path of Radiance cues that stand in for them.
#: Battle scene (2xxx): Worm, Carreau, Verrine (two), Balberith (two). Map (1xxx): Verrine's
#: second cue, Fenrir, Worm, Carreau, Verrine, Balberith (two).
DARK_MAGIC_SOUND_MAP = {
    2220: 2180, 2221: 2060, 2222: 2070, 2225: 2071, 2223: 2080, 2224: 2081,
    1203: 1071, 1204: 1090, 1205: 1180, 1206: 1060, 1207: 1070, 1208: 1080, 1209: 1081,
}

#: Path of Radiance event codes this port writes on its own.
JUMP_TO_TARGET = 0x11
SPELL_END = 55
MAX_CODES_PER_KEY = 4  # the engine collects at most four codes per frame
_VALUE_BLOCK = 12  # Bone.unknown_floats index of the 43-float value block (scale X/Y/Z first)

FE10_TO_POR_TRACKS = {6: 1, 7: 2}


class EffectPortError(Exception):
    pass


@dataclass
class PortResult:
    data: bytes
    notes: list[str] = field(default_factory=list)


def _blocks(ga: bytes) -> dict[int, bytes]:
    return {slot: ga[start:end] for slot, (start, end) in A.fe10_footer_blocks(ga).items()}


def _pad4(block: bytes) -> bytes:
    return block + bytes(-len(block) % 4)


def translate_events(keys: Iterable[A.Fe10EventKey], *, sound_map: dict[int, int],
                     known_sounds: Optional[set[int]] = None, end_code: Optional[int] = SPELL_END,
                     jump_code: Optional[int] = JUMP_TO_TARGET) -> tuple[list[A.EventKey], list[str]]:
    """Radiant Dawn event keys as Path of Radiance ones, and what was changed or dropped."""
    notes: list[str] = []
    by_frame: dict[int, list[int]] = {}
    if jump_code is not None:
        by_frame.setdefault(0, []).append(jump_code)
    for key in keys:
        for code, parameter in key.codes:
            if parameter:
                notes.append(f"frame {key.frame}: code {code} parameter {parameter} dropped")
            if code in (0, 1):
                out = code
            elif code == 5:
                if end_code is None:
                    notes.append(f"frame {key.frame}: end code 5 dropped")
                    continue
                out = end_code
            elif code >= 1000:
                out = sound_map.get(code, code)
                if known_sounds is not None and out not in known_sounds:
                    notes.append(f"frame {key.frame}: sound {code} has no Path of Radiance cue, dropped")
                    continue
                if out != code:
                    notes.append(f"frame {key.frame}: sound {code} played as {out}")
            else:
                notes.append(f"frame {key.frame}: code {code} has no known Path of Radiance meaning, dropped")
                continue
            by_frame.setdefault(key.frame, []).append(out)
    events = []
    for frame in sorted(by_frame):
        codes = by_frame[frame]
        if len(codes) > MAX_CODES_PER_KEY:
            raise EffectPortError(f"Frame {frame} has {len(codes)} codes; the engine reads at most four.")
        events.append(A.EventKey(frame, tuple(codes)))
    return events, notes


def _visibility_tracks(block: bytes) -> list[tuple[int, list[tuple[int, int]]]]:
    """Slot 0: ``(bone index, [(frame, value)])`` per track (the track's mode word is the bone)."""
    if len(block) < 8:
        return []
    (count,) = struct.unpack_from(">H", block)
    tracks = []
    for offset in struct.unpack_from(f">{count}H", block, 8):
        if offset == 0xFFFF:
            continue
        key_count, bone = struct.unpack_from(">HH", block, offset)
        values = struct.unpack_from(f">{2 * key_count}h", block, offset + 4)
        tracks.append((bone, list(zip(values[0::2], values[1::2]))))
    return tracks


def _visibility_curves(bone_index: int, keys: list[tuple[int, int]], bind_scale: tuple[float, ...]) -> list[A.AnimCurve]:
    """Scale curves that hold the bone at zero while its visibility key is 0 and at its bind scale
    otherwise, held between keys like the visibility track."""
    points: list[tuple[int, bool]] = []
    for index, (frame, value) in enumerate(keys):
        if index and frame - 1 > keys[index - 1][0]:
            points.append((frame - 1, bool(keys[index - 1][1])))  # hold the previous state
        points.append((frame, bool(value)))
    curves = []
    for axis in range(3):
        values = [bind_scale[axis] if visible else 0.0 for _frame, visible in points]
        shift, raw = A._requantize(values, 12)
        curves.append(A.AnimCurve(bone_index, axis, shift, points[-1][0],
                                  [A.Keyframe(frame, value) for (frame, _), value in zip(points, raw)]))
    return curves


def _regroup(curves: list[A.AnimCurve], masks: dict[int, int]) -> tuple[list[A.BoneGroup], list[A.AnimCurve]]:
    ordered = sorted(curves, key=lambda c: c.bone_index)  # stable: a bone keeps its curve order
    groups, first = [], 0
    for bone in sorted({c.bone_index for c in ordered}):
        count = sum(1 for c in ordered if c.bone_index == bone)
        groups.append(A.BoneGroup(bone, masks.get(bone, 0), first, count))
        first += count
    return groups, ordered


def port_fe10_animation(ga: bytes, bones: list[skeleton.Bone], *, sound_map: dict[int, int],
                        known_sounds: Optional[set[int]] = None, end_code: Optional[int] = SPELL_END,
                        jump_code: Optional[int] = JUMP_TO_TARGET) -> PortResult:
    """A Radiant Dawn ``.ga`` rebuilt with Path of Radiance's footer (see the module docstring).
    ``bones`` is the effect's own skeleton (for the bind scale of bones with a visibility track)."""
    if not A.is_fe10_animation(ga):
        raise EffectPortError("This animation is already in Path of Radiance's layout.")
    anim = A.read_animation_bytes(ga)
    blocks = _blocks(ga)
    notes: list[str] = []

    curves = list(anim.curves)
    masks = {g.bone_index: g.channel_mask for g in anim.groups}
    for bone, keys in _visibility_tracks(blocks.get(0, b"")):
        if not keys:
            continue
        if bone >= len(bones):
            raise EffectPortError(f"Visibility track names bone {bone}; the skeleton has {len(bones)}.")
        if any(c.bone_index == bone and c.channel in A.CHANNEL_SCALE for c in curves):
            notes.append(f"bone {bones[bone].name}: has its own scale curves, visibility track dropped")
            continue
        bind = tuple(bones[bone].unknown_floats[_VALUE_BLOCK:_VALUE_BLOCK + 3])
        curves = _visibility_curves(bone, keys, bind) + curves
        masks[bone] = masks.get(bone, 0) | A.MASK_SCALE
        notes.append(f"bone {bones[bone].name}: visibility baked into scale curves")
    groups, curves = _regroup(curves, masks)

    footer = A.GaFooter()
    events, event_notes = translate_events(A.fe10_events(ga), sound_map=sound_map, known_sounds=known_sounds,
                                           end_code=end_code, jump_code=jump_code)
    notes += event_notes
    if events:
        footer.blocks[0] = A.write_event_block(events)
    for rd_slot, por_slot in FE10_TO_POR_TRACKS.items():
        if rd_slot in blocks:
            footer.blocks[por_slot] = _pad4(blocks[rd_slot])
    old_layout = A.read_particle_table_layout(ga)
    if old_layout is not None:
        start, end = A.fe10_footer_blocks(ga)[A.FE10_PARTICLE_SLOT]
        footer.blocks[8] = _pad4(ga[start:end])
    for slot in sorted(blocks):
        if slot not in (0, A.FE10_EVENT_SLOT, A.FE10_PARTICLE_SLOT) and slot not in FE10_TO_POR_TRACKS:
            notes.append(f"footer slot {slot} ({A.FE10_FOOTER_SLOT_NAMES.get(slot, 'unknown')}) dropped")
    footer.order = [slot for slot in range(A.FOOTER_SLOTS) if footer.blocks[slot] is not None]

    words = list(anim.header.words)
    words[2] &= 0x00FFFFFF  # header byte 8: Radiant Dawn's footer switch
    out = A.write_animation(A.GaAnimation(
        header=A.GaHeader(tuple(words)), groups=groups, curves=curves,
        footer=footer if footer.order else None))

    if old_layout is not None:
        out = A.relocate_particle_table(out, old_layout)
        modes = sorted({e.draw_flags & 7 for e in old_layout.emitters} - {2, 4})
        if modes:
            notes.append(f"particle draw modes {modes} appear in no Path of Radiance effect")

    data = bytes(out)
    if A.is_fe10_animation(data):
        raise EffectPortError("The ported animation still reads as Radiant Dawn's.")
    A.read_animation_bytes(data)
    if (old_layout is None) != (A.read_particle_table_layout(data) is None):
        raise EffectPortError("The particle table did not survive the port.")
    return PortResult(data, notes)


def port_fe10_skeleton(data: bytes) -> bytes:
    """A Radiant Dawn ``.g`` with Path of Radiance's plain bone numbering at ``+0xEC``."""
    skel = skeleton.read_skeleton_file(data)
    if skeleton.index_step(skel.bones) != skeleton.RD_INDEX_STEP:
        return data
    bones = [replace(b, unknown_shorts=(i, b.unknown_shorts[1])) for i, b in enumerate(skel.bones)]
    return skeleton.write_skeleton_file(replace(skel, bones=bones))


#: Radiant Dawn's material word at ``+4`` (u16; read at ``0x800186C8`` in the US ``main.dol``, for
#: shapes and particle emitters alike): blend mode in ``0xE000``, depth mode in ``0x30``.
RD_BLEND_MASK = 0xE000
RD_BLEND_ADD = 0x2000        # GXSetBlendMode(BLEND, SRCALPHA, ONE)
RD_BLEND_SUBTRACT = 0x4000   # GXSetBlendMode(SUBTRACT)
RD_DEPTH_MASK = 0x30
RD_DEPTH_OFF = 0x20          # GXSetZMode(no test, LEQUAL, no update)
#: Path of Radiance's own bits for the same blend and depth modes: shape flags (``draw_gs_shape_list``,
#: ``0x8006C2A4``) and particle emitter draw flags (emitter ``+6``, read at ``0x8014E954``)
SHAPE_ADDITIVE, SHAPE_SUBTRACTIVE, SHAPE_NO_DEPTH = 0x40, 0x80, 0x100
PARTICLE_ADDITIVE, PARTICLE_SUBTRACTIVE, PARTICLE_NO_DEPTH = 0x1000, 0x2000, 0x4000


def rd_material_word(material: gs_file.GsMaterial) -> int:
    return (material.unk0[0] << 8) | material.unk0[1]


def _por_draw_bits(word: int, additive: int, subtractive: int, no_depth: int) -> int:
    blend = word & RD_BLEND_MASK
    bits = additive if blend == RD_BLEND_ADD else subtractive if blend == RD_BLEND_SUBTRACT else 0
    return bits | (no_depth if word & RD_DEPTH_MASK == RD_DEPTH_OFF else 0)


def _blend_notes(materials: list[gs_file.GsMaterial]) -> list[str]:
    odd = sorted({rd_material_word(m) & RD_BLEND_MASK for m in materials} - {0, RD_BLEND_ADD, RD_BLEND_SUBTRACT})
    return [f"blend modes {[hex(b) for b in odd]} have no Path of Radiance flag; drawn alpha-blended"] if odd else []


def port_fe10_gs(data: bytes) -> bytes:
    """A Radiant Dawn effect ``.gs`` with its material blend bits moved to Path of Radiance's shape flags."""
    gs = gs_file.read_gs(data)
    bits = [_por_draw_bits(rd_material_word(m), SHAPE_ADDITIVE, SHAPE_SUBTRACTIVE, SHAPE_NO_DEPTH)
            for m in gs.materials]
    gs.materials = [replace(m, unk0=(0, 0)) for m in gs.materials]
    gs.chunk_lists = tuple([replace(c, flags=c.flags | bits[c.material_index]) for c in chunks]
                           for chunks in gs.chunk_lists)
    return gs_file.write_gs(gs)


def port_fe10_particle_blend(ga: bytes, materials: list[gs_file.GsMaterial]) -> bytes:
    """A ported ``.ga`` whose particle emitters carry their Radiant Dawn material's blend as draw flags.

    Radiant Dawn draws a particle with its material's blend; Path of Radiance reads only the emitter's
    draw flags, so without this an additive spark (black background, opaque alpha) draws as a dark square.
    """
    layout = A.read_particle_table_layout(ga)
    if layout is None:
        return ga
    out = bytearray(ga)
    for emitter in layout.emitters:
        if 0 <= emitter.material_index < len(materials):
            bits = _por_draw_bits(rd_material_word(materials[emitter.material_index]),
                                  PARTICLE_ADDITIVE, PARTICLE_SUBTRACTIVE, PARTICLE_NO_DEPTH)
            struct.pack_into(">H", out, emitter.record_offset + 6, emitter.draw_flags | bits)
    return bytes(out)


def port_fe10_effect_pack(pack: bytes, new_name: str, *, sound_map: dict[int, int] = DARK_MAGIC_SOUND_MAP,
                          known_sounds: Optional[set[int]] = None, end_code: Optional[int] = SPELL_END,
                          jump_code: Optional[int] = JUMP_TO_TARGET) -> PortResult:
    """A Radiant Dawn ``yme/`` pack as a Path of Radiance one named ``new_name``."""
    parts = effects.read_effect_pack(pack)
    effects.validate_pack(parts)
    by_ext = {name.rsplit(".", 1)[-1]: name for name in parts}
    bones = skeleton.read_skeleton_file(parts[by_ext["g"]]).bones
    ported = port_fe10_animation(parts[by_ext["ga"]], bones, sound_map=sound_map, known_sounds=known_sounds,
                                 end_code=end_code, jump_code=jump_code)
    materials = gs_file.read_gs(parts[by_ext["gs"]]).materials
    parts = effects.replace_part(parts, "ga", port_fe10_particle_blend(ported.data, materials))
    ported.notes.extend(_blend_notes(materials))
    parts = effects.replace_part(parts, "g", port_fe10_skeleton(parts[by_ext["g"]]))
    parts = effects.replace_part(parts, "gs", port_fe10_gs(parts[by_ext["gs"]]))
    parts = effects.rename_pack(parts, new_name)
    effects.validate_pack(parts)
    return PortResult(effects.build_effect_pack(parts), ported.notes)


# -- recolouring ---------------------------------------------------------------------------------
#
# A copy of an effect with another hue, so two items can share one spell's shape and timing and
# still look different. Colour comes from three places: the texture images, each material's colour
# (``color0``, multiplied with the texture; particle emitters draw with a material too) and the
# ``.ga`` colour tracks (footer slot 2, RGB565, replacing the material colour while they run).

GREY_SATURATION = 0.12


def shift_hue(rgb: tuple[int, int, int], hue: float, saturation: float = 1.0) -> tuple[int, int, int]:
    """``rgb`` with its hue set to ``hue`` (0-1) and saturation scaled; greys stay grey."""
    import colorsys
    h, s, v = colorsys.rgb_to_hsv(*(c / 255 for c in rgb))
    if s < GREY_SATURATION:
        return tuple(rgb)
    r, g, b = colorsys.hsv_to_rgb(hue, min(1.0, s * saturation), v)
    return round(r * 255), round(g * 255), round(b * 255)


def _shift_image(image, hue: float, saturation: float):
    import numpy as np
    from PIL import Image
    rgba = np.asarray(image.convert("RGBA")).astype(np.float32) / 255
    rgb, alpha = rgba[..., :3], rgba[..., 3:]
    hsv = np.asarray(Image.fromarray((rgb * 255).astype(np.uint8), "RGB").convert("HSV")).astype(np.float32) / 255
    coloured = hsv[..., 1] >= GREY_SATURATION
    hsv[..., 0] = np.where(coloured, hue, hsv[..., 0])
    hsv[..., 1] = np.where(coloured, np.minimum(1.0, hsv[..., 1] * saturation), hsv[..., 1])
    shifted = np.asarray(Image.fromarray((hsv * 255).round().astype(np.uint8), "HSV").convert("RGB"))
    out = np.concatenate((shifted, (alpha * 255).round().astype(np.uint8)), axis=-1)
    return Image.fromarray(out, "RGBA")


def _shift_tpl(data: bytes, hue: float, saturation: float) -> bytes:
    import io
    from . import tpl
    infos = tpl.read_tpl_image_info(io.BytesIO(data))
    images = tpl.read_tpl_images(io.BytesIO(data))
    for info, image in zip(infos, images):
        if tpl.format_name(info.format) in ("I4", "I8", "IA4", "IA8"):
            continue                                   # grey images take their colour from the material
        data = tpl.replace_image(data, info.index, _shift_image(image, hue, saturation))
    return data


def _rgb565(value: int) -> tuple[int, int, int]:
    return ((value >> 11 & 0x1F) * 255 // 31, (value >> 5 & 0x3F) * 255 // 63, (value & 0x1F) * 255 // 31)


def _to_rgb565(rgb: tuple[int, int, int]) -> int:
    r, g, b = rgb
    return (r * 31 // 255) << 11 | (g * 63 // 255) << 5 | b * 31 // 255


def _shift_colour_tracks(block: bytes, hue: float, saturation: float) -> bytes:
    out = bytearray(block)
    (count,) = struct.unpack_from(">H", out, 0)
    for offset in struct.unpack_from(f">{count}H", out, 8):
        if offset == 0xFFFF or offset + 4 > len(out):
            continue
        keys, _mode = struct.unpack_from(">HH", out, offset)
        for k in range(keys):
            at = offset + 4 + 4 * k + 2
            (value,) = struct.unpack_from(">H", out, at)
            struct.pack_into(">H", out, at, _to_rgb565(shift_hue(_rgb565(value), hue, saturation)))
    return bytes(out)


def recolor_effect_pack(pack: bytes, new_name: str, hue: float, saturation: float = 1.0) -> bytes:
    """A Path of Radiance effect pack renamed ``new_name`` with every coloured texel, material colour
    and colour-track key set to ``hue`` (0-1, saturation scaled by ``saturation``); greys are kept."""
    parts = effects.read_effect_pack(pack)
    by_ext = {name.rsplit(".", 1)[-1]: name for name in parts}
    gs = gs_file.read_gs(parts[by_ext["gs"]])
    gs.materials = [replace(m, color0=(*shift_hue(m.color0[:3], hue, saturation), m.color0[3]))
                    for m in gs.materials]
    parts = effects.replace_part(parts, "gs", gs_file.write_gs(gs))
    parts = effects.replace_part(parts, "tpl", _shift_tpl(parts[by_ext["tpl"]], hue, saturation))
    anim = A.read_animation_bytes(parts[by_ext["ga"]])
    if anim.footer is not None and anim.footer.blocks[2]:
        anim.footer.blocks[2] = _shift_colour_tracks(anim.footer.blocks[2], hue, saturation)
        layout = A.read_particle_table_layout(parts[by_ext["ga"]])
        ga = A.write_animation(anim)
        parts = effects.replace_part(parts, "ga", A.relocate_particle_table(ga, layout) if layout else ga)
    parts = effects.rename_pack(parts, new_name)
    effects.validate_pack(parts)
    return effects.build_effect_pack(parts)
