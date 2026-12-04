import io
import struct
import unittest

from PIL import Image

from fe_modding.formats import animation as A
from fe_modding.formats import effect_port as P
from fe_modding.formats import effects, gs_file, skeleton, tpl


def _rd_base() -> bytes:
    """A footer-less animation with one rotate curve on bone 0, marked as Radiant Dawn's."""
    anim = A.GaAnimation(
        header=A.GaHeader((0, 0, 0, 0x11, 0, 0, 60, 0, 0, 0, 0, 0)),
        groups=[A.BoneGroup(0, A.MASK_ROTATE, 0, 1)],
        curves=[A.AnimCurve(0, 3, 0, 10, [A.Keyframe(0, 0), A.Keyframe(10, 90)])])
    data = bytearray(A.write_animation(anim))
    data[8] = 1
    return bytes(data)


def _particle_block(base: int) -> bytes:
    """One emitter whose file-absolute pointers assume the block starts at ``base``."""
    record = base + 8
    stages = record + 0x34
    ranges = stages + 12
    curves = ranges + 8
    keys = curves + 12
    name = keys + 8
    block = bytearray(name - base + len(b"|root|\0"))
    struct.pack_into(">IHH", block, 0, 0x12345678, 0, 1)
    struct.pack_into(">IHHHhH", block, 8, name, 0, 4, 0, 1, 0x0004)
    struct.pack_into(">6h", block, 8 + 0x0E, 64, 64, 64, 64, 64, 64)
    struct.pack_into(">hHH", block, 8 + 0x1A, 0, 0, 1)
    struct.pack_into(">4I", block, 8 + 0x20, stages, ranges, curves, keys)
    struct.pack_into(">Hhhhhh", block, stages - base, 0, 2, 12, 64, 128, -64)
    struct.pack_into(">4H", block, ranges - base, 0, 0, 0, 1)
    struct.pack_into(">HBBHHI", block, curves - base, 0, 6, 0, 10, 2, 0)
    struct.pack_into(">HhHh", block, keys - base, 0, 64, 10, 128)
    block[name - base:] = b"|root|\0"
    return bytes(block)


def _track_block(index_word: int, keys: list[tuple[int, int]]) -> bytes:
    """A one-track key table: count 1, pad, runtime word, one offset, then the track."""
    head = struct.pack(">HHIH", 1, 0, 0, 12) + b"\0\0"
    track = struct.pack(">HH", len(keys), index_word) + b"".join(struct.pack(">hh", f, v) for f, v in keys)
    return head + track


def sample_rd_ga() -> bytes:
    data = _rd_base()
    data = A.fe10_set_footer_block(data, 5, A.write_fe10_event_block([
        A.Fe10EventKey(1, ((2220, 0),)), A.Fe10EventKey(45, ((1, 0),)),
        A.Fe10EventKey(50, ((0, 0),)), A.Fe10EventKey(70, ((5, 0), (157, 12288)))]))
    data = A.fe10_set_footer_block(data, 6, _track_block(0, [(0, 0), (20, 255)]))
    data = A.fe10_set_footer_block(data, 0, _track_block(1, [(44, 0), (45, 1)]))
    data = A.fe10_set_footer_block(data, 9, _track_block(0, [(0, 0), (60, 64)]))
    base = len(data) + (-len(data) % 4)
    return A.fe10_set_footer_block(data, 13, _particle_block(base))


def _bones() -> list[skeleton.Bone]:
    floats = [0.0] * 55
    floats[12:15] = [1.0, 2.0, 1.0]  # value-block scale X/Y/Z
    return [skeleton.Bone(f"bone{i}", i - 1, (-1, -1, 0), tuple(floats), (16 * i, 0)) for i in range(2)]


def _purple_tpl() -> bytes:
    """A one-image RGB5A3 TPL filled with purple."""
    return tpl.build_tpl([(Image.new("RGBA", (8, 8), (200, 0, 200, 255)), tpl.FORMAT_RGB5A3)])


