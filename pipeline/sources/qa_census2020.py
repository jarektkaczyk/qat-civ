"""Qatar Census 2020 final results (Planning and Statistics Authority, published by the National Planning Council).

One workbook with 156 tables for December 2020. This source reads the tables that give figures per census zone
(population by sex, buildings, residential buildings and utilities, housing units) and per municipality (age groups,
households, Qatari and non-Qatari population aged 10 and over, business establishments, housing units).
"""

from __future__ import annotations

from ..core.source import Source, SourceInfo
from ._xlsx import read_xlsx

URL = "https://www.npc.qa/en/statistics/census2020/results/Documents/Census_Final_Results.xlsx"
FILE = "Census_Final_Results.xlsx"
REF = "2020-12"

MUNICIPALITIES = {  # census English name -> COD-AB code
    "Doha": "QAT006", "Al Rayyan": "QAT003", "Al Wakra": "QAT005", "Umm Slal": "QAT007",
    "Al Khor and Al Thakhira": "QAT002", "Al Shamal": "QAT004", "Al Daayen": "QAT001", "Al Sheehaniya": "QAT008",
}
AGE_LOW = [0, 1, 5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55, 60, 65, 70, 75]


def num(v):
    if v in (None, ""):
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def clean(rows):
    out = []
    for r in rows:
        r = list(r)
        while r and r[-1] in (None, ""):
            r.pop()
        if r:
            out.append(r)
    return out


def zone_table(rows, cols):
    """{zone number: [values]} for rows that start with a zone number; `cols` are the value column indexes."""
    out = {}
    for r in clean(rows):
        if isinstance(r[0], (int, float)) and isinstance(r[1], str):
            out[int(r[0])] = [num(r[c]) if c < len(r) else None for c in cols]
    return out


def muni_cols(rows):
    """Column index -> municipality code from a header row that names municipalities in English (wide tables)."""
    for r in clean(rows):
        names = {}
        for k, cell in enumerate(r):
            if isinstance(cell, str):
                en = cell.split("\n")[-1].strip()
                if en in MUNICIPALITIES:
                    names[k] = MUNICIPALITIES[en]
        if len(names) >= 8:
            return names
    raise ValueError("no municipality header row")


class QaCensus2020(Source):
    info = SourceInfo(
        id="qa_census2020",
        title="Qatar Census 2020, final results tables",
        publisher="Planning and Statistics Authority (Qatar), published by the National Planning Council",
        homepage="https://www.npc.qa/en/statistics/census2020/Pages/results/default.aspx",
        license="Published official statistics. The Council's terms of use apply; the data.gov.qa portal publishes the "
        "same office's tables under CC BY 4.0.",
        description="Results of the census of December 2020: population by sex and zone, buildings and housing units "
        "by zone, and age groups, households, Qatari and non-Qatari residents, housing units and business "
        "establishments by municipality.",
        used_for=["Zone population, density and housing lenses", "Municipality age, household and nationality lenses"],
    )

    def fetch(self, force=False):
        self.download(URL, FILE, force=force, expect_binary=True)

    def process(self):
        path = self.raw_dir / FILE
        sheet = lambda n: read_xlsx(path, str(n))

        tables = {}
        # Table 2: zone, female, male, total
        t2 = zone_table(sheet(2), [2, 3, 4])
        # Table 132: zone, under demolition, under construction, complete, total
        t132 = zone_table(sheet(132), [2, 3, 4, 5])
        # Table 140: zone, sewage not connected, sewage connected, water connected, electricity connected, total
        t140 = zone_table(sheet(140), [2, 3, 4, 5, 6])
        # Table 144: zone, other, room, arab house, apartment, villa, total
        t144 = zone_table(sheet(144), [2, 3, 4, 5, 6, 7])
        zones = {}
        for z, (f, m, tot) in t2.items():
            zones[z] = {"pop_female": f, "pop_male": m, "pop": tot}
        for z, v in t132.items():
            zones.setdefault(z, {}).update(bld_demolition=v[0], bld_construction=v[1], bld_complete=v[2], bld_total=v[3])
        for z, v in t140.items():
            zones.setdefault(z, {}).update(res_sewage_no=v[0], res_sewage_yes=v[1], res_water=v[2], res_total=v[4])
        for z, v in t144.items():
            zones.setdefault(z, {}).update(units_other=v[0], units_room=v[1], units_house=v[2], units_apartment=v[3],
                                           units_villa=v[4], units_total=v[5])
        tables["zones"] = zones

        # Municipality tables
        muni = {code: {} for code in MUNICIPALITIES.values()}
        rows3 = sheet(3)
        cols = muni_cols(rows3)
        for r in clean(rows3):
            if r[0] in ("Total",) or (isinstance(r[0], str) and r[0].strip() in {
                    "Under 1", "1 - 4", "5 - 9", "10 - 14", "15 - 19", "20 - 24", "25 - 29", "30 - 34", "35 - 39",
                    "40 - 44", "45 - 49", "50 - 54", "55 - 59", "60 - 64", "65 - 69", "70 - 74", "+ 75"}):
                key = "age_total" if r[0] == "Total" else "age_" + r[0].strip()
                for k, code in cols.items():
                    muni[code][key] = num(r[k])
        # Table 7: households
        for r in clean(sheet(7)):
            en = r[0].strip() if isinstance(r[0], str) else ""
            if en in MUNICIPALITIES:
                code = MUNICIPALITIES[en]
                muni[code].update(hh_size=num(r[1]), hh_pop=num(r[2]), hh_count=num(r[3]))
        # Tables 32 / 33: Qatari / non-Qatari population aged 10+ (the Total/Total row)
        for n, key in ((32, "pop10_qatari"), (33, "pop10_nonqatari"), (31, "pop10_all")):
            rows = sheet(n)
            cols = muni_cols(rows)
            for r in clean(rows):
                if r[0] == "Total" and r[1] == "Total":
                    for k, code in cols.items():
                        muni[code][key] = num(r[k])
                    break
        # Table 149: establishments (total column is the 9th value)
        for r in clean(sheet(149)):
            en = r[0].strip() if isinstance(r[0], str) else ""
            if en in MUNICIPALITIES:
                muni[MUNICIPALITIES[en]]["establishments"] = num(r[8])
        # Table 1: population by sex and municipality
        for r in clean(sheet(1)):
            en = r[0].strip() if isinstance(r[0], str) else ""
            if en in MUNICIPALITIES:
                muni[MUNICIPALITIES[en]].update(pop_female=num(r[1]), pop_male=num(r[2]), pop=num(r[3]))
        tables["municipalities"] = muni
        tot = sum(v["pop"] for v in zones.values() if v.get("pop"))
        print(f"    {len(zones)} zones ({tot:,.0f} residents), {len(muni)} municipalities")
        return {
            "vintage": "Census 2020 (reference date 2020-12), final results",
            "_files": [FILE],
            "reference": REF,
            "zones": {str(k): v for k, v in zones.items()},
            "municipalities": muni,
        }
