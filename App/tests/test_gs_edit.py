import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fe_modding.formats import gs_edit, lz10, pak
from fe_modding.formats import model as gs_model

POR_FILES = os.environ.get("FE9_EXTRACTED_FILES")


class StripTests(unittest.TestCase):
    def test_triangles_keep_the_strip_winding(self):
        self.assertEqual(gs_edit.triangles("abcde"), [("a", "b", "c"), ("c", "b", "d"), ("c", "d", "e")])
        self.assertEqual(gs_edit.triangles("ab"), [])

    def test_strips_encode_as_gx_commands_padded_to_32(self):
        data = gs_edit.encode_strips([[b"\x01\x02", b"\x03\x04", b"\x05\x06"]])
        self.assertEqual(data[:9], bytes([0x98, 0, 3, 1, 2, 3, 4, 5, 6]))
        self.assertEqual(len(data), 32)
        self.assertFalse(any(data[9:]))

    def test_follows_sums_the_weights_on_the_bones(self):
        vertex = gs_model.StripVertex((0, 0, 0), (0, 1, 0), (0, 0), None, None, [3, 4, 9], [0.3, 0.3, 0.4])
        self.assertTrue(gs_edit.follows(vertex, {3, 4}))
        self.assertFalse(gs_edit.follows(vertex, {9}))


@unittest.skipUnless(POR_FILES, "set FE9_EXTRACTED_FILES to an extracted files/ directory")
class TigerTailTests(unittest.TestCase):
    """The martial-arts pack's edit: the human-form tiger without its tail (bones Tail1-Tail5)."""

    def test_dropping_the_tail_leaves_the_rest(self):
        raw = (Path(POR_FILES) / "zu" / "tig1" / "tig1_no.pak").read_bytes()
        entries = pak.read_pak_entries(raw)
        gs = next(pak.read_pak_file_content(raw, e) for e in entries if e.name == "tig1.gs")
        tail = {28, 29, 30, 31, 32}

        def on_tail(_chunk, tri):
            return all(gs_edit.follows(v, tail) for v in tri)

        out, dropped = gs_edit.drop_triangles(gs, on_tail)
        self.assertEqual(dropped, {5: 192})
        before, after = gs_model.read_model_bytes(gs).chunks, gs_model.read_model_bytes(out).chunks
        for index, (old, new) in enumerate(zip(before, after)):
            old_tris = sum(len(gs_edit.triangles(s)) for s in old.strips)
            new_tris = sum(len(gs_edit.triangles(s)) for s in new.strips)
            self.assertEqual(old_tris - new_tris, dropped.get(index, 0), index)
        self.assertEqual(gs_edit.drop_triangles(out, on_tail)[1], {})
        self.assertEqual(gs_edit.drop_triangles(gs, lambda _c, _t: False), (gs, {}))

    def test_map_tiger_tail(self):
        raw = lz10.decompress((Path(POR_FILES) / "ymu" / "tiger" / "pack.cmp").read_bytes())
        gs = next(pak.read_pak_file_content(raw, e) for e in pak.read_pak_entries(raw) if e.name == "body.gs")
        tail = {19, 20, 21, 22, 23, 24}
        _out, dropped = gs_edit.drop_triangles(gs, lambda _c, tri: all(gs_edit.follows(v, tail) for v in tri))
        self.assertEqual(sum(dropped.values()), 67)


if __name__ == "__main__":
    unittest.main()
