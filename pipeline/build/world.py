"""The map itself: hex grid, land and water, relief, land cover, municipalities and zones of Qatar.

Map km are 12.5 times real km (core.geo MAP_SCALE): the renderer is tuned for 5 km hexes, and a hex here is 0.4 km
across its corners. Also saves interim "_world" (grid + projection + per-cell municipality/zone/water/cover) so the
other builders can drop their data onto the same hexes.
"""

from __future__ import annotations

import math
from collections import Counter, deque

from ..core.geo import MAP_SCALE, QA_ALBERS, QA_LAT, QA_LON, Albers, MapProjection, Shape, ShapeIndex
from ..core.hexgrid import SQRT3, HexGrid
from ..core.store import load_interim, load_interim_payload, save_interim, write_web

REQUIRES = ["qa_geo_cod", "qa_geo_ne", "qa_geo_etopo", "qa_geo_worldcover", "qa_osm_land"]
PRODUCES = ["_world", "world.json", "coast.json"]

HEX_RADIUS_KM = 5.0  # map km; 0.4 real km
REAL_PER_MAP = 1.0 / MAP_SCALE
MARGIN_KM = 0.0

WATER, FOREIGN = -1, -2  # cell owner codes (besides municipality index >= 0)
UNKNOWN = -3  # land that no outline owns yet (resolved before the arrays are written)

LAND, OCEAN, COAST, LAKE = range(4)
COAST_HEXES = 8  # sea within this many hexes (3.2 km) of land is coastal water
WATER_TABLE = [
    {"id": LAND, "name": "Land", "rule": "At least 4 of the hex's 7 sample points (centre + 6) fall on OpenStreetMap land."},
    {"id": OCEAN, "name": "Open sea", "color": "#1d3f63", "rule": "Sea more than 8 hexes (3.2 km) from land."},
    {"id": COAST, "name": "Coastal water", "color": "#2f7aa0", "rule": "Sea within 8 hexes (3.2 km) of land."},
    {"id": LAKE, "name": "Lake", "color": "#3a80b0", "rule": "Not used in Qatar."},
]
WATER_NOTE = (
    "Land and sea come from the OpenStreetMap land polygons (the coast as mapped today). Zone outlines (OCHA COD-AB, "
    "Planning and Statistics Authority) give each land hex its zone; reclaimed land outside the 2015 outlines takes the "
    "zone of the nearest hex. Land narrower than a hex (The Pearl, Gewan Island, runways, headlands) is drawn from the "
    "same polygons as a vector over the hexes at close zoom (coast.json)."
)

FLAT, HILLS, MOUNTAINS, PEAKS = range(4)
HILLS_RANGE_M, MOUNTAINS_RANGE_M = 8.0, 40.0
RELIEF_TABLE = [
    {"id": FLAT, "name": "Flat", "rule": f"Elevation range inside the hex under {HILLS_RANGE_M:g} m."},
    {"id": HILLS, "name": "Hills", "rule": f"Elevation range of {HILLS_RANGE_M:g} m or more (escarpments, "
     "the Dukhan anticline, quarries)."},
    {"id": MOUNTAINS, "name": "Mountains", "rule": f"Elevation range of {MOUNTAINS_RANGE_M:g} m or more."},
    {"id": PEAKS, "name": "Peaks", "rule": "Not used in Qatar (the highest point is 103 m)."},
]
RELIEF_NOTE = (
    "From ETOPO 2022 (15 arc-second, about 460 m by 420 m) read at the hex centre and six points around it. "
    "Water hexes are always flat."
)

