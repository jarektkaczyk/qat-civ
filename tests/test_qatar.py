"""Unit tests for the Qatar pipeline: projection scale, raster reader, census parsing, units, check gate."""

import math
import struct
import unittest

from pipeline.build import BUILDERS
import json
from pathlib import Path

from pipeline.build.units import census_change, median_age, ratio
from pipeline.build.world import LandMask, short_name
from pipeline.sources.qa_osm_land import clip_ring
from pipeline.check import Report, check_lenses, check_nation, check_states
from pipeline.core.geo import MAP_SCALE, QA_ALBERS, Albers, MapProjection
from pipeline.core.hexgrid import HexGrid
from pipeline.sources import BY_ID
from pipeline.sources._raster import read_window
from pipeline.sources.qa_census2020 import MUNICIPALITIES, zone_table
from pipeline.sources.qa_npc_population import figure, monthly
from pipeline.sources.qa_osm_hot import gpkg_lines
from pipeline.sources.qa_portal import lfs_population, municipality_areas, municipality_totals

WEB = Path(__file__).resolve().parent.parent / "web" / "data"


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


class PopulationSourceTests(unittest.TestCase):
    def test_figure_reads_any_thousands_separator(self):
        self.assertEqual(figure("3,370,611"), 3370611)
        self.assertEqual(figure("3.143,854"), 3143854)
        self.assertEqual(figure("2.972.215"), 2972215)
        self.assertIsNone(figure(""))

    def test_monthly_keeps_population_rows_in_month_order(self):
        items = [
            {"IndicatorType": "Population", "Year": "2026", "Month": "3", "Value": "3,370,611"},
            {"IndicatorType": "Population", "Year": "2025", "Month": "12", "Value": "3,214,609"},
            {"IndicatorType": "Population", "Year": "2026", "Month": "10", "Value": ""},
            {"IndicatorType": "CPI", "Year": "2026", "Month": "9", "Value": "107.5"},
        ]
        self.assertEqual(monthly(items), [{"month": "2025-12", "population": 3214609},
                                          {"month": "2026-03", "population": 3370611}])

    def test_lfs_takes_the_newest_complete_year(self):
        names = ["Doha", "Al Rayyan", "Al Wakra", "Umm Salal", "Al Khor", "Al Shamal", "Al Daayen", "Al Sheehaniya"]
        rows = [{"year": "2024", "municipality": n, "indicator": "Population", "count": 10} for n in names]
        rows += [{"year": "2025", "municipality": n, "indicator": "Population", "count": 20} for n in names]
        rows += [{"year": "2026", "municipality": "Doha", "indicator": "Population", "count": 30},
                 {"year": "2025", "municipality": "Doha", "indicator": "Employed", "count": 5}]
        year, pop = lfs_population(rows)
        self.assertEqual(year, 2025)
        self.assertEqual(pop["QAT006"], 20)
        self.assertEqual(len(pop), 8)

    def test_municipality_tables_read_every_spelling(self):
        names = ["Doha", "Al Rayyan", "Al Wakra", "Umm Slal", "Al Khor & Althakira", "Al Shamal", "Al Daayen",
                 "Al Sheehaniya"]
        rows = [{"census_year": "2020", "municipality": n, "municipality_area_km_2": 1.5} for n in names]
        rows.append({"census_year": "2010", "municipality": "Doha", "municipality_area_km_2": 9.0})
        self.assertEqual(municipality_areas(rows)["QAT006"], 1.5)
        ages = [{"years": "2015", "municipality": "Al Dayyan", "count": 4.0},
                {"years": "2015", "municipality": "Al Dayyan", "count": 6.0},
                {"years": "2020", "municipality": "Al Dayyan", "count": 99.0}]
        self.assertEqual(municipality_totals(ages), {"QAT001": 10})

    def test_census_change_uses_zones_with_both_counts(self):
        rows = [{"pop_2015": 100, "population": 150}, {"pop_2015": None, "population": 40}, {"pop_2015": 100, "population": 50}]
        self.assertEqual(census_change(rows), 0.0)
        self.assertIsNone(census_change([{"pop_2015": None, "population": 5}]))


@unittest.skipUnless((WEB / "cities.json").exists(), "web/data not built")
class OfficialFigureTests(unittest.TestCase):
    """The built files carry the official figures checked by hand (National Planning Council, data.gov.qa)."""

    @classmethod
    def setUpClass(cls):
        cls.cities = {c["name"]: c for c in json.loads((WEB / "cities.json").read_text())}
        cls.states = {s["abbr"]: s for s in json.loads((WEB / "states.json").read_text())}
        cls.nation = json.loads((WEB / "nation.json").read_text())

    def test_national_total_is_the_newest_monthly_figure(self):
        # NPC Statistical Key Indicators: total population inside the State of Qatar, March 2026
        self.assertEqual(self.nation["nation"]["population"], 3370611)
        self.assertEqual(self.nation["population_date"], "2026-03")
        self.assertEqual(self.nation["nation"]["census_population"], 2846118)
        self.assertNotIn("population_2025", [s["key"] for s in self.nation["stats"]])

    def test_municipalities_are_the_2025_labour_force_survey(self):
        want = {"DO": 1375577, "RA": 893983, "WA": 300096, "US": 168148, "KH": 161329, "SM": 23005, "DA": 111282,
                "SH": 186562}
        self.assertEqual({k: s["population"] for k, s in self.states.items()}, want)
        self.assertTrue(all(s["population_year"] == 2025 for s in self.states.values()))
        self.assertEqual(sum(s["census_population"] for s in self.states.values()), 2846118)

    def test_doha_is_the_city_of_doha_and_al_rayyan(self):
        doha = self.cities["Doha"]
        self.assertEqual(doha["population"], 1375577 + 893983)
        self.assertEqual(doha["population_year"], 2025)
        self.assertEqual(doha["states"], ["DO", "RA"])
        self.assertNotIn("Al Rayyan", self.cities)
        # census 2015 to 2020 over the two municipalities: (1,186,023 + 826,786) / (956,457 + 605,712) - 1
        self.assertEqual(doha["growth"], 0.2885)
        self.assertIsNone(doha["area_km2"])
        self.assertIsNone(doha["density"])

    def test_areas_are_the_official_tables(self):
        # NPC census 2020 municipality table; census 2015 zone table (whole km2)
        self.assertEqual(self.states["DO"]["area_km2"], 221.9322)
        self.assertAlmostEqual(sum(s["area_km2"] for s in self.states.values()), 11636.8154, places=3)
        self.assertEqual(self.cities["Al Wakrah"]["area_km2"], 76.0)
        self.assertEqual(self.cities["Mesaieed"]["area_km2"], 133.0)
        self.assertEqual(self.cities["Umm Salal"]["area_km2"], 317.8)

    def test_towns_name_the_place_they_count(self):
        self.assertEqual(self.cities["Al Wakrah"]["population"], 94272)  # census 2020, zone 90
        self.assertEqual(self.cities["Al Wakrah"]["zones"], [90])
        self.assertNotIn("Lusail", self.cities)
        self.assertEqual(self.cities["Al Daayen"]["population"], 111282)
        for c in self.cities.values():
            self.assertEqual(c["growth_years"], [2015, 2020])


if __name__ == "__main__":
    unittest.main()
