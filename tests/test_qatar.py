"""Unit tests for the Qatar pipeline: projection scale, raster reader, census parsing, units, check gate."""

import math
import struct
import unittest

from pipeline.build import BUILDERS
from pipeline.build.units import median_age, ratio
from pipeline.build.world import LandMask, short_name
from pipeline.sources.qa_osm_land import clip_ring
from pipeline.check import Report, check_lenses, check_nation, check_states
from pipeline.core.geo import MAP_SCALE, QA_ALBERS, Albers, MapProjection
from pipeline.core.hexgrid import HexGrid
from pipeline.sources import BY_ID
from pipeline.sources._raster import read_window
from pipeline.sources.qa_census2020 import MUNICIPALITIES, zone_table
from pipeline.sources.qa_osm_hot import gpkg_lines


def tiff_u16(width, height, values):
    """A little-endian, uncompressed, one-strip 16-bit TIFF with a ModelPixelScale and a ModelTiepoint."""
    data = struct.pack(f"<{width * height}H", *values)
    entries = [
        (256, 3, 1, width), (257, 3, 1, height), (258, 3, 1, 16), (259, 3, 1, 1), (273, 4, 1, 0), (277, 3, 1, 1),
        (278, 3, 1, height), (279, 4, 1, len(data)), (339, 3, 1, 1),
    ]
    n = len(entries) + 2
    ifd_len = 2 + 12 * n + 4
    base = 8 + ifd_len
    ext = struct.pack("<3d", 0.001, 0.001, 0.0) + struct.pack("<6d", 0, 0, 0, 51.0, 26.0, 0)
    entries = [(t, ty, c, base + len(ext) if t == 273 else v) for t, ty, c, v in entries]
    out = struct.pack("<2sHI", b"II", 42, 8) + struct.pack("<H", n)
    for t, ty, c, v in entries:
        out += struct.pack("<HHII", t, ty, c, v)
    out += struct.pack("<HHII", 33550, 12, 3, base) + struct.pack("<HHII", 33922, 12, 6, base + 24)
    out += struct.pack("<I", 0) + ext + data
    return out


class ProjectionTests(unittest.TestCase):
    def test_roundtrip_and_scale(self):
        a = Albers(**QA_ALBERS)
        x0, y0 = a(50.6, 24.35)
        proj = MapProjection(x0, a(50.6, 26.25)[1], 0.0)
        x, y = proj(51.5, 25.3)
        lon, lat = proj.inverse(x, y)
        self.assertAlmostEqual(lon, 51.5, places=5)
        self.assertAlmostEqual(lat, 25.3, places=5)
        # 0.1 degree of latitude is 11.1 real km = 11.1 * MAP_SCALE map km
        y2 = proj(51.5, 25.4)[1]
        self.assertAlmostEqual(abs(y - y2) / MAP_SCALE, 11.12, delta=0.1)

    def test_hex_is_four_tenths_of_a_kilometre(self):
        grid = HexGrid.covering(100.0, 100.0, 5.0)
        self.assertAlmostEqual(grid.radius / MAP_SCALE, 0.4)


class RasterTests(unittest.TestCase):
    def test_read_window_strip(self):
        values = list(range(12))
        w = read_window(tiff_u16(4, 3, values), 1, 1, 3, 3)
        self.assertEqual(w["rows"], [[5, 6], [9, 10]])
        self.assertAlmostEqual(w["geo"]["lon0"], 51.001)
        self.assertAlmostEqual(w["geo"]["lat_top"], 25.999)


class CensusTests(unittest.TestCase):
    def test_zone_table_keeps_zone_rows(self):
        rows = [["Zone", "x"], [None, None, "Total"], [45, "Old Airport", 26119, 50655, 76774, "x"], [None, "n"]]
        self.assertEqual(zone_table(rows, [2, 3, 4]), {45: [26119.0, 50655.0, 76774.0]})

    def test_eight_municipalities(self):
        self.assertEqual(len(MUNICIPALITIES), 8)