URBAN_MIN_PCT = 30
COVER = [
    (1, "forest_deciduous", "Trees", "#5b7f3a", [10], "Tree cover (WorldCover 10) is the largest group and the "
     "hex has farmland or built-up land around it (palm groves, plantations, parks)."),
    (2, "forest_evergreen", "Trees (dense)", "#3c6a3a", [10], "Not used in Qatar."),
    (3, "forest_mixed", "Trees and shrubs", "#5e7a43", [10], "Tree cover (WorldCover 10) is the largest group."),
    (4, "scrub", "Desert scrub", "#b9ab72", [20], "Shrubland (WorldCover 20) is the largest group."),
    (5, "grassland", "Grassland", "#a6b35e", [30, 100], "Not used in Qatar."),
    (6, "pasture", "Grass and rawdat", "#9fb55a", [30], "Grassland (WorldCover 30) is the largest group: the "
     "rawdat depressions with grass after rain."),
    (7, "cropland", "Farmland", "#a9b54f", [40], "Cropland (WorldCover 40) is the largest group: irrigated farms."),
    (8, "wetland", "Mangrove and marsh", "#4f8a6e", [90, 95], "Herbaceous wetland (90) or mangrove (95) is the "
     "largest group."),
    (9, "urban", "Built-up", "#9a8f84", [50], f"Built-up land (WorldCover 50) is {URBAN_MIN_PCT}% or more of the "
     "hex's land, whatever else is there."),
    (10, "barren", "Sand, gravel and sabkha", "#d3c08c", [60], "Bare or sparse vegetation (WorldCover 60: sand, "
     "limestone pavement, salt flats) is the largest group."),
    (11, "ice", "Snow and ice", "#e8eef2", [70], "Not used in Qatar."),
]
COVER_NOTE = (
    "From ESA WorldCover 2021 (read at 1/3000 degree, about 33 m by 37 m), sampled on a 60 m lattice inside each hex "
    "(about 115 points). Water and no-data points are ignored; shares are of the remaining land points, rounded to "
    "whole percent, and the built-up threshold is applied to the rounded share. Neighbouring countries get a cover "
    "class for the map art; their shares (pct) stay 0."
)
WC_GROUPS = {"forest": (10,), "scrub": (20,), "grass": (30, 100), "crop": (40,), "wetland": (90, 95),
             "barren": (60,), "ice": (70,)}
GROUP_ID = {"scrub": 4, "crop": 7, "wetland": 8, "barren": 10, "ice": 11, "grass": 6}
URBAN_ID = 9
PCT = {"forest": (10,), "crop": (40,), "pasture": (), "grass": (), "shrub": (20,), "wetland": (90, 95),
       "developed": (50,)}
LATTICE_KM = 0.75  # map km (60 m)

SPIT_MIN_KM2 = 0.4 * MAP_SCALE ** 2 * 0.01  # 0.04 real km2 in map km2 units: islets of 4 ha
SPIT_RES_KM = 0.8  # map km (64 m)

MUNICIPALITIES = [  # COD-AB code, abbr, name (the municipalities' own English names), Arabic
    ("QAT006", "DO", "Doha"), ("QAT003", "RA", "Al Rayyan"), ("QAT005", "WA", "Al Wakrah"),
    ("QAT007", "US", "Umm Salal"), ("QAT002", "KH", "Al Khor and Al Thakhira"), ("QAT004", "SM", "Al Shamal"),
    ("QAT001", "DA", "Al Daayen"), ("QAT008", "SH", "Al Shahaniya"),
]


def short_name(name: str, limit: int = 28) -> str:
    """The first parts of a long official zone name ("A - B - C - D"), whole parts only, at most `limit` characters."""
    parts = [p.strip() for p in name.split(" - ")]
    out = parts[0]
    for p in parts[1:]:
        if len(out) + 3 + len(p) > limit:
            break
        out += " - " + p
    return out


def classify_relief(rng: float) -> int:
    if rng >= MOUNTAINS_RANGE_M:
        return MOUNTAINS
    if rng >= HILLS_RANGE_M:
        return HILLS
    return FLAT


def dominant_cover(counts: Counter, land: int) -> int:
    """Cover id for a hex from its WorldCover class counts (land = points that are not water or no-data)."""
    if not land:
        return 0
    if round(100 * counts[50] / land) >= URBAN_MIN_PCT:
        return URBAN_ID
    best, best_n = None, 0
    for g, codes in WC_GROUPS.items():
        n = sum(counts[c] for c in codes)
        if n > best_n:
            best, best_n = g, n
    if best is None:
        return 0
    if best == "forest":
        return 3
    return GROUP_ID[best]


def land_pct(counts: Counter, land: int) -> dict[str, int]:
    out = {k: round(100 * sum(counts[c] for c in codes) / land) for k, codes in PCT.items()}
    out["pasture"] = round(100 * counts[30] / land)
    out["grass"] = 0
    return out