def sample_rd_gs() -> bytes:
    """Three materials as Radiant Dawn flags them (blended, additive, the 0x5008 'hole') and one shape each."""
    def material(name, word):
        return gs_file.GsMaterial(name, (word >> 8, word & 0xFF), 0, (204, 204, 204, 0), (0, 0, 0, 255), (0, 0, 0, 0),
                                  [gs_file.GsTexture((1, 0), 0, (257, 0, 0, 0, 0), 1.0, 1.0, 0)])
    shapes = [gs_file.GsChunk(None, 0x7800, i, 0, 0, 0x4600, bytes(32)) for i in range(3)]
    gs = gs_file.GsFile("root", 0x20040723, 0, (0.0, 0.0, 0.0), (1.0, 1.0, 1.0), 0, 0, 0,
                        materials=[material("spiral", 0x1008), material("glow", 0x3428), material("hole", 0x5008)],
                        chunk_lists=([], [], shapes))
    return gs_file.write_gs(gs)


class EffectPortTests(unittest.TestCase):
    def test_sample_is_radiant_dawn(self):
        data = sample_rd_ga()
        self.assertTrue(A.is_fe10_animation(data))
        self.assertIsNotNone(A.read_particle_table_layout(data))

    def test_footer_becomes_nine_slots(self):
        result = P.port_fe10_animation(sample_rd_ga(), _bones(), sound_map=P.DARK_MAGIC_SOUND_MAP)
        self.assertFalse(A.is_fe10_animation(result.data))
        anim = A.read_animation_bytes(result.data)
        self.assertEqual(anim.footer.order, [0, 1, 8])
        self.assertEqual(anim.material_alphas()[0].keys, ((0, 0), (20, 255)))
        self.assertTrue(any("slot 9" in note for note in result.notes))

    def test_events_translated(self):
        result = P.port_fe10_animation(sample_rd_ga(), _bones(), sound_map=P.DARK_MAGIC_SOUND_MAP)
        events = [(e.frame, e.codes) for e in A.read_animation_bytes(result.data).events]
        self.assertEqual(events, [(0, (P.JUMP_TO_TARGET,)), (1, (2180,)), (45, (1,)), (50, (0,)),
                                  (70, (P.SPELL_END,))])
        self.assertTrue(any("157" in note for note in result.notes))

    def test_map_effect_without_end_code(self):
        result = P.port_fe10_animation(sample_rd_ga(), _bones(), sound_map={}, end_code=None)
        codes = [c for e in A.read_animation_bytes(result.data).events for c in e.codes]
        self.assertNotIn(P.SPELL_END, codes)
        self.assertIn(2220, codes)

    def test_unknown_sound_dropped(self):
        result = P.port_fe10_animation(sample_rd_ga(), _bones(), sound_map={}, known_sounds={2180})
        codes = [c for e in A.read_animation_bytes(result.data).events for c in e.codes]
        self.assertNotIn(2220, codes)

    def test_particle_pointers_follow_the_block(self):
        source = sample_rd_ga()
        old = A.read_particle_table_layout(source)
        result = P.port_fe10_animation(source, _bones(), sound_map={})
        new = A.read_particle_table_layout(result.data)
        self.assertEqual(len(new.emitters), 1)
        self.assertEqual(new.emitters[0].name_path, old.emitters[0].name_path)
        delta = new.block_offset - old.block_offset
        self.assertEqual(new.emitters[0].keys_offset, old.emitters[0].keys_offset + delta)
        self.assertEqual(
            A.read_particle_curve_keys(result.data, new.emitters[0], A.read_particle_curve(result.data, new.emitters[0], 0)),
            A.read_particle_curve_keys(source, old.emitters[0], A.read_particle_curve(source, old.emitters[0], 0)))

    def test_visibility_becomes_scale_curves(self):
        result = P.port_fe10_animation(sample_rd_ga(), _bones(), sound_map={})
        anim = A.read_animation_bytes(result.data)
        self.assertEqual([g.bone_index for g in anim.groups], [0, 1])
        self.assertEqual(anim.groups[1].channel_mask, A.MASK_SCALE)
        scale_y = next(c for c in anim.curves if c.bone_index == 1 and c.channel == 1)
        self.assertEqual([(k.frame, c) for k, c in zip(scale_y.keyframes, map(scale_y.scaled_value, scale_y.keyframes))],
                         [(44, 0.0), (45, 2.0)])
        rotate = next(c for c in anim.curves if c.bone_index == 0)
        self.assertEqual([k.value for k in rotate.keyframes], [0, 90])

    def test_held_visibility_keeps_state_until_next_key(self):
        curves = P._visibility_curves(0, [(0, 1), (30, 0)], (1.0, 1.0, 1.0))
        self.assertEqual([(k.frame, curves[0].scaled_value(k)) for k in curves[0].keyframes],
                         [(0, 1.0), (29, 1.0), (30, 0.0)])

    def test_skeleton_numbering(self):
        skel = skeleton.SkeletonFile("root", _bones())
        ported = skeleton.read_skeleton_file(P.port_fe10_skeleton(skeleton.write_skeleton_file(skel)))
        self.assertEqual([b.unknown_shorts[0] for b in ported.bones], [0, 1])

    def test_rejects_por_animation(self):
        data = bytearray(_rd_base())
        data[8] = 0
        with self.assertRaises(P.EffectPortError):
            P.port_fe10_animation(bytes(data), _bones(), sound_map={})

    def test_material_blend_bits_become_shape_flags(self):
        gs = gs_file.read_gs(P.port_fe10_gs(sample_rd_gs()))
        self.assertEqual([m.unk0 for m in gs.materials], [(0, 0)] * 3)
        # 0x1008 blended; 0x3428 additive without depth test; 0x5008 subtractive
        self.assertEqual([c.flags for c in gs.chunk_lists[2]], [0x7800, 0x7940, 0x7880])

    def test_particles_take_their_material_blend(self):
        ga = P.port_fe10_animation(sample_rd_ga(), _bones(), sound_map={}).data
        materials = gs_file.read_gs(sample_rd_gs()).materials
        emitter = A.read_particle_table_layout(ga).emitters[0]
        for index, expected in ((0, 0), (1, P.PARTICLE_ADDITIVE | P.PARTICLE_NO_DEPTH), (2, P.PARTICLE_SUBTRACTIVE)):
            chosen = [materials[index]] * (emitter.material_index + 1)
            ported = A.read_particle_table_layout(P.port_fe10_particle_blend(ga, chosen)).emitters[0]
            self.assertEqual(ported.draw_flags, emitter.draw_flags | expected)

    def test_texture_records_kept(self):
        # Radiant Dawn anchors the texture matrix at (0, 1) like Path of Radiance (Carreau's quarter balls)
        before = gs_file.read_gs(sample_rd_gs()).materials
        after = gs_file.read_gs(P.port_fe10_gs(sample_rd_gs())).materials
        self.assertEqual([m.textures for m in after], [m.textures for m in before])

    def test_shift_hue_keeps_greys(self):
        self.assertEqual(P.shift_hue((204, 204, 204), 0.0), (204, 204, 204))
        self.assertEqual(P.shift_hue((204, 0, 204), 0.0), (204, 0, 0))

    def test_recolor_pack(self):
        skel = skeleton.write_skeleton_file(skeleton.SkeletonFile("root", _bones()))
        pack = effects.build_effect_pack({"EID_A.g": skel, "EID_A.ga": A.write_animation(A.read_animation_bytes(
            P.port_fe10_animation(sample_rd_ga(), _bones(), sound_map={}).data)),
            "EID_A.gs": P.port_fe10_gs(sample_rd_gs()), "EID_A.tpl": _purple_tpl()})
        parts = effects.read_effect_pack(P.recolor_effect_pack(pack, "EID_B", hue=0.0))
        self.assertEqual(sorted(parts), ["EID_B.g", "EID_B.ga", "EID_B.gs", "EID_B.tpl"])
        image = tpl.read_tpl_images(io.BytesIO(parts["EID_B.tpl"]))[0].convert("RGB")
        r, g, b = image.getpixel((0, 0))
        self.assertGreater(r, 150)
        self.assertLess(b, 40)

    def test_pack_is_renamed(self):
        skel = skeleton.write_skeleton_file(skeleton.SkeletonFile("root", _bones()))
        pack = effects.build_effect_pack({"EID_K_WORM.g": skel, "EID_K_WORM.ga": sample_rd_ga(),
                                          "EID_K_WORM.gs": sample_rd_gs(), "EID_K_WORM.tpl": b"tpl"})
        result = P.port_fe10_effect_pack(pack, "EID_RD_K_WORM")
        parts = effects.read_effect_pack(result.data)
        self.assertEqual(sorted(parts), ["EID_RD_K_WORM.g", "EID_RD_K_WORM.ga", "EID_RD_K_WORM.gs",
                                         "EID_RD_K_WORM.tpl"])
        self.assertFalse(A.is_fe10_animation(parts["EID_RD_K_WORM.ga"]))
        self.assertEqual(gs_file.read_gs(parts["EID_RD_K_WORM.gs"]).materials[1].unk0, (0, 0))


if __name__ == "__main__":
    unittest.main()
