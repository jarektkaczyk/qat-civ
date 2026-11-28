"""Units of the map: municipalities (states.json), census zones (counties.json), towns (cities.json) and the national
figures (nation.json). Zone figures are the census of December 2020. Municipality populations are the newest yearly
figures of the Labour Force Survey; the national figure is the newest monthly total of the National Planning Council.
Every population carries its year."""

from __future__ import annotations

import calendar
import math

from ..core.hexgrid import HexGrid
from ..core.store import load_interim, write_web
from .grids import projection
from .world import MUNICIPALITIES

REQUIRES = ["_world", "qa_geo_cod", "qa_census2020", "qa_portal", "qa_osm_hot", "qa_npc_population"]
PRODUCES = ["states.json", "counties.json", "cities.json", "nation.json", "_units"]

CENSUS_YEAR = 2020
AGE_STARTS = [0, 1, 5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55, 60, 65, 70, 75]
AGE_KEYS = ["age_Under 1", "age_1 - 4"] + [f"age_{a} - {a + 4}" for a in range(5, 75, 5)] + ["age_+ 75"]

# Towns: name, zones that make the town (census zone numbers, or "muni:<code>[+<code>]" for a town that is one or more
# whole municipalities), the OSM place node whose position the banner takes, and a one-line rule. A town's population
# is the census population of its zones; a whole-municipality town takes the sum of its municipalities' newest yearly
# figures.
#
# Doha is the city of two municipalities, Doha and Al Rayyan: in the census of 2020, 799,933 of Al Rayyan's 826,786
# residents (97%) lived in zones 51 to 56, which join the built-up area of Doha (GHSL 2020: 61 of the 98 hex pairs
# along the line between the two municipalities are built up on both sides). The banner carries the sum of the two
# municipalities; both stay municipalities for the panels, the lenses and the hover. Its footprint (the hexes that
# show where the town is) leaves out Al Rayyan's four outlying zones (DOHA_OUTSKIRTS) in the desert to the west.
DOHA_OUTSKIRTS = {81, 83, 96, 97}  # Mebaireek, Al Karaana, Abu Samra, Sawda Natheel
TOWNS = [
    ("Doha", "muni:QAT006+QAT003", "Doha", "The Doha and Al Rayyan municipalities, one built-up city. 97% of Al "
     "Rayyan's residents in the 2020 census lived in zones 51 to 56, which join Doha; the rest lived in Mebaireek, "
     "Al Karaana, Abu Samra and Sawda Natheel. The city shows no area or density: the two municipalities reach far into "
     "the desert."),
    ("Al Wakrah", [90], "Al Wakrah", "Zone 90 (Al Wakra). Al Wukair and Al Mashaf (zone 91) are not part of it."),
    ("Umm Salal", "muni:QAT007", "Umm Salal Muhammad", "The Umm Salal municipality (zone 71)."),
    ("Al Daayen", "muni:QAT001", "Lusail", "The Al Daayen municipality (zones 69 and 70: Lusail, Al Kheesa, Umm Qarn and "
     "the suburbs north of Doha). The banner stands at Lusail, which has no census figure of its own."),
    ("Al Khor", [74], "Al Khor", "Zone 74 (Simaisma, Al Jeryan, Al Khor)."),
    ("Al Shahaniya", [80], "Al-Shahaniya", "Zone 80."),
    ("Ras Laffan", [75], "Ras Laffan", "Zone 75 (Al Thakhira, Ras Laffan, Umm Birka)."),
    ("Mesaieed", [92], "Mesaieed", "Zone 92."),
    ("Dukhan", [86], "Dukhan", "Zone 86."),
    ("Al Ruwais", [79], "Al Ruwais", "Zone 79 (Al Ruwais, Al Shamal)."),
    ("Al Ghuwairiya", [76], "Al Ghuwayriya", "Zone 76."),
]
SEATS = {"DO": "Doha", "RA": "Al Rayyan", "WA": "Al Wakrah", "US": "Umm Salal", "KH": "Al Khor", "SM": "Al Ruwais",
         "DA": "Lusail", "SH": "Al Shahaniya"}


def ratio(a, b):
    return None if a is None or not b else a / b