# --- geometry helpers (map km) ---------------------------------------------------------------------------------


def inscribed_window(albers: Albers, lon=QA_LON, lat=QA_LAT, n: int = 200) -> tuple[float, float, float, float]:
    """(min_x, min_y, max_x, max_y) in real Albers km of the largest axis-aligned rectangle inside the lon/lat window."""
    west = [albers(lon[0], lat[0] + (lat[1] - lat[0]) * k / n)[0] for k in range(n + 1)]
    east = [albers(lon[1], lat[0] + (lat[1] - lat[0]) * k / n)[0] for k in range(n + 1)]
    south = [albers(lon[0] + (lon[1] - lon[0]) * k / n, lat[0])[1] for k in range(n + 1)]
    north = [albers(lon[0] + (lon[1] - lon[0]) * k / n, lat[1])[1] for k in range(n + 1)]
    return max(west), max(south), min(east), min(north)


def douglas_peucker(pts, tol):
    if len(pts) < 3:
        return list(pts)
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        a, b = stack.pop()
        (ax, ay), (bx, by) = pts[a], pts[b]
        dx, dy = bx - ax, by - ay
        L = math.hypot(dx, dy)
        best, best_d = -1, tol
        for k in range(a + 1, b):
            px, py = pts[k]
            d = abs(dy * (px - ax) - dx * (py - ay)) / L if L else math.hypot(px - ax, py - ay)
            if d > best_d:
                best, best_d = k, d
        if best >= 0:
            keep[best] = True
            stack += [(a, best), (best, b)]
    return [p for p, k in zip(pts, keep) if k]


def chaikin_closed(ring, rounds=2):
    for _ in range(rounds):
        out = []
        n = len(ring)
        for k in range(n):
            (x0, y0), (x1, y1) = ring[k], ring[(k + 1) % n]
            out += [(0.75 * x0 + 0.25 * x1, 0.75 * y0 + 0.25 * y1), (0.25 * x0 + 0.75 * x1, 0.25 * y0 + 0.75 * y1)]
        ring = out
    return ring


def ring_area(ring):
    return 0.5 * sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(ring, ring[1:] + ring[:1]))


def trace_rings(pixels):
    """Outlines of a set of raster pixels (row, col) as closed rings of pixel-corner vertices (row, col)."""
    nxt: dict = {}

    def edge(a, b):
        nxt.setdefault(a, []).append(b)

    for r, c in pixels:
        if (r - 1, c) not in pixels:
            edge((r, c + 1), (r, c))
        if (r + 1, c) not in pixels:
            edge((r + 1, c), (r + 1, c + 1))
        if (r, c - 1) not in pixels:
            edge((r, c), (r + 1, c))
        if (r, c + 1) not in pixels:
            edge((r + 1, c + 1), (r, c + 1))
    rings = []
    while nxt:
        start = next(iter(nxt))
        ring = [start]
        prev, cur = None, start
        while True:
            outs = nxt.get(cur)
            if not outs:
                break
            if len(outs) > 1 and prev is not None:
                din = (cur[0] - prev[0], cur[1] - prev[1])
                outs.sort(key=lambda o: _turn(din, (o[0] - cur[0], o[1] - cur[1])))
            nb = outs.pop(0)
            if not outs:
                del nxt[cur]
            prev, cur = cur, nb
            if cur == start:
                break
            ring.append(cur)
        if len(ring) >= 4:
            rings.append(ring)
    return rings


def _turn(din, dout) -> int:
    cross = din[1] * dout[0] - din[0] * dout[1]
    return 0 if cross < 0 else 1 if cross == 0 else 2


def components(pixels):
    seen: set = set()
    out = []
    for p in pixels:
        if p in seen:
            continue
        comp = {p}
        seen.add(p)
        q = deque([p])
        while q:
            r, c = q.popleft()
            for nb in ((r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1)):
                if nb in pixels and nb not in seen:
                    seen.add(nb)
                    comp.add(nb)
                    q.append(nb)
        out.append(comp)
    return out


