"""State of Qatar Open Data portal (data.gov.qa, Opendatasoft): zone tables of the Planning and Statistics Authority,
the municipality population of the Labour Force Survey (National Planning Council) and KAHRAMAA. All datasets here are
licensed CC BY 4.0.

The zone population table is published with the years 2014 to 2019, but it holds two counts: the 2014 rows add up to
the census of 2010 per municipality and the rows of 2015 to 2019 are the census of April 2015, repeated. Only the 2015
rows are used, as the census of 2015.
"""

from __future__ import annotations

import json

from ..core.source import Source, SourceInfo

BASE = "https://www.data.gov.qa/api/explore/v2.1/catalog/datasets"
DATASETS = {
    "zone_population": "population-area-and-population-density-per-square-kilometers-by-zone",
    "electricity": "electricity-total-consumption-by-zone-number",
    "water": "water-total-consumption-by-zone-number",
    "municipality_population": "population-and-labour-force-by-municipality",
    "municipality_census": "total-population-and-population-density-by-municipality-in-census-2010-2020",
    "municipality_ages": "population-by-municipality-and-age-groups",
}
# Labour Force Survey municipality name -> COD-AB code
LFS_MUNICIPALITIES = {
    "Doha": "QAT006", "Al Rayyan": "QAT003", "Al Wakra": "QAT005", "Umm Salal": "QAT007", "Al Khor": "QAT002",
    "Al Shamal": "QAT004", "Al Daayen": "QAT001", "Al Sheehaniya": "QAT008",
}


# Other spellings of the municipality names in the portal tables -> COD-AB code
MUNICIPALITY_ALIASES = {
    **{k.lower(): v for k, v in LFS_MUNICIPALITIES.items()},
    "al khor & althakira": "QAT002", "umm slal": "QAT007", "al dayyan": "QAT001",
}


def municipality_code(name) -> str:
    code = MUNICIPALITY_ALIASES.get((name or "").strip().lower())
    if code is None:
        raise ValueError(f"unknown municipality {name!r} in a portal table")
    return code


def municipality_areas(rows: list[dict], year: str = "2020") -> dict:
    """{municipality code: area in km2} of the census table for `year` (all 8 municipalities)."""
    out = {municipality_code(r["municipality"]): float(r["municipality_area_km_2"])
           for r in rows if str(r.get("census_year")) == year and r.get("municipality_area_km_2") is not None}
    if len(out) != len(LFS_MUNICIPALITIES):
        raise ValueError(f"municipality areas of {year}: {len(out)} of 8 municipalities")
    return out


def municipality_totals(rows: list[dict], year: str = "2015") -> dict:
    """{municipality code: population} for `year` from the table by municipality and age group (the sum of the
    age groups)."""
    out: dict[str, int] = {}
    for r in rows:
        if str(r.get("years")) == year and r.get("count") is not None:
            code = municipality_code(r["municipality"])
            out[code] = out.get(code, 0) + int(r["count"])
    return out


def lfs_population(rows: list[dict]) -> tuple[int, dict]:
    """(year, {municipality code: population}) for the newest year that gives all 8 municipalities."""
    by_year: dict[int, dict] = {}
    for r in rows:
        if (r.get("indicator") or "").strip() != "Population" or r.get("count") is None:
            continue
        code = LFS_MUNICIPALITIES.get((r.get("municipality") or "").strip())
        if code is None:
            raise ValueError(f"unknown municipality {r.get('municipality')!r} in the Labour Force Survey table")
        by_year.setdefault(int(r["year"]), {})[code] = int(r["count"])
    full = [y for y, v in by_year.items() if len(v) == len(LFS_MUNICIPALITIES)]
    if not full:
        raise ValueError("no year with all 8 municipalities in the Labour Force Survey table")
    year = max(full)
    return year, by_year[year]


class QaPortal(Source):
    info = SourceInfo(
        id="qa_portal",
        title="State of Qatar Open Data portal: zone and municipality tables",
        publisher="Planning and Statistics Authority, National Planning Council and KAHRAMAA (Qatar General Electricity "
        "and Water Corporation), through data.gov.qa",
        homepage="https://www.data.gov.qa/",
        license="CC BY 4.0 (Creative Commons Attribution)",
        description="Population and area by zone of the census of April 2015 (the portal table labelled 2014 to "
        "2019; areas in whole km2), population by municipality of the census of April 2015, area by municipality of "
        "the census of December 2020, population by municipality from the Labour Force Survey (yearly, 2020 to "
        "2025), and electricity (kWh) and "
        "water (m3) use by zone for 2021 to 2025 (the 2026 rows cover January to August only and are not used).",
        used_for=["Zone and town population change 2015-2020", "Municipality population and area", "Town area",
                  "Electricity and water use by zone"],
    )

    def _path(self, key):
        return f"{DATASETS[key]}.json"

    def fetch(self, force=False):
        for key, ds in DATASETS.items():
            self.download(f"{BASE}/{ds}/exports/json", self._path(key), force=force)
            self.download(f"{BASE}/{ds}", f"{ds}.metas.json", force=force)

    def _rows(self, key):
        return json.loads((self.raw_dir / self._path(key)).read_text(encoding="utf-8"))

    def process(self):
        pop, zone_area = {}, {}
        for r in self._rows("zone_population"):
            if r["year"] != "2015":
                continue
            z = str(int(r["number_of_zone"]))
            if r["population"] is not None:
                pop[z] = int(r["population"])
            if r["area_in_km"] is not None:
                zone_area[z] = float(r["area_in_km"])
        lfs_year, lfs = lfs_population(self._rows("municipality_population"))
        muni_area = municipality_areas(self._rows("municipality_census"))
        muni_2015 = municipality_totals(self._rows("municipality_ages"))
        series = {}
        for key, field in (("electricity", "electricity_kwh"), ("water", "water_m3")):
            for r in self._rows(key):
                series.setdefault(str(int(r["zone_number"])), {}).setdefault(field, {})[r["year"]] = r["value"]
        mods = {}
        for key, ds in DATASETS.items():
            m = json.loads((self.raw_dir / f"{ds}.metas.json").read_text(encoding="utf-8"))["metas"]["default"]
            mods[key] = (m.get("modified") or "")[:10]
        files = [self._path(k) for k in DATASETS] + [f"{ds}.metas.json" for ds in DATASETS.values()]
        print(f"    census 2015: {len(pop)} zones, {sum(pop.values()):,}; Labour Force Survey {lfs_year}: "
              f"{sum(lfs.values()):,} in 8 municipalities; census 2015 by municipality {sum(muni_2015.values()):,}; "
              f"municipal area {sum(muni_area.values()):,.4f} km2")
        return {
            "vintage": f"data.gov.qa: zone population and area of the 2015 census; municipality population of the "
                       f"2015 census and of {lfs_year} (Labour Force Survey); municipality area of the 2020 census; "
                       f"electricity and water 2021-2025 (portal copies modified {mods['zone_population']}, "
                       f"{mods['municipality_population']} and {mods['electricity']})",
            "_files": files,
            "population_2015": pop,
            "zone_area_km2": zone_area,
            "municipality_population_2015": muni_2015,
            "municipality_area_km2": muni_area,
            "municipality_population": {"year": lfs_year, "population": lfs},
            "utilities": series,
            "modified": mods,
        }