def median_age(groups):
    """Median age from the census 5-year groups (linear inside the group)."""
    if any(g is None for g in groups):
        return None
    tot = sum(groups)
    half, acc = tot / 2, 0.0
    for k, g in enumerate(groups):
        lo = AGE_STARTS[k]
        hi = AGE_STARTS[k + 1] if k + 1 < len(AGE_STARTS) else 90
        if acc + g >= half and g:
            return lo + (half - acc) / g * (hi - lo)
        acc += g
    return None


def census_change(zone_rows):
    """Population change from the census of 2015 to that of 2020 over the zones that have both counts; None if none."""
    pairs = [(r["pop_2015"], r["population"]) for r in zone_rows if r.get("pop_2015") and r.get("population") is not None]
    if not pairs:
        return None
    return round(sum(b for _, b in pairs) / sum(a for a, _ in pairs) - 1, 4)


def build() -> None:
    world = load_interim("_world")
    cod = load_interim("qa_geo_cod")
    census = load_interim("qa_census2020")
    portal = load_interim("qa_portal")
    npc = load_interim("qa_npc_population")
    lfs_year = portal["municipality_population"]["year"]
    lfs_pop = portal["municipality_population"]["population"]
    osm = load_interim("qa_osm_hot")
    grid = HexGrid(**world["grid"])
    proj = projection(world)
    owner, county = world["owner"], world["county"]
    zones = sorted((z for z in cod["zones"] if z["zone"] <= 98), key=lambda z: z["zone"])
    zidx = {z["zone"]: k for k, z in enumerate(zones)}
    zone_muni = {z["zone"]: next(a for c, a, _ in MUNICIPALITIES if c == z["municipality"]) for z in zones}
    cz = census["zones"]
    pop_util = portal["utilities"]
    pop_2015 = portal["population_2015"]
    zone_area = portal["zone_area_km2"]

    # ---- zones ---------------------------------------------------------------------------------------------------
    rows = []
    for z in zones:
        n = str(z["zone"])
        c = cz.get(n, {})
        u = pop_util.get(n, {})
        p15 = pop_2015.get(n)
        area = z["area_km2"]
        pop = c.get("pop")
        el = u.get("electricity_kwh", {})
        wa = u.get("water_m3", {})
        row = {
            "geoid": z["code"], "name": z["name"], "type": "zone", "state": zone_muni[z["zone"]], "zone": z["zone"],
            "population": pop, "area_km2": area,
            "density": ratio(pop, area),
            "women_per_100_men": None if not c.get("pop_male") else round(100 * c["pop_female"] / c["pop_male"], 1),
            "pop_2015": p15,
            "growth": None if not p15 or pop is None else pop / p15 - 1,
            "housing_units": c.get("units_total"),
            "apartment_share": ratio(c.get("units_apartment"), c.get("units_total")),
            "villa_share": ratio(c.get("units_villa"), c.get("units_total")),
            "construction_share": ratio(c.get("bld_construction"), c.get("bld_total")),
            "sewage_share": ratio(c.get("res_sewage_yes"), c.get("res_total")),
            "electricity_gwh": None if not el.get("2025") else el["2025"] / 1e6,
            "electricity_gwh_km2": None if not el.get("2025") or not area else el["2025"] / 1e6 / area,
            "electricity_growth": None if not el.get("2021") or not el.get("2025") else el["2025"] / el["2021"] - 1,
            "water_dam3_km2": None if not wa.get("2025") or not area else wa["2025"] / 1e3 / area,
        }
        for key in ("population", "pop_2015", "housing_units"):
            if row[key] is not None:
                row[key] = int(row[key])
        # the hex nearest to the zone's centre among the zone's hexes
        cells = [i for i in range(grid.size) if county[i] == zidx[z["zone"]]]
        row["cells"] = len(cells)
        rows.append(row)

    # ---- municipalities ------------------------------------------------------------------------------------------
    muni = {}
    for code, abbr, name in MUNICIPALITIES:
        m = census["municipalities"][code]
        groups = [m.get(k) for k in AGE_KEYS]
        age_total = m.get("age_total")
        area = portal["municipality_area_km2"][code]  # NPC census 2020 table, not the COD outline
        pop = m.get("pop")
        newest = lfs_pop[code]
        muni[abbr] = {
            "code": code, "abbr": abbr, "name": name, "population": int(newest), "population_year": lfs_year,
            "census_population": int(pop), "census_2015": portal["municipality_population_2015"].get(code),
            "area_km2": area, "density": newest / area,
            "non_qatari_share": ratio(m.get("pop10_nonqatari"), m.get("pop10_all")),
            "median_age": median_age(groups),
            "under15_share": ratio(sum(groups[:4]), age_total),
            "over65_share": ratio(sum(groups[-3:]), age_total),
            "household_size": m.get("hh_size"),
            "establishments_per_1000": None if not m.get("establishments") else 1000 * m["establishments"] / pop,
            "women_per_100_men": round(100 * m["pop_female"] / m["pop_male"], 1),
        }

    # ---- counties.json ---------------------------------------------------------------------------------------------
    FIELDS = [
        ("population", "Residents", "int", "people", "neutral", "People", "zone", "qa_census2020",
         "Residents on the census night of December 2020 (Planning and Statistics Authority)."),
        ("area_km2", "Area", "float", "km2", "neutral", "People", "zone", "qa_geo_cod", "Area of the zone outline."),
        ("density", "Residents per km2", "int", "people per km2", "neutral", "People", "zone", "qa_census2020",
         "Census 2020 residents divided by the area of the zone outline (which includes some shallow water and desert)."),
        ("women_per_100_men", "Women per 100 men", "float", "women per 100 men", "neutral", "People", "zone",
         "qa_census2020", "Census 2020 women divided by men in the zone."),
        ("growth", "Population change 2015-2020", "signed", "change", "neutral", "People", "zone", "qa_portal",
         "Census population of the zone in December 2020 against the census of April 2015 (Planning and Statistics "
         "Authority)."),
        ("housing_units", "Housing units", "int", "units", "neutral", "Housing", "zone", "qa_census2020",
         "Housing units in the zone, census 2020."),
        ("apartment_share", "Apartments among housing units", "pct", "share of units", "neutral", "Housing", "zone",
         "qa_census2020", "Apartments divided by all housing units (villas, Arab houses, rooms and other units are the rest)."),
        ("villa_share", "Villas among housing units", "pct", "share of units", "neutral", "Housing", "zone",
         "qa_census2020", "Villas divided by all housing units."),
        ("construction_share", "Buildings under construction", "pct", "share of buildings", "neutral", "Housing", "zone",
         "qa_census2020", "Buildings under construction on the census night divided by all buildings counted in the zone."),
        ("sewage_share", "Residential buildings on the sewer", "pct", "share of buildings", "good", "Housing", "zone",
         "qa_census2020", "Completed residential buildings connected to the public sewer network, census 2020."),
        ("electricity_gwh", "Electricity use", "float", "GWh per year", "neutral", "Utilities", "zone", "qa_portal",
         "Electricity used in the zone in 2025 (KAHRAMAA)."),
        ("electricity_gwh_km2", "Electricity use per km2", "float", "GWh per km2", "neutral", "Utilities", "zone",
         "qa_portal", "Electricity used in 2025 divided by the area of the zone."),
        ("electricity_growth", "Electricity use change 2021-2025", "signed", "change", "neutral", "Utilities", "zone",
         "qa_portal", "Electricity used in the zone in 2025 against 2021 (KAHRAMAA)."),
        ("water_dam3_km2", "Water use per km2", "float", "1,000 m3 per km2", "neutral", "Utilities", "zone", "qa_portal",
         "Water used in 2025 divided by the area of the zone (KAHRAMAA)."),
    ]
    cols = ["geoid", "name", "type", "state", "zone"] + [f[0] for f in FIELDS]
    # keep the table columns unique and add the municipality-level metrics as repeated columns
    muni_fields = [
        ("non_qatari_share", "Non-Qatari share of residents aged 10 and over", "pct", "share of residents", "neutral",
         "People", "municipality", "qa_census2020",
         "Census 2020 non-Qatari residents divided by all residents aged 10 and over, per municipality."),
        ("median_age", "Median age", "float", "years", "neutral", "People", "municipality", "qa_census2020",
         "Median age from the census 5-year age groups, per municipality."),
        ("household_size", "Average household size", "float", "people per household", "neutral", "Housing",
         "municipality", "qa_census2020", "People in private households divided by households, per municipality."),
        ("establishments_per_1000", "Business establishments per 1,000 residents", "float", "per 1,000 residents",
         "neutral", "Economy", "municipality", "qa_census2020", "Operating establishments counted in the census, per municipality."),
    ]
    cols += [f[0] for f in muni_fields]
    table = []
    for r in rows:
        mv = muni[r["state"]]
        table.append([r[c] if c in r else mv.get(c) for c in cols])
    fields = [{"key": k, "label": lb, "format": fm, "unit": un, "higher_is": hi, "source": src, "description": ds,
               "level": lv, "group": gp} for k, lb, fm, un, hi, gp, lv, src, ds in FIELDS + muni_fields]
    # nearest hex per zone: for the banner-less Explorer to flash the zone
    write_web("counties.json", {"vintage": "Census 2020 and census 2015 (zones, municipalities); KAHRAMAA 2021-2025",
                                "fields": fields, "columns": cols, "rows": table})

    # ---- states.json -----------------------------------------------------------------------------------------------
    pop_total = sum(m["census_population"] for m in muni.values())
    states = []
    for code, abbr, name in MUNICIPALITIES:
        m = muni[abbr]
        zs = [r for r in rows if r["state"] == abbr]
        zs_pop = sorted([r for r in zs if r["population"]], key=lambda r: -r["population"])
        states.append({
            "fips": code[-2:], "abbr": abbr, "name": name, "population": m["population"], "population_year": lfs_year,
            "census_population": m["census_population"], "census_year": CENSUS_YEAR,
            "area_km2": m["area_km2"], "density": round(m["density"], 1),
            "capitals": [{"name": SEATS[abbr], "role": "seat"}],
            "facts": [
                {"key": "census_population", "label": "Residents, census 2020", "value": m["census_population"], "format": "int"},
                {"key": "non_qatari_share", "label": "Non-Qatari residents (aged 10+), 2020", "value": m["non_qatari_share"], "format": "pct"},
                {"key": "median_age", "label": "Median age, 2020", "value": m["median_age"], "format": "years"},
                {"key": "household_size", "label": "People per household, 2020", "value": m["household_size"], "format": "float"},
                {"key": "establishments", "label": "Business establishments per 1,000 residents, 2020", "value": m["establishments_per_1000"], "format": "float"},
            ],
            "zones": [{"zone": r["zone"], "name": r["name"], "population": r["population"]} for r in zs_pop[:6]],
            "zones_year": CENSUS_YEAR,
            "zone_count": len(zs),
        })
    write_web("states.json", states)

    # ---- cities.json -----------------------------------------------------------------------------------------------
    places = {p["name"]: p for p in osm["places"]}
    cities = []
    used_cells = set()
    for name, zsel, place, rule in TOWNS:
        whole = isinstance(zsel, str)
        if whole:
            codes = zsel.split(":")[1].split("+")
            zn = [z["zone"] for z in zones if z["municipality"] in codes]
            abbrs = [next(a for c, a, _ in MUNICIPALITIES if c == code) for code in codes]
        else:
            zn = zsel
            abbrs = [zone_muni[zn[0]]]
        abbr = abbrs[0]
        zr = [next(r for r in rows if r["zone"] == z) for z in zn]
        if whole:
            pop, pop_year = sum(muni[a]["population"] for a in abbrs), lfs_year
        else:
            pop, pop_year = sum(r["population"] or 0 for r in zr), CENSUS_YEAR
        mnames = [next(n for c, a, n in MUNICIPALITIES if a == x) for x in abbrs]
        full = f"{name}, {mnames[0]} municipality" if len(mnames) == 1 else \
            f"{name}, {' and '.join(mnames)} municipalities"
        # Official areas: the municipality table of the 2020 census, or the zone table of the 2015 census (whole km2).
        # A town of several municipalities is a city of built-up zones and desert zones: it shows no area or density.
        if whole:
            area = sum(muni[a]["area_km2"] for a in abbrs) if len(abbrs) == 1 else None
            m15 = [muni[a]["census_2015"] for a in abbrs]
            growth = None if None in m15 else round(sum(muni[a]["census_population"] for a in abbrs) / sum(m15) - 1, 4)
        else:
            za = [zone_area.get(str(z)) for z in zn]
            area = None if None in za else sum(za)
            growth = census_change(zr)
        p = places[place]
        x, y = proj(p["lon"], p["lat"])
        # banner cell: the land hex of Qatar nearest to the place, not used by an earlier town
        best, bd = None, 1e18
        ci = grid.cell_at(x, y)
        cand = [ci] + grid.neighbours(ci) if ci >= 0 else []
        for k in range(2):
            cand = list(dict.fromkeys(cand + [j for i in cand for j in grid.neighbours(i)]))
        for i in cand:
            if owner[i] < 0 or i in used_cells:
                continue
            cx, cy = grid.center(*grid.col_row(i))
            d = (cx - x) ** 2 + (cy - y) ** 2
            if d < bd:
                best, bd = i, d
        if best is None:
            continue
        used_cells.add(best)
        zset = {zidx[z] for z in zn if z not in DOHA_OUTSKIRTS or name != "Doha"}
        foot = [i for i in range(grid.size) if county[i] in zset]
        cities.append({
            "id": f"QA-{name.replace(' ', '-')}", "name": name, "full": full,
            "states": abbrs, "kind": "city" if name == "Doha" else "town", "city_view": False, "metro": False,
            "capital": name == "Doha", "x": round(x, 1), "y": round(y, 1), "cell": best,
            "scope": "municipality" if whole else "zones",
            "population": int(pop), "population_year": pop_year, "area_km2": None if area is None else round(area, 1),
            "density": round(pop / area, 1) if area else None,
            "growth": growth, "growth_years": [2015, CENSUS_YEAR],
            "zones": zn, "rule": rule, "footprint": foot[:2000],
            "yields": {}, "jobs": {},
        })
    cities.sort(key=lambda c: -c["population"])
    write_web("cities.json", cities)

    # ---- nation.json -------------------------------------------------------------------------------------------------
    latest = npc["latest"]
    ly, lm = (int(x) for x in latest["month"].split("-"))
    month = f"{calendar.month_name[lm]} {ly}"
    muni_total = sum(m["population"] for m in muni.values())
    # Home view: the Doha metro area (lon 51.39 to 51.64, lat 25.19 to 25.46), in map km
    cs = [proj(lo, la) for lo in (51.39, 51.64) for la in (25.19, 25.46)]
    home = {"x0": round(min(c[0] for c in cs), 1), "y0": round(min(c[1] for c in cs), 1),
            "x1": round(max(c[0] for c in cs), 1), "y1": round(max(c[1] for c in cs), 1)}
    nation = {
        "home": home,
        "vintage": f"National Planning Council monthly population ({latest['month']}); Labour Force Survey {lfs_year} "
                   f"(municipalities); Census 2020 (zones)",
        "year": ly, "population_date": latest["month"],
        "years": {"population": ly, "municipalities": lfs_year, "census": CENSUS_YEAR},
        "nation": {"population": latest["population"], "census_population": pop_total,
                   "municipalities_population": muni_total, "growth": None},
        "yields": [], "industries": {},
        "stats": [
            {"key": "population", "label": f"Residents, {month}", "value": latest["population"], "format": "compact",
             "color": "#e8c46b", "icon": "pop", "description": f"Residents of Qatar at the end of {month}.",
             "method": f"Total population inside the State of Qatar at the end of {month}, the newest monthly figure "
                       f"of the National Planning Council. The 8 municipalities add up to {muni_total:,} for "
                       f"{lfs_year} (Labour Force Survey, a yearly figure) and the census zones to {pop_total:,} "
                       f"(census of December 2020). The three totals have different dates, so they differ."},
            {"key": "zones", "label": "Census zones", "value": len([r for r in rows if r["population"]]), "format": "int",
             "color": "#8fc4d9", "icon": "g-land", "description": "Census zones with residents in the 2020 tables."},
        ],
    }
    write_web("nation.json", nation)
    from ..core.store import save_interim
    save_interim("_units", {"zones": rows, "municipalities": muni})
    print(f"    {len(rows)} zones, {len(states)} municipalities, {len(cities)} towns; census total {pop_total:,}; "
          f"municipalities {lfs_year} {muni_total:,}; national {latest['month']} {latest['population']:,}")


def check(web_dir):
    import json

    out = []
    p = web_dir / "cities.json"
    if p.exists():
        cs = json.loads(p.read_text())
        out.append(("PASS" if cs else "NOTE", f"{len(cs)} towns"))
        for c in cs:
            if c.get("population") is None:
                out.append(("FAIL", f"town {c['id']} has no population"))
    return out