def rasterise_in_cells(shapes, cells, grid, res):
    """Pixels (row, col) of a `res` map-km raster whose centre lies inside any of `shapes` and inside one of `cells`."""
    if not cells:
        return set()
    R = grid.radius
    boxes = {}
    for i in cells:
        cx, cy = grid.center(*grid.col_row(i))
        boxes[i] = (int((cx - R) / res), int((cx + R) / res) + 1, int((cy - R) / res), int((cy + R) / res) + 1)
    rows_needed = {r for b in boxes.values() for r in range(b[2], b[3] + 1)}
    y_lo, y_hi = min(rows_needed) * res, (max(rows_needed) + 1) * res
    x_lo = min(b[0] for b in boxes.values()) * res
    x_hi = (max(b[1] for b in boxes.values()) + 1) * res
    cross: dict = {}
    for k, sh in enumerate(shapes):
        x0, y0, x1, y1 = sh.bbox
        if x1 < x_lo or x0 > x_hi or y1 < y_lo or y0 > y_hi:
            continue
        for ring in sh.rings:
            for (ax, ay), (bx, by) in zip(ring, ring[1:] + ring[:1]):
                if ay == by:
                    continue
                lo, hi = (ay, by) if ay < by else (by, ay)
                for r in range(max(int(lo / res - 0.5) + 1, 0), int(hi / res - 0.5) + 1):
                    if r not in rows_needed:
                        continue
                    y = (r + 0.5) * res
                    if lo <= y < hi:
                        cross.setdefault(r, {}).setdefault(k, []).append(ax + (y - ay) * (bx - ax) / (by - ay))
    spans: dict = {}
    for r, per in cross.items():
        sp = []
        for xs in per.values():
            xs.sort()
            sp += [(xs[j], xs[j + 1]) for j in range(0, len(xs) - 1, 2)]
        spans[r] = sorted(sp)
    out = set()
    for i, (c0, c1, r0, r1) in boxes.items():
        for r in range(r0, r1 + 1):
            sp = spans.get(r)
            if not sp:
                continue
            y = (r + 0.5) * res
            for a, b in sp:
                if b < c0 * res or a > (c1 + 1) * res:
                    continue
                for c in range(max(c0, int(a / res - 0.5) + 1), min(c1, int(b / res - 0.5)) + 1):
                    if grid.cell_at((c + 0.5) * res, y) == i:
                        out.add((r, c))
    return out


