"""Gridded data on the map hexes: population (WorldPop), built-up surface (GHSL), summer heat (ERA5-Land), road length
(OpenStreetMap). Saves the interim "_grids" that the lens, timeline and unit builders read."""

from __future__ import annotations

import math

from ..core.geo import MAP_SCALE, QA_ALBERS, Albers, MapProjection
from ..core.hexgrid import HexGrid
from ..core.store import load_interim, save_interim

REQUIRES = ["_world", "qa_worldpop", "qa_ghsl", "qa_climate", "qa_osm_hot"]
PRODUCES = ["_grids"]

HEX_KM2 = 1.5 * math.sqrt(3) * (5.0 / MAP_SCALE) ** 2  # real km2 of one hex (0.4157)


def projection(world):
    p = world["projection"]
    return MapProjection(p["min_x"], p["max_y"], p["margin"], p.get("scale", MAP_SCALE))


def build() -> None:
    world = load_interim("_world")
    grid = HexGrid(**world["grid"])
    proj = projection(world)
    owner, water = world["owner"], world["water"]
    n = grid.size

    def place(geo, cells):
        """Sum raster pixels (r, c, value) into hexes."""
        out = [0.0] * n
        lon0, top, dx, dy = geo["lon0"], geo["lat_top"], geo["dx"], geo["dy"]
        for r, c, v in cells:
            x, y = proj(lon0 + (c + 0.5) * dx, top - (r + 0.5) * dy)
            i = grid.cell_at(x, y)
            if i >= 0:
                out[i] += v
        return out

    wp = load_interim("qa_worldpop")
    pop = {y: place(wp["geo"], cells) for y, cells in wp["years"].items()}
    gh = load_interim("qa_ghsl")
    # GHSL pixels carry no geo of their own beyond the window origin (lon0, lat_top, dx, dy are those of the window)
    built = {e: place(gh["geo"], cells) for e, cells in gh["epochs"].items()}  # m2 of built-up surface per hex

    # Summer heat: inverse-distance weighted mean of the nearest ERA5-Land points (within 0.25 degree)
    cl = load_interim("qa_climate")["points"]
    hot45, summer = [None] * n, [None] * n
    for i in range(n):
        if water[i] != 0 or owner[i] == -2:
            continue
        lon, lat = proj.inverse(*grid.center(*grid.col_row(i)))
        num = den = a = 0.0
        for p in cl:
            d = math.hypot((p["lon"] - lon) * math.cos(math.radians(lat)), p["lat"] - lat)
            if d < 0.25:
                w = 1.0 / (d + 0.03) ** 2
                num += w * p["hot45"]
                a += w * p["summer_tmax"]
                den += w
        if den:
            hot45[i], summer[i] = round(num / den, 1), round(a / den, 1)

    # Road length (real km) per hex: motorway to secondary, sampled every 40 m
    roads = load_interim("qa_osm_hot")["roads"]
    road_km = [0.0] * n
    for rd in roads:
        pts = [proj(lon, lat) for lon, lat in rd["pts"]]
        for (ax, ay), (bx, by) in zip(pts, pts[1:]):
            L = math.hypot(bx - ax, by - ay) / MAP_SCALE  # real km
            k = max(1, int(L / 0.04))
            for s in range(k):
                t = (s + 0.5) / k
                i = grid.cell_at(ax + (bx - ax) * t, ay + (by - ay) * t)
                if i >= 0:
                    road_km[i] += L / k

    save_interim("_grids", {
        "hex_km2": HEX_KM2,
        "pop": {y: [round(v, 1) for v in a] for y, a in pop.items()},
        "built_m2": {e: [round(v) for v in a] for e, a in built.items()},
        "hot45": hot45, "summer_tmax": summer, "road_km": [round(v, 3) for v in road_km],
        "_files": [],
    })
    for y, a in pop.items():
        print(f"    population {y}: {sum(a):,.0f} on {sum(1 for v in a if v > 0)} hexes")