class UnitTests(unittest.TestCase):
    def test_median_age_interpolates(self):
        groups = [0, 0, 0, 0, 0, 0, 100, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]  # everyone aged 25 to 29
        self.assertAlmostEqual(median_age(groups), 27.5)
        self.assertIsNone(median_age([None] * 17))

    def test_ratio_none(self):
        self.assertIsNone(ratio(None, 3))
        self.assertIsNone(ratio(3, 0))
        self.assertEqual(ratio(1, 4), 0.25)


class CoastTests(unittest.TestCase):
    def test_land_mask_even_odd(self):
        square = [[(10, 10), (30, 10), (30, 30), (10, 30)]]
        hole = [[(10, 10), (30, 10), (30, 30), (10, 30)], [(18, 18), (22, 18), (22, 22), (18, 22)]]
        m = LandMask([square], 40, 40, 0.5)
        self.assertEqual(m.locate(20, 20), 1)
        self.assertEqual(m.locate(5, 5), -1)
        h = LandMask([hole], 40, 40, 0.5)
        self.assertEqual(h.locate(20, 20), -1)
        self.assertEqual(h.locate(12, 12), 1)

    def test_clip_ring_to_window(self):
        ring = [(-5, -5), (5, -5), (5, 5), (-5, 5), (-5, -5)]
        out = clip_ring(ring, 0, 0, 10, 10)
        xs = [p[0] for p in out]
        self.assertGreaterEqual(min(xs), 0)
        self.assertEqual(out[0], out[-1])

    def test_short_name_cuts_between_parts_only(self):
        name = "Fereej Al Soudan - Al Waab - Al Aziziya - New Fereej Al Ghanim"
        s = short_name(name)
        self.assertTrue(name.startswith(s))
        self.assertLessEqual(len(s), 28)
        self.assertEqual(short_name("Mushaireb"), "Mushaireb")


class GpkgTests(unittest.TestCase):
    def test_linestring_blob(self):
        wkb = struct.pack("<BII", 1, 2, 2) + struct.pack("<4d", 51.0, 25.0, 51.1, 25.1)
        blob = b"GP" + bytes([0, 1]) + struct.pack("<i", 4326) + wkb  # flags 1: little endian, no envelope
        self.assertEqual(gpkg_lines(blob), [[(51.0, 25.0), (51.1, 25.1)]])


class RegistryTests(unittest.TestCase):
    def test_sources_and_builders_registered(self):
        self.assertGreaterEqual(len(BY_ID), 12)
        self.assertTrue(all(s.startswith(("qa_", "energy_")) for s in BY_ID))
        for name in ("world", "grids", "units", "lenses", "infrastructure", "energy", "wonders", "catalog"):
            self.assertIn(name, BUILDERS)

    def test_no_polish_leftovers(self):
        for s in BY_ID.values():
            self.assertNotIn("Poland", s.info.description)


class CheckTests(unittest.TestCase):
    def test_states_must_add_up(self):
        r = Report(quiet=True)
        check_states(r, [{"fips": "01", "abbr": "DA", "name": "A", "population": 5, "area_km2": 1.0}], None)
        self.assertTrue(r.failed)

    def test_nation_needs_census_total(self):
        r = Report(quiet=True)
        check_nation(r, {"vintage": "v", "year": 2020, "nation": {"population": 1}, "home": {}, "stats": []})
        self.assertTrue(r.failed)

    def test_lens_values_must_match_grid(self):
        r = Report(quiet=True)
        lens = {"id": "a", "group": "g", "name": "A", "unit": "u", "format": "int", "scale": "linear", "domain": [0, 1],
                "ramp": ["#000000", "#ffffff"], "source": "s", "description": "d", "values": [1, 2], "method": "m", "note": "n"}
        check_lenses(r, {"vintage": "v", "groups": [{"id": "g", "name": "G"}], "lenses": [lens]},
                     {"n": 3, "owner": [0, 0, 0]}, {"s"})
        self.assertTrue(r.failed)


if __name__ == "__main__":
    unittest.main()