def hex_lattice(radius: float, step: float):
    half_w = SQRT3 / 2 * radius
    n = int(radius // step) + 1
    out = []
    for iy in range(-n, n + 1):
        for ix in range(-n, n + 1):
            x, y = (ix + 0.5) * step, (iy + 0.5) * step
            if abs(x) <= half_w and abs(y) <= radius - abs(x) / SQRT3:
                out.append((x, y))
    return out


def majority(values, centre):
    counts = Counter(values)
    top = max(counts.values())
    tied = [v for v in counts if counts[v] == top]
    return centre if centre in tied else tied[0]


class LandMask:
    """A raster of the OpenStreetMap land at `res` map km (even-odd scanline fill), for O(1) point lookups."""

    def __init__(self, polygons, width, height, res=0.5):
        self.res = res
        self.cols, self.rows = int(width / res) + 2, int(height / res) + 2
        cross = [[] for _ in range(self.rows)]
        for rings in polygons:
            for ring in rings:
                for (ax, ay), (bx, by) in zip(ring, ring[1:] + ring[:1]):
                    if ay == by:
                        continue
                    lo, hi = (ay, by) if ay < by else (by, ay)
                    for r in range(max(int(lo / res - 0.5) + 1, 0), min(int(hi / res - 0.5) + 1, self.rows)):
                        y = (r + 0.5) * res
                        if lo <= y < hi:
                            cross[r].append(ax + (y - ay) * (bx - ax) / (by - ay))
        self.data = [bytearray(self.cols) for _ in range(self.rows)]
        for r, xs in enumerate(cross):
            xs.sort()
            row = self.data[r]
            for j in range(0, len(xs) - 1, 2):
                c0 = max(int(xs[j] / res - 0.5) + 1, 0)
                c1 = min(int(xs[j + 1] / res - 0.5) + 1, self.cols)
                if c1 > c0:
                    row[c0:c1] = b"\x01" * (c1 - c0)

    def locate(self, x, y):
        r, c = int(y / self.res), int(x / self.res)
        return 1 if 0 <= r < self.rows and 0 <= c < self.cols and self.data[r][c] else -1


# --- build --------------------------------------------------------------------------------------------------------


def build() -> None:
    cod = load_interim("qa_geo_cod")
    ne = load_interim("qa_geo_ne")
    etopo = load_interim("qa_geo_etopo")
    wc = load_interim("qa_geo_worldcover")
    osm_land = load_interim("qa_osm_land")

    # --- units: municipalities (states) and zones (counties) -----------------------------------------------------
    muni_idx = {m[0]: k for k, m in enumerate(MUNICIPALITIES)}
    # Census zones are numbered 1 to 98. COD-AB also holds QAT004099 ("99", 2.7 km2, Al Shamal): no census record, left out.
    zones = sorted((z for z in cod["zones"] if z["zone"] <= 98), key=lambda z: z["zone"])
    zone_muni = [muni_idx[z["municipality"]] for z in zones]

    # --- projection and grid ----------------------------------------------------------------------------------------
    albers = Albers(**QA_ALBERS)
    x0, y0, x1, y1 = inscribed_window(albers)
    proj = MapProjection(x0, y1, MARGIN_KM)
    width, height = (x1 - x0) * MAP_SCALE + 2 * MARGIN_KM, (y1 - y0) * MAP_SCALE + 2 * MARGIN_KM
    grid = HexGrid.covering(width, height, HEX_RADIUS_KM)
    print(f"    grid {grid.cols}x{grid.rows} = {grid.size} hexes of {HEX_RADIUS_KM * REAL_PER_MAP:g} km; "
          f"map {width / MAP_SCALE:.0f} x {height / MAP_SCALE:.0f} km")

    def shape(rings):
        return Shape([[proj(lon, lat) for lon, lat in r] for r in rings])

    zone_shapes = [shape(z["rings"]) for z in zones]
    zone_idx = ShapeIndex(zone_shapes, cell_km=100)
    muni_shapes = [shape(m["rings"]) for m in cod["municipalities"]]
    muni_of_shape = [muni_idx[m["code"]] for m in cod["municipalities"]]
    muni_index = ShapeIndex(muni_shapes, cell_km=200)
    foreign_shapes = [shape(c["rings"]) for c in ne["countries"]]
    foreign_idx = ShapeIndex(foreign_shapes, cell_km=300)
    land_polys = [[[proj(lon, lat) for lon, lat in r] for r in rings] for rings in osm_land["polygons"]]
    land_idx = LandMask(land_polys, width, height)  # the coast as OpenStreetMap maps it today

    # --- elevation: bilinear ETOPO at hex sample points ---------------------------------------------------------------
    erows, e_cols = etopo["rows"], etopo["cols"]
    e_lon0, e_top, e_step = etopo["lon0"], etopo["lat_top"], etopo["step"]

    def elev_at(lon, lat):
        fx, fy = (lon - e_lon0) / e_step, (e_top - lat) / e_step
        c, r = math.floor(fx), math.floor(fy)
        if not (0 <= c < e_cols - 1 and 0 <= r < len(erows) - 1):
            return None
        tx, ty = fx - c, fy - r
        v = [erows[r][c], erows[r][c + 1], erows[r + 1][c], erows[r + 1][c + 1]]
        if any(x is None for x in v):
            ok = [x for x in v if x is not None]
            return sum(ok) / len(ok) if ok else None
        return (v[0] * (1 - tx) + v[1] * tx) * (1 - ty) + (v[2] * (1 - tx) + v[3] * tx) * ty

    # --- ownership: majority of 7 sample points ---------------------------------------------------------------------
    R = HEX_RADIUS_KM
    offsets = [(0.0, 0.0)] + [(0.6 * R * math.cos(math.radians(60 * k - 30)), 0.6 * R * math.sin(math.radians(60 * k - 30)))
                              for k in range(6)]
    owner = [WATER] * grid.size
    water = [OCEAN] * grid.size
    county_samples: list[list[int]] = [[] for _ in range(grid.size)]
    centre_ll = [None] * grid.size
    elev_samples: list[list[float]] = [[] for _ in range(grid.size)]
    for i in range(grid.size):
        cx, cy = grid.center(*grid.col_row(i))
        centre_ll[i] = proj.inverse(cx, cy)
        kinds, zsmp = [], []
        for dx, dy in offsets:
            x, y = cx + dx, cy + dy
            if land_idx.locate(x, y) < 0:
                kinds.append("sea")
                zsmp.append(-1)
                continue
            z = zone_idx.locate(x, y)
            if z < 0:
                m = muni_index.locate(x, y)  # a gap between zone outlines: the municipality still owns it
                kind = muni_of_shape[m] if m >= 0 else None
            else:
                kind = zone_muni[z]
            zsmp.append(z)
            if kind is not None:
                kinds.append(kind)
            elif foreign_idx.locate(x, y) >= 0:
                kinds.append(FOREIGN)
            else:
                kinds.append(UNKNOWN)  # land with no owner yet: reclaimed land outside the 2015 outlines
        land = [k for k in kinds if k != "sea"]
        if len(land) * 2 > len(kinds):
            pl = [k for k in land if isinstance(k, int) and k >= 0]
            n_foreign = sum(1 for k in land if k == FOREIGN)
            if pl and len(pl) >= n_foreign:
                owner[i] = majority(pl, kinds[0])
                county_samples[i] = zsmp
            elif n_foreign:
                owner[i] = FOREIGN
            else:
                owner[i] = UNKNOWN
            water[i] = LAND

    # Reclaimed land outside the 2015 zone outlines (Gewan Island, the Qetaifan islands, new waterfront) takes the owner
    # and zone of the nearest owned land hex (breadth-first over the grid, at most 24 hexes = 9.6 km away).
    unknown = [i for i in range(grid.size) if owner[i] == UNKNOWN]
    if unknown:
        src = {i: i for i in range(grid.size) if owner[i] >= 0 or owner[i] == FOREIGN}
        frontier = list(src)
        for _ in range(24):
            nxt = []
            for i in frontier:
                for j in grid.neighbours(i):
                    if j not in src:
                        src[j] = src[i]
                        nxt.append(j)
            frontier = nxt
        for i in unknown:
            o = src.get(i)
            if o is None:
                owner[i], water[i] = WATER, OCEAN
                continue
            owner[i] = owner[o]
            county_samples[i] = [county_samples[o][0] if county_samples[o] else -1] + [-1] * 6 if owner[o] >= 0 else []
    print(f"    {len(unknown)} land hexes outside every outline took the owner of the nearest owned hex")

    # ETOPO samples per hex (centre and six points around it), for elevation and relief.
    for i in range(grid.size):
        cx, cy = grid.center(*grid.col_row(i))
        for dx, dy in offsets:
            lon, lat = proj.inverse(cx + dx, cy + dy)
            v = elev_at(lon, lat)
            if v is not None:
                elev_samples[i].append(v)

    # --- zone of each Qatari hex ------------------------------------------------------------------------------------
    county = [-1] * grid.size
    borrowed = 0
    for i in range(grid.size):
        smp = county_samples[i]
        if smp and owner[i] >= 0 and max(smp) < 0:
            nb = [k for j in grid.neighbours(i) if owner[j] == owner[i] for k in county_samples[j] if k >= 0]
            if nb:
                smp[0] = Counter(nb).most_common(1)[0][0]
                borrowed += 1
    for i, smp in enumerate(county_samples):
        if owner[i] < 0:
            continue
        valid = [k for k in smp if k >= 0]
        if not valid:
            continue
        same = [k for k in valid if zone_muni[k] == owner[i]]
        pool = same or valid
        county[i] = smp[0] if smp[0] in pool else Counter(pool).most_common(1)[0][0]
    sampled = {k for smp in county_samples for k in smp if k >= 0}
    unsampled = []
    for k, z in enumerate(zones):
        if k not in sampled or k not in {c for c in county if c >= 0}:
            unsampled.append({"code": z["code"], "name": z["name"], "reason": f"smaller than a hex ({z['area_km2']} km2)"
                              if z["area_km2"] < 0.8 else "its land lies in hexes owned by a neighbouring zone"})
    print(f"    {borrowed} hexes borrowed a neighbour's zone; {len(zones) - len({c for c in county if c >= 0})} of "
          f"{len(zones)} zones are the zone of no hex")

    # --- elevation, relief, water classes -----------------------------------------------------------------------------
    elev = [0] * grid.size
    relief = [FLAT] * grid.size
    elev_max = [0] * grid.size
    no_elev = 0
    # sea elevation from samples; land from samples with the sea floor ignored
    for i in range(grid.size):
        smp = elev_samples[i]
        if not smp:
            no_elev += 1
            elev[i] = -50 if water[i] != LAND else 0
            continue
        if water[i] == LAND:
            up = [v for v in smp if v >= -30]
            m = sum(up) / len(up) if up else 0.0
            elev[i] = round(max(m, -5))
            elev_max[i] = max(0, round(max(up))) if up else 0
            relief[i] = classify_relief(max(up) - min(up)) if len(up) >= 2 else FLAT
        else:
            neg = [v for v in smp if v < 0]
            elev[i] = round(sum(neg) / len(neg)) if neg else -1
    # fill hexes without samples (the window edge) from neighbours
    # coastal vs open sea: distance in hexes from land
    dist = [-1] * grid.size
    queue = deque()
    for i in range(grid.size):
        if water[i] == LAND:
            dist[i] = 0
            queue.append(i)
    while queue:
        i = queue.popleft()
        for j in grid.neighbours(i):
            if dist[j] < 0:
                dist[j] = dist[i] + 1
                queue.append(j)
    for i in range(grid.size):
        if water[i] != LAND:
            water[i] = COAST if 0 <= dist[i] <= COAST_HEXES else OCEAN
    print(f"    {no_elev} hexes without elevation samples")

    # --- land cover ------------------------------------------------------------------------------------------------
    wc_rows, wc_legend = wc["rows"], wc["legend"]
    wc_lon0, wc_top, wc_step, wc_cols, wc_n = wc["lon0"], wc["lat_top"], wc["step"], wc["cols"], len(wc["rows"])
    lattice = hex_lattice(HEX_RADIUS_KM, LATTICE_KM)
    cover = [0] * grid.size
    pct = {k: [0] * grid.size for k in PCT}
    no_cover = 0
    km_deg = 111.195
    for i in range(grid.size):
        if water[i] != LAND:
            continue
        lon_c, lat_c = centre_ll[i]
        kx = 1.0 / (MAP_SCALE * km_deg * math.cos(math.radians(lat_c)))  # degrees of longitude per map km
        ky = 1.0 / (MAP_SCALE * km_deg)
        cnt = Counter()
        for ox, oy in lattice:
            lon, lat = lon_c + ox * kx, lat_c - oy * ky
            r, c = int((wc_top - lat) / wc_step), int((lon - wc_lon0) / wc_step)
            if 0 <= r < wc_n and 0 <= c < wc_cols:
                cnt[wc_legend[wc_rows[r][c]]] += 1
        land_n = sum(n for code, n in cnt.items() if code not in (0, 80))
        cover[i] = dominant_cover(cnt, land_n)
        if cover[i] == 3 and (cnt[40] + cnt[50]) * 4 < land_n:
            cover[i] = 3
        if not land_n:
            no_cover += 1
            continue
        if owner[i] >= 0:
            for k, v in land_pct(cnt, land_n).items():
                pct[k][i] = v
    print(f"    {len(lattice)} land-cover points per hex; {no_cover} land hexes without land-cover points")

    # --- coast: the OpenStreetMap land polygons in map km, drawn over the hexes at close zoom ---------------------------------
    # (islands, reclaimed land and runways are narrower than a hex; the vector keeps their shape)
    coast = []
    n_pts = 0
    for rings in osm_land["polygons"]:
        out_rings = []
        for r in rings:
            pts = douglas_peucker([proj(lon, lat) for lon, lat in r], 0.03)  # 2.4 m
            if len(pts) >= 4:
                out_rings.append([round(v, 2) for p_ in pts for v in p_])
                n_pts += len(pts)
        if out_rings:
            coast.append(out_rings)
    write_web("coast.json", {"version": 1, "vintage": load_interim_payload("qa_osm_land").get("vintage"),
                             "sources": ["qa_osm_land"], "polygons": coast,
                             "rules": ["Land polygons of the OpenStreetMap coastline, clipped to the map window and drawn over the hexes at close zoom, so reclaimed land such as The Pearl, Gewan Island, the Qetaifan islands, Lusail, Hamad International Airport and Hamad Port keeps its shape."]})
    spits = []
    print(f"    coast: {len(coast)} polygons, {n_pts} points")

    # --- output ------------------------------------------------------------------------------------------------------
    cover_table = [{"id": 0, "key": "none", "name": "None", "rule": "Water, or no WorldCover land points."}] + [
        {"id": cid, "key": key, "name": name, "color": color, "worldcover": codes, "rule": rule}
        for cid, key, name, color, codes, rule in COVER
    ]
    tables = {"water": WATER_TABLE, "relief": RELIEF_TABLE, "cover": cover_table,
              "notes": {"water": WATER_NOTE, "relief": RELIEF_NOTE, "cover": COVER_NOTE}}
    states_out = [{"fips": code[-2:], "abbr": abbr, "name": name, "code": code} for code, abbr, name in MUNICIPALITIES]
    counties_out = [{"geoid": z["code"], "zone": z["zone"], "name": z["name"], "name_ar": z["name_ar"], "short": short_name(z["name"]),
                     "state": MUNICIPALITIES[zone_muni[k]][1], "type": "zone"} for k, z in enumerate(zones)]
    projection = {**proj.to_dict(), **QA_ALBERS, "real_km_per_map_km": round(REAL_PER_MAP, 6)}
    write_web("world.json", {
        "version": 2, "grid": grid.to_dict(), "width": round(width, 1), "height": round(height, 1), "margin": MARGIN_KM,
        "projection": projection, "owner": owner, "county": county, "elev": elev, "elev_max": elev_max, "water": water,
        "relief": relief, "cover": cover, "pct": pct, "tables": tables, "states": states_out, "counties": counties_out,
        "rivers": [], "lakes": [], "spits": spits,
    })
    save_interim("_world", {
        "grid": grid.to_dict(), "projection": projection, "owner": owner, "county": county,
        "county_samples": county_samples, "states": [m[0] for m in MUNICIPALITIES], "counties": [z["code"] for z in zones],
        "zones": [z["zone"] for z in zones], "water": water, "cover": cover, "pct": pct, "elev": elev,
        "zones_without_hexes": unsampled,
    })


def check(web_dir) -> list[tuple[str, str]]:
    """Data-quality lines for world.json (pipeline check)."""
    import json

    path = web_dir / "world.json"
    if not path.exists():
        return [("NOTE", "world.json not built")]
    w = json.loads(path.read_text())
    out = []
    owner, county = w.get("owner") or [], w.get("county") or []
    land = sum(1 for o in owner if o >= 0)
    out.append(("PASS" if land else "NOTE", f"{land} Qatari land hexes of {len(owner)}"))
    zs = w.get("counties") or []
    with_hex = len({c for c in county if c >= 0})
    out.append(("NOTE", f"{with_hex} of {len(zs)} zones are the zone of at least one hex (the smallest old-town zones "
                        "share a hex with a neighbour; lenses use the 7 samples per hex)"))
    st = w.get("states") or []
    no_cells = [s.get("name") for k, s in enumerate(st) if not any(o == k for o in owner)]
    out.append(("NOTE" if no_cells else "PASS", f"{len(st)} municipalities" + (f"; without hexes: {no_cells}" if no_cells else ", all own hexes")))
    items = w.get("spits")
    if items is not None:
        bad = [k for k, it in enumerate(items) if not isinstance(it, dict) or not isinstance(it.get("rings"), list)
               or not all(isinstance(r, list) and len(r) >= 6 and len(r) % 2 == 0 for r in it["rings"])]
        out.append(("FAIL" if bad else "PASS", f"{len(items)} spits" + (f", {len(bad)} malformed" if bad else "")))
    return out
