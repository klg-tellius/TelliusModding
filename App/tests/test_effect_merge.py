import io
import struct
import unittest

from PIL import Image

from fe_modding.formats import animation as A
from fe_modding.formats import effect_merge as M
from fe_modding.formats import gs_file, skeleton, tpl


def _bone(name, parent, sibling, child):
    return skeleton.Bone(name, parent, (sibling, child, 0), tuple([0.0] * 12 + [1.0] * 3 + [0.0] * 40), (0, 1))


def _skeleton(names_roots: list[str]) -> bytes:
    """Roots chained as siblings, each with no children."""
    n = len(names_roots)
    bones = [_bone(name, -1, i + 1 if i + 1 < n else -1, -1) for i, name in enumerate(names_roots)]
    bones = [skeleton.Bone(b.name, b.parent_index, b.unknown_ints, b.unknown_floats, (i, 1)) for i, b in enumerate(bones)]
    return skeleton.write_skeleton_file(skeleton.SkeletonFile("root", bones))


def _gs(positions: int, display: bytes, frac: int = 4) -> bytes:
    material = gs_file.GsMaterial("m", (0, 0), 0, (204, 204, 204, 0), (0, 0, 0, 255), (0, 0, 0, 0),
                                  [gs_file.GsTexture((1, 0), 0, (257, 0, 0, 0, 0), 1.0, 1.0, 0)])
    mesh = gs_file.GsMesh("mesh", (0.0, 0.0, 0.0), (1.0, 1.0, 1.0), 0)
    shape = gs_file.GsChunk(0, 0x7800, 0, 0, 0, 0x4600, display + bytes(-len(display) % 32))
    gs = gs_file.GsFile("root", 0x20040723, 0, (0.0, 0.0, 0.0), (1.0, 1.0, 1.0), frac, 6, 10,
                        positions=[(i, i, i) for i in range(positions)], normals=[(0, 64, 0)] * positions,
                        uvs=[(0, 0)] * positions, materials=[material], meshes=[mesh], chunk_lists=([], [], [shape]))
    return gs_file.write_gs(gs)


def _strip(*indices: int) -> bytes:
    return bytes([M.STRIP_MAGIC]) + struct.pack(">H", len(indices)) + b"".join(
        struct.pack(">HHH", i, i, i) for i in indices)


class EffectMergeTests(unittest.TestCase):
    def test_skeleton_chains_roots_and_moves_links(self):
        merged = skeleton.read_skeleton_file(M.merge_skeletons(_skeleton(["a", "b"]), _skeleton(["a", "c"])))
        self.assertEqual([b.name for b in merged.bones], ["a", "b", "x_a", "c"])
        self.assertEqual([b.unknown_ints[0] for b in merged.bones], [1, 2, 3, -1])
        self.assertEqual([b.unknown_shorts[0] for b in merged.bones], [0, 1, 2, 3])

    def test_gs_moves_indices_materials_and_bones(self):
        base = _gs(3, _strip(0, 1, 2))
        extra = _gs(3, _strip(0, 1, 2), frac=5)
        merged = gs_file.read_gs(M.merge_gs(base, extra, bone_offset=2, texture_offset=4))
        self.assertEqual(len(merged.positions), 6)
        self.assertEqual(merged.pos_frac, 4)
        self.assertEqual(merged.positions[4], (0, 0, 0))          # (1,1,1) at frac 5 is 0.5 -> rounds at frac 4
        shape = merged.chunk_lists[2][1]
        self.assertEqual((shape.material_index, shape.bone, shape.mesh_index), (1, 2, 1))
        self.assertEqual(struct.unpack_from(">HHH", shape.display_list, 3), (3, 3, 3))
        self.assertEqual(merged.materials[1].textures[0].tex_id, 4)

    def test_tpl_keeps_each_image_and_its_wrap(self):
        one = tpl.build_tpl([(Image.new("RGBA", (8, 8), (255, 0, 0, 255)), tpl.FORMAT_RGB5A3)], wrap=2)
        two = tpl.build_tpl([(Image.new("RGBA", (16, 8), (0, 0, 255, 255)), tpl.FORMAT_RGB5A3)], wrap=1)
        data = M.concat_tpl(one, two)
        infos = tpl.read_tpl_image_info(io.BytesIO(data))
        self.assertEqual([(i.width, i.wrap_s) for i in infos], [(8, 2), (16, 1)])
        images = tpl.read_tpl_images(io.BytesIO(data))
        source = tpl.read_tpl_images(io.BytesIO(two))[0]
        self.assertEqual(images[1].tobytes(), source.tobytes())

    def test_material_tracks_round_trip(self):
        tracks = {0: A.MaterialTrack(0, ((0, 0), (10, 255))), 2: A.MaterialTrack(1, ((5, 128),))}
        self.assertEqual(A.read_material_tracks(M.write_material_tracks(tracks, 3)), tracks)

    def test_particle_table_follows_the_merge(self):
        # the base's particle block moves when the extra's curves are added; its pointers must move with it
        from tests.test_effect_port import _bones, sample_rd_ga
        from fe_modding.formats import effect_port as P
        base = P.port_fe10_animation(sample_rd_ga(), _bones(), sound_map={}).data
        merged = M.merge_animations(base, base, bone_offset=len(_bones()), base_materials=3, extra_materials=3)
        old, new = A.read_particle_table_layout(base), A.read_particle_table_layout(merged)
        self.assertNotEqual(new.block_offset, old.block_offset)
        self.assertEqual(new.emitters[0].name_path, old.emitters[0].name_path)
        curve = A.read_particle_curve(merged, new.emitters[0], 0)
        self.assertEqual(A.read_particle_curve_keys(merged, new.emitters[0], curve),
                         A.read_particle_curve_keys(base, old.emitters[0], A.read_particle_curve(base, old.emitters[0], 0)))

    def test_negative_delay_keeps_the_state_at_frame_zero(self):
        self.assertEqual(M._shift_keys([(0, 0), (10, 100), (30, 255)], -20), [(0, 100), (10, 255)])


if __name__ == "__main__":
    unittest.main()
