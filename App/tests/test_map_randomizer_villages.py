"""The FE9 PC Port map randomizer's Map Events villages: placeholder events, parked kits and spots."""
import os
import re
import unittest
from pathlib import Path

from fe_modding.formats import lz10, map_file, pak
from fe_modding.map_randomizer import villages as V

SAMPLE = '''# Decompiled from C99.cmb


# function 0 - A unit acts at a map location
@on_location(x=8, y=5, action="seize", name=None)
def func_0():
    set("gf_complete")
'''


class HouseClipTest(unittest.TestCase):
    def test_the_house_clip_reads_back(self):
        from fe_modding.formats import animation
        anim = animation.read_animation_bytes(V.house_clip())
        self.assertEqual([(g.bone_index, g.channel_mask) for g in anim.groups], [(1, 16)])
        self.assertEqual(anim.events, [animation.EventKey(frame=15, codes=(1807,))])


class PlaceholderTest(unittest.TestCase):
    def test_each_kit_gets_a_visit_and_a_burning_on_its_square(self):
        out = V.add_placeholders(SAMPLE)
        for k, (x, y) in enumerate(V.PLACEHOLDERS):
            flag = V.visit_flag(k)
            self.assertIn(f'@on_location(x={x}, y={y}, action="visit", name="{flag}")', out)
            self.assertIn(f'@on_location(x={x}, y={y}, action="destroy_house", name="{flag}")', out)
            self.assertIn(f'TalkEvent("MS_RNDVIL_{k + 1}")', out)
            self.assertIn(f'MindGetItem("IID_RNDVIL{k + 1}")', out)
        # the burning follows the event's square (the port moves it), not a fixed one
        self.assertEqual(out.count("BuildDestruction(EventGetX(), EventGetY())"), V.KITS)
        self.assertTrue(out.startswith(SAMPLE.rstrip("\n")))

    def test_the_kits_flags_are_registered_in_startup(self):
        # (a set() on an unregistered flag does nothing: the house stayed visitable after its visit)
        for source in (SAMPLE, SAMPLE + '\n\n@export\ndef Startup():\n    regist("x")\n'):
            out = V.add_placeholders(source)
            lines = out.splitlines()
            at = lines.index("def Startup():")
            body = lines[at + 1:at + 1 + V.KITS + 1]
            for k in range(V.KITS):
                self.assertIn(f'    regist("{V.visit_flag(k)}")', body)
            self.assertEqual(out.count("def Startup():"), 1)

    def test_placeholders_are_inside_the_game_tables_and_off_the_maps(self):
        self.assertEqual(len(V.PLACEHOLDERS), V.KITS)
        for x, y in V.PLACEHOLDERS:
            self.assertTrue(48 <= x < 64 and 48 <= y < 64)


def _members(path: Path):
    raw = lz10.decompress(path.read_bytes())
    entries = pak.read_pak_entries(raw)
    return entries, {e.name: pak.read_pak_file_content(raw, e) for e in entries}


