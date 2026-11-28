"""Lenses: one value per hex for each metric, grouped for the lens dock.

Zone metrics (Census 2020, census 2015, KAHRAMAA) take the value of the hex's census zone. Municipality metrics
take the value of the hex's municipality. Gridded metrics (WorldPop, GHSL, WorldCover, ERA5-Land, OpenStreetMap,
ETOPO) are read on the hex itself. Hexes outside Qatar and hexes without a published value are null.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

from ..core.store import load_interim, write_web

REQUIRES = ["_world", "_grids", "_units", "world.json", "qa_census2020", "qa_portal", "qa_worldpop", "qa_ghsl",
            "qa_climate", "qa_osm_hot", "qa_geo_worldcover", "qa_geo_etopo"]
PRODUCES = ["lenses.json"]

GROUPS = [
    {"id": "people", "name": "People"},
    {"id": "housing", "name": "Homes"},
    {"id": "utilities", "name": "Power and water"},
    {"id": "growth", "name": "Growth"},
    {"id": "land", "name": "Land and climate"},
]

R = {  # ramps, dark to light
    "plum": ["#1b1035", "#4b2377", "#9a3b8a", "#e0645e", "#f9b24a", "#fff3a8"],
    "gold": ["#3a1c0b", "#7a4413", "#b8781f", "#e3b23c", "#f6e27f", "#fffbe0"],
    "teal": ["#0b2a2e", "#165a5c", "#2f8f83", "#7cc29a", "#d4ecb0", "#ffffe0"],
    "mako": ["#0b0405", "#382a54", "#395d9c", "#3497a9", "#60ceac", "#def5e5"],
    "blue": ["#08203e", "#0f4c81", "#2a7fc1", "#5fa8e0", "#a6d1f2", "#eaf5ff"],
    "rose": ["#2b0b1e", "#5e1742", "#93275f", "#c84f7c", "#ea8fa8", "#fbd9e1"],
    "rust": ["#1a0505", "#4a0f0f", "#80201a", "#b8452b", "#e07b54", "#f9c9a8"],
    "fire": ["#03051a", "#4c1d4b", "#a11a5b", "#e83f3f", "#f69c73", "#faebdd"],
    "cividis": ["#00224e", "#35456c", "#666970", "#948e77", "#c8b866", "#fee838"],
    "farm": ["#141d05", "#2f4510", "#557019", "#84a02a", "#b8cf55", "#eef7b8"],
    "forest": ["#0b1f0f", "#14401c", "#1f6b2b", "#3a9443", "#7fc07a", "#d5efcd"],
    "built": ["#121218", "#2c2c3c", "#4b4b66", "#727294", "#a3a3c2", "#e2e2f0"],
    "dune": ["#2a1a0c", "#6b4a22", "#a77b3b", "#d2a95c", "#ecd292", "#fbf2d0"],
}

# (id, group, name, short, icon, emoji, unit, format, ramp, scale, level, metric key or builder, source, description, note)
ZONE_LENSES = [
    ("density", "people", "Residents per km2", None, "l-people", "\U0001F465", "people per km2", "int", "plum", "log",
     "density", "qa_census2020", "Census residents of December 2020 divided by the area of the census zone."),
    ("women_per_100_men", "people", "Women per 100 men", "Women per 100 men", "l-people", "\u2640", "women per 100 men",
     "float", "mako", "linear", "women_per_100_men", "qa_census2020", "Census 2020 women divided by men, per census zone."),
    ("apartments", "housing", "Apartments among housing units", "Apartments", "l-home", "\U0001F3E2", "share of units",
     "pct", "cividis", "linear", "apartment_share", "qa_census2020", "Share of housing units that are apartments, census 2020."),
    ("villas", "housing", "Villas among housing units", "Villas", "l-home", "\U0001F3E0", "share of units", "pct",
     "gold", "linear", "villa_share", "qa_census2020", "Share of housing units that are villas, census 2020."),
    ("construction", "housing", "Buildings under construction", "Under construction", "l-developed", "\U0001F3D7",
     "share of buildings", "pct", "rust", "linear", "construction_share", "qa_census2020",
     "Buildings under construction on the census night of December 2020 as a share of all buildings in the zone."),
    ("sewer", "housing", "Residential buildings on the sewer", "On the sewer", "l-amenities", "\U0001F6B0",
     "share of buildings", "pct", "blue", "linear", "sewage_share", "qa_census2020",
     "Completed residential buildings connected to the public sewer network, census 2020."),
    ("electricity", "utilities", "Electricity use per km2", "Electricity per km2", "l-amenities", "\u26a1", "GWh per km2",
     "float", "fire", "log", "electricity_gwh_km2", "qa_portal", "Electricity used in 2025 divided by the area of the census zone (KAHRAMAA)."),
    ("water", "utilities", "Water use per km2", "Water per km2", "l-amenities", "\U0001F4A7", "1,000 m3 per km2", "float",
     "blue", "log", "water_dam3_km2", "qa_portal", "Water used in 2025 divided by the area of the census zone (KAHRAMAA)."),
    ("electricity_growth", "growth", "Electricity use change 2021-2025", "Electricity change", "l-density", "\U0001F4C8",
     "change", "pct", "teal", "linear", "electricity_growth", "qa_portal",
     "Electricity used in 2025 against 2021 per census zone (KAHRAMAA). A zone with a new district shows a large rise."),
    ("growth", "growth", "Population change 2015-2020", "Population change", "l-density", "\U0001F4C8", "change", "pct",
     "teal", "linear", "growth", "qa_portal",
     "Census population of December 2020 against the census of April 2015 (Planning and Statistics Authority). The "
     "data portal labels the 2015 zone counts with the years 2015 to 2019; they are the 2015 census."),
]
MUNI_LENSES = [
    ("non_qatari", "people", "Non-Qatari residents (aged 10+)", "Non-Qatari share", "l-foreign-born", "\U0001F30D",
     "share of residents", "pct", "dune", "linear", "non_qatari_share", "qa_census2020",
     "Census 2020 non-Qatari residents aged 10 and over as a share of all residents aged 10 and over."),
    ("age", "people", "Median age", None, "l-age", "\U0001F382", "years", "years", "mako", "linear", "median_age",
     "qa_census2020", "Median age from the census 5-year age groups."),
    ("household", "housing", "People per household", None, "l-home", "\U0001F3E1", "people per household", "float",
     "cividis", "linear", "household_size", "qa_census2020", "People in private households divided by households."),
    ("establishments", "utilities", "Business establishments per 1,000 residents", "Establishments", "l-income",
     "\U0001F3EA", "per 1,000 residents", "float", "gold", "linear", "establishments_per_1000", "qa_census2020",
     "Operating business establishments counted in the census, per 1,000 residents."),
]
NOTE_ZONE = "Per census zone (91 zones outlined by the Planning and Statistics Authority)."
NOTE_MUNI = "Per municipality (8 municipalities): every hex of a municipality shows the same value."


# What the legend shows (plain words, no credits, no method) and the unit level; the long text goes to "method" for the Almanac.
LEGEND = {
    "density": ("Residents of the census zone per square kilometre, December 2020.", "Per census zone."),
    "women_per_100_men": ("Women for every 100 men in the census zone, December 2020.", "Per census zone."),
    "apartments": ("Share of housing units that are apartments, December 2020.", "Per census zone."),
    "villas": ("Share of housing units that are villas, December 2020.", "Per census zone."),
    "construction": ("Buildings under construction as a share of all buildings, December 2020.", "Per census zone."),
    "sewer": ("Share of completed homes that are on the public sewer, December 2020.", "Per census zone."),
    "electricity": ("Electricity used in 2025 per square kilometre.", "Per census zone."),
    "water": ("Water used in 2025 per square kilometre.", "Per census zone."),
    "electricity_growth": ("How much more or less electricity a zone used in 2025 than in 2021.", "Per census zone."),
    "growth": ("Population change from the 2015 census to the 2020 census.", "Per census zone."),
    "non_qatari": ("Share of residents aged 10 and over who are not Qatari, December 2020.", "Per municipality."),
    "age": ("Median age of residents, December 2020.", "Per municipality."),
    "household": ("People per private household, December 2020.", "Per municipality."),
    "establishments": ("Business establishments per 1,000 residents, December 2020.", "Per municipality."),
    "pop_density": ("Modelled residents per square kilometre in 2025.", "Per hex of 0.42 km2."),
    "pop_change": ("Residents added or lost between 2015 and 2025, per square kilometre.", "Per hex of 0.42 km2."),
    "builtup": ("Share of the hex covered by buildings and paving in 2020.", "Per hex of 0.42 km2."),
    "builtup_time": ("Share of the hex covered by buildings and paving; play the years from 1975 to 2020.", "Per hex of 0.42 km2."),
    "builtup_growth": ("Land built up between 2000 and 2020, as a share of the hex.", "Per hex of 0.42 km2."),
    "hot_days": ("Summer days a year when the air reaches 45 C, average of 2015 to 2026.", "Per hex of 0.42 km2."),
    "summer_tmax": ("Average daily high from June to August, 2015 to 2026.", "Per hex of 0.42 km2."),
    "elevation": ("Height above sea level.", "Per hex of 0.42 km2."),
    "roads": ("Kilometres of main road per square kilometre.", "Per hex of 0.42 km2."),
    "farmland": ("Share of the hex that is farmland, 2021.", "Per hex of 0.42 km2."),
    "trees": ("Share of the hex covered by trees and shrubs, 2021.", "Per hex of 0.42 km2."),
}


# Fixed legend domains where the share of hexes would hide the story (a few huge desert zones dominate the hexes).
DOMAINS = {
    "density": [1, 40000], "pop_density": [1, 30000], "pop_change": [-1000, 5000], "women_per_100_men": [5, 110], "apartments": [0, 1], "villas": [0, 1],
    "construction": [0, 0.15], "sewer": [0.4, 1], "electricity_growth": [-0.3, 1.0], "growth": [-0.25, 0.6],
    "electricity": [0.01, 400], "water": [0.1, 3000],
}


def spread(values, lo_q=0.02, hi_q=0.995):
    v = sorted(x for x in values if x is not None and math.isfinite(x))
    if not v:
        return [0, 1]
    lo, hi = v[int(lo_q * (len(v) - 1))], v[int(math.ceil(hi_q * (len(v) - 1)))]
    if hi <= lo:
        hi = lo + 1
    return [lo, hi]


def build() -> None:
    world = load_interim("_world")
    grids = load_interim("_grids")
    units = load_interim("_units")
    w = json.loads((Path(__file__).resolve().parents[2] / "web" / "data" / "world.json").read_text())
    n = len(w["owner"])
    owner, county, water, cover = world["owner"], world["county"], world["water"], world["cover"]
    pct = world["pct"]
    elev = world["elev"]
    hex_km2 = grids["hex_km2"]
    land_q = [i for i in range(n) if owner[i] >= 0]
    zone_rows = {z["zone"]: z for z in units["zones"]}
    zone_by_index = world["zones"]
    lenses = []

    def add(lid, group, name, short, icon, emoji, unit, fmt, ramp, scale, source, desc, note, vals, domain=None):
        dom = domain or DOMAINS.get(lid) or spread([vals[i] for i in land_q])
        if scale == "log":
            dom = [max(dom[0], 0.001), dom[1]]
        lens = {"id": lid, "group": group, "name": name, "icon": icon, "emoji": emoji, "unit": unit, "format": fmt,
                "scale": scale, "domain": [round(dom[0], 4), round(dom[1], 4)], "ramp": R[ramp],
                "higher_is": "neutral", "source": source, "description": LEGEND[lid][0], "values": vals,
                "method": f"{desc} {note}".strip()}
        if short:
            lens["short_name"] = short
        lens["note"] = LEGEND[lid][1]
        lenses.append(lens)

    for lid, group, name, short, icon, emoji, unit, fmt, ramp, scale, key, source, desc in ZONE_LENSES:
        vals = [None] * n
        for i in land_q:
            k = county[i]
            if k >= 0:
                v = zone_rows[zone_by_index[k]].get(key)
                vals[i] = None if v is None else round(v, 4)
        add(lid, group, name, short, icon, emoji, unit, fmt, ramp, scale, source, desc, NOTE_ZONE, vals)
    states = [m for m in units["municipalities"].values()]
    abbr_order = [m[1] for m in __import__("pipeline.build.world", fromlist=["MUNICIPALITIES"]).MUNICIPALITIES]
    for lid, group, name, short, icon, emoji, unit, fmt, ramp, scale, key, source, desc in MUNI_LENSES:
        vals = [None] * n
        for i in land_q:
            v = units["municipalities"][abbr_order[owner[i]]].get(key)
            vals[i] = None if v is None else round(v, 4)
        add(lid, group, name, short, icon, emoji, unit, fmt, ramp, scale, source, desc, NOTE_MUNI, vals)

    # gridded lenses (hexes of Qatar only)
    def grid_lens(lid, group, name, short, icon, emoji, unit, fmt, ramp, scale, source, desc, note, fn, domain=None, land="qatar"):
        vals = [None] * n
        for i in range(n):
            if water[i] != 0 or (land == "qatar" and owner[i] < 0):
                continue
            v = fn(i)
            vals[i] = None if v is None else round(v, 4)
        add(lid, group, name, short, icon, emoji, unit, fmt, ramp, scale, source, desc, note, vals, domain)

    pop25, pop15 = grids["pop"]["2025"], grids["pop"]["2015"]
    grid_lens("pop_density", "people", "Residents per km2 (modelled, 2025)", "Residents per km2 (2025)", "l-people",
              "\U0001F465", "people per km2", "int", "plum", "log", "qa_worldpop",
              "WorldPop modelled residents of 2025 on each hex (about 0.42 km2), adjusted to the national total.",
              "Gridded (hexes of 0.42 km2). A model, not a count: use the census lenses for exact figures.",
              lambda i: pop25[i] / hex_km2)
    grid_lens("pop_change", "growth", "Residents added 2015-2025 per km2 (modelled)", "Residents added (modelled)", "l-density", "\U0001F4C8",
              "people per km2", "float", "teal", "linear", "qa_worldpop",
              "Change in WorldPop modelled residents between 2015 and 2025, per km2 of hex.",
              "Gridded (hexes of 0.42 km2). Declines are shown at the low end of the scale.",
              lambda i: (pop25[i] - pop15[i]) / hex_km2)
    b = grids["built_m2"]
    hexm2 = hex_km2 * 1e6
    grid_lens("builtup", "land", "Built-up share of the hex (2020)", "Built-up", "l-developed", "\U0001F3D8", "share of hex",
              "pct", "built", "linear", "qa_ghsl", "Built-up surface of 2020 from the Global Human Settlement Layer, as a share of the hex.",
              "Gridded (hexes of 0.42 km2).", lambda i: min(1.0, b["2020"][i] / hexm2))
    grid_lens("builtup_time", "growth", "Built-up land since 1975", "Built-up since 1975", "l-developed", "\U0001F3D8", "share of hex",
              "pct", "built", "linear", "qa_ghsl", "Built-up surface per hex at each epoch from 1975 to 2020 (GHSL); the lens shows 2020 and plays the earlier epochs on the motion clock.",
              "Per hex of 0.42 km2.", lambda i: min(1.0, b["2020"][i] / hexm2))
    grid_lens("builtup_growth", "growth", "Built-up land added 2000-2020", "Built-up added", "l-density", "\U0001F3D7",
              "share of hex", "pct", "rust", "linear", "qa_ghsl",
              "Built-up surface of 2020 minus that of 2000 (GHSL), as a share of the hex.",
              "Gridded (hexes of 0.42 km2). New land reclaimed from the sea (Lusail, The Pearl) counts where hexes hold land.",
              lambda i: max(0.0, (b["2020"][i] - b["2000"][i]) / hexm2))
    grid_lens("hot_days", "land", "Days of 45 C or more, June to August", "Days of 45 C", "l-disasters", "\U0001F321",
              "days per summer", "float", "fire", "linear", "qa_climate",
              "Mean number of days per summer (June to August, 2015 to 2026) on which the daily maximum air temperature at 2 m reached 45 C (ERA5-Land).",
              "Reanalysis on a 0.2 degree lattice (about 20 km), smoothed between points: it shows the gradient from the coast to the interior, not single streets.",
              lambda i: grids["hot45"][i])
    grid_lens("summer_tmax", "land", "Mean daily maximum, June to August", "Summer daily maximum", "l-disasters",
              "\U0001F321", "degrees C", "float", "fire", "linear", "qa_climate",
              "Mean of the daily maximum air temperature at 2 m in June to August, 2015 to 2026 (ERA5-Land).",
              "Reanalysis on a 0.2 degree lattice (about 20 km), smoothed between points.", lambda i: grids["summer_tmax"][i])
    grid_lens("elevation", "land", "Elevation", None, "l-disasters", "\u26f0", "m above sea level", "float", "dune",
              "linear", "qa_geo_etopo", "Land elevation from NOAA ETOPO 2022 (15 arc-second), mean at the hex.",
              "Qatar is flat: the highest point is 103 m.", lambda i: elev[i], domain=[0, 60])
    grid_lens("roads", "land", "Main road length per km2", "Main roads", "l-commute", "\U0001F6E3", "km per km2", "float",
              "built", "linear", "qa_osm_hot", "Length of motorways, trunk, primary and secondary roads (OpenStreetMap) per km2 of hex.",
              "Gridded (hexes of 0.42 km2). Lengths are measured on simplified lines (28 m).",
              lambda i: grids["road_km"][i] / hex_km2)
    grid_lens("farmland", "land", "Farmland share of the hex", "Farmland", "l-farmland", "\U0001F33E", "share of hex", "pct",
              "farm", "linear", "qa_geo_worldcover", "Share of the hex that is cropland in ESA WorldCover 2021 (irrigated farms).",
              "Gridded (hexes of 0.42 km2).", lambda i: pct["crop"][i] / 100 if cover[i] else None)
    grid_lens("trees", "land", "Tree and shrub cover", "Trees and shrubs", "l-forest", "\U0001F333", "share of hex",
              "pct", "forest", "linear", "qa_geo_worldcover", "Share of the hex that is tree cover or shrubland in ESA WorldCover 2021.",
              "Gridded (hexes of 0.42 km2).", lambda i: (pct["forest"][i] + pct["shrub"][i]) / 100 if cover[i] else None)

    out = {
        "vintage": "Census 2020 and 2015; KAHRAMAA 2025; WorldPop R2025A; GHSL R2023A; WorldCover 2021; ERA5-Land 2015-2026; OpenStreetMap 2026-11",
        "groups": GROUPS, "lenses": lenses,
    }
    write_web("lenses.json", out)
    print(f"    {len(lenses)} lenses")


def check(web_dir):
    p = Path(web_dir) / "lenses.json"
    if not p.exists():
        return [("NOTE", "lenses.json missing")]
    d = json.loads(p.read_text())
    out = [("PASS", f"{len(d['lenses'])} lenses")]
    for l in d["lenses"]:
        filled = sum(v is not None for v in l["values"])
        if not filled:
            out.append(("FAIL", f"lens {l['id']} has no values"))
        for key in ("source", "description", "unit"):
            if not l.get(key):
                out.append(("FAIL", f"lens {l['id']} lacks {key}"))
    return out