@unittest.skipUnless(os.environ.get("FE9_EXTRACTED_FILES"), "set FE9_EXTRACTED_FILES to an extracted files/ directory")
class VillagesDiscTest(unittest.TestCase):
    def test_stefans_map_parks_his_stone_and_palm(self):
        files_dir = Path(os.environ["FE9_EXTRACTED_FILES"])
        raw = lz10.decompress(V.with_kits(files_dir, V.STEFAN_MAP, (files_dir / "zmap" / V.STEFAN_MAP / "map.cmp").read_bytes()))
        entries = pak.read_pak_entries(raw)
        files = {e.name: pak.read_pak_file_content(raw, e) for e in entries}
        data = map_file.read_map_bytes(files["map.bin"])
        names = [o.filename for o in data.build_desc]
        for _donor, _model, name in V.STEFAN_MARKER:
            self.assertIn(name, names)
            self.assertIn(f"{name}.gs", files)
            parked = [i for i in data.build_inst if data.build_desc[i.desc_index].filename == name]
            self.assertEqual([(i.x, i.y, i.x2, i.y2, i.end_x2, i.end_y2) for i in parked], [(*V.PARK, *V.PARK, *V.PARK)])

    def test_every_kit_house_has_its_animation(self):
        # (the visitable bits include 'animated': the game opens the house's .ga and crashes without one)
        files_dir = Path(os.environ["FE9_EXTRACTED_FILES"])
        for _script, map_name in V._chapter_maps(files_dir):
            if map_name in V.NO_VILLAGES:
                continue
            raw = V.with_kits(files_dir, map_name, (files_dir / "zmap" / map_name / "map.cmp").read_bytes())
            entries = pak.read_pak_entries(lz10.decompress(raw))
            names = {e.name for e in entries}
            data = map_file.read_map_bytes(pak.read_pak_file_content(lz10.decompress(raw), next(e for e in entries if e.name == "map.bin")))
            for o in data.build_desc:
                if o.flag_bits_c & 2:
                    self.assertIn(f"{o.filename}.ga", names, (map_name, o.filename))

    def test_spots_stay_inside_the_playable_area(self):
        files_dir = Path(os.environ["FE9_EXTRACTED_FILES"])
        for map_name, script in (("bmap03", "C03"), ("bmap19", "C20")):
            _e, files = _members(files_dir / "zmap" / map_name / "map.cmp")
            data = map_file.read_map_bytes(files["map.bin"])
            b, w, h = data.extra.grid_buffer, data.capacity.x_size, data.capacity.y_size
            found = V.map_spots(files_dir, map_name, [script])
            self.assertTrue(found, map_name)
            for x, y in found:  # (the doorstep and its house, two rows up)
                self.assertTrue(b <= x - 1 and x + 1 < w - b and b <= y - 2 and y < h - b, (map_name, x, y))

    @classmethod
    def setUpClass(cls):
        cls.files = Path(os.environ["FE9_EXTRACTED_FILES"])

    def kits_of(self, map_name):
        entries, files = _members(self.files / "zmap" / map_name / "map.cmp")
        before = len(map_file.read_map_bytes(files["map.bin"]).build_inst)
        V.add_kits(self.files, map_name, entries, files)
        data = map_file.read_map_bytes(files["map.bin"])
        self.assertEqual(len(data.build_inst), before + 3 * V.KITS)
        for e in entries:
            self.assertIn(e.name, files)
        return data, data.build_inst[before:]

    def test_kits_are_parked_three_by_two_with_a_visitable_house(self):
        for map_name in ("bmap05", "bmap10", "bmap21"):  # Crimea's own house, Gallia's, a Daein donor's
            data, kits = self.kits_of(map_name)
            for k in range(V.KITS):
                house, burnt, stone = kits[3 * k:3 * k + 3]
                for inst, size in ((house, (2, 1)), (burnt, (2, 1)), (stone, (0, 0))):
                    self.assertEqual((inst.x, inst.y, inst.angle), (*V.PARK, 0))
                    self.assertEqual((inst.end_x2 - inst.x2, inst.end_y2 - inst.y2), size)
                names = [data.build_desc[i.desc_index].filename for i in (house, burnt, stone)]
                self.assertTrue(names[0].startswith("house"), names)
                self.assertEqual(names[1:], [V.BURNT, V.DOORSTEP])
                self.assertEqual(data.build_desc[house.desc_index].flag_bits_c & V.VISITABLE, V.VISITABLE)

    def test_indoor_maps_get_no_kits(self):
        raw = (self.files / "zmap" / "bmap11" / "map.cmp").read_bytes()
        self.assertEqual(V.with_kits(self.files, "bmap11", raw), raw)

    def test_spots_keep_off_objects_units_and_events(self):
        spots = V.map_spots(self.files, "bmap02", ["C02"])
        self.assertTrue(spots)
        _e, files = _members(self.files / "zmap" / "bmap02" / "map.cmp")
        grid = map_file.terrain_grid(files["map.bin"])
        source = (self.files / "Scripts" / "C02.cmb").read_bytes()
        from fe_modding.formats.cmb import decompile, read_cmb
        events = {(int(a), int(b)) for a, b in
                  re.findall(r"@on_location\(x=(\d+), y=(\d+)", decompile(read_cmb(source), "C02.cmb")[0])}
        for x, y in spots:
            squares = [(x + i, y - j) for i in (-1, 0, 1) for j in (1, 2)] + [(x, y)]
            self.assertFalse(set(squares) & events)
            self.assertTrue(all(grid[sx][sy] not in V.STORY_TERRAIN for sx, sy in squares))

    def test_village_script_compiles(self):
        out = V.village_script((self.files / "Scripts" / "C05.cmb").read_bytes(), "C05")
        self.assertGreater(len(out), (self.files / "Scripts" / "C05.cmb").stat().st_size)


if __name__ == "__main__":
    unittest.main()


@unittest.skipUnless(os.environ.get("FE9_EXTRACTED_FILES") and os.environ.get("FE10_EXTRACTED_FILES"),
                     "set FE9_EXTRACTED_FILES and FE10_EXTRACTED_FILES to extracted files/ directories")
class RdKitTest(unittest.TestCase):
    def test_indoor_radiant_dawn_maps_get_no_village(self):
        rd = Path(os.environ["FE10_EXTRACTED_FILES"])
        self.assertTrue(V.rd_indoor(rd, "bmap0108"))   # castle pieces, outdoor weather
        self.assertTrue(V.rd_indoor(rd, "bmap0203"))   # weather 14
        self.assertFalse(V.rd_indoor(rd, "bmap0202"))  # the Crimean village

    def test_a_radiant_dawn_map_gets_parked_kits_and_spots(self):
        from fe_modding.map_randomizer import rd_maps as R
        rd = Path(os.environ["FE10_EXTRACTED_FILES"])
        converted = R.convert_map((rd / "zmap" / "bmap0105" / "map.cmp").read_bytes(), "bmap0105", "rd0105")
        out = V.with_rd_kits(rd, converted)
        raw = lz10.decompress(out)
        files = {e.name: pak.read_pak_file_content(raw, e) for e in pak.read_pak_entries(raw)}
        data = map_file.read_map_bytes(files["map.bin"])
        names = [o.filename for o in data.build_desc]
        house = data.build_desc[names.index(V.RD_HOUSE[1])]
        # the names the port looks for, the house visitable, each piece parked twice
        self.assertTrue(V.RD_HOUSE[1].startswith("house") and V.RD_BURNT[1].startswith("des_house")
                        and V.RD_DOORSTEP[1].startswith("stone"))
        self.assertEqual(house.flag_bits_c & V.VISITABLE, V.VISITABLE)
        # visitable means animated too (flags word 0x200): the game opens the house's .ga, so it must be there
        self.assertEqual(files[f"{V.RD_HOUSE[1]}.ga"], V.house_clip())
        for _source, name in (V.RD_HOUSE, V.RD_BURNT, V.RD_DOORSTEP):
            self.assertIn(f"{name}.gs", files)
            parked = [i for i in data.build_inst if data.build_desc[i.desc_index].filename == name and (i.x, i.y) == V.PARK]
            self.assertEqual(len(parked), V.KITS)
