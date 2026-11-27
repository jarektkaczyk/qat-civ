"""Roads, the Doha Metro and tram lines, ports and airports of Qatar on the hex map."""

from __future__ import annotations

import json
import math
from collections import Counter, defaultdict
from pathlib import Path

from ..core.geo import MapProjection
from ..core.hexgrid import HexGrid
from ..core.store import load_interim, load_interim_payload, write_web

REQUIRES = ["_world", "qa_osm_hot", "qa_osm_overpass", "qa_geo_cod"]
PRODUCES = ["infrastructure.json"]

SAMPLE_KM = 2.5
SITE_RINGS = 3

ROAD_CLASSES = [
    {"id": "motorway", "name": "Motorway and trunk road"},
    {"id": "primary", "name": "Primary and secondary road"},
]
RAIL_TIERS = [
    {"id": "metro", "name": "Doha Metro"},
    {"id": "tram", "name": "Tram and light rail"},
]

RULES = {
    "roads": (
        "Every motorway, trunk, primary and secondary road (with their links) in the OpenStreetMap export of "
        "2026-11-04. Motorways and trunk roads use the wide class; primary and secondary roads the narrow one. "
        "Each line is sampled every 0.2 km and snapped to neighbouring hex-centre links."
    ),
    "rail": (
        "Every railway=subway way (Doha Metro: Red, Green and Gold lines) in the first tier and every light_rail or "
        "tram way (Lusail tram, Education City tram, Msheireb tram) in the second tier, from OpenStreetMap."
    ),
    "ports": "The commercial seaports mapped in OpenStreetMap: Hamad Port, Mesaieed, Ras Laffan and Al Ruwais. Hamad Port, Mesaieed and Ras Laffan are also drawn as areas; Ras Laffan carries its docks, piers and breakwaters.",
    "airports": "Hamad International Airport and the former Doha International Airport, from OpenStreetMap, each drawn as its aerodrome area with its runways.",
}

def map_projection(config: dict) -> MapProjection:
    """Build the shifted map projection from the shared interim metadata."""
    return MapProjection(config["min_x"], config["max_y"], config["margin"], config.get("scale", 12.5))


def _axial(grid: HexGrid, cell: int) -> tuple[int, int]:
    col, row = grid.col_row(cell)
    return col - (row - (row & 1)) // 2, row


def _from_axial(grid: HexGrid, q: int, r: int) -> int:
    col = q + (r - (r & 1)) // 2
    if 0 <= col < grid.cols and 0 <= r < grid.rows:
        return grid.index(col, r)
    return -1


def hex_distance(grid: HexGrid, a: int, b: int) -> int:
    (q1, r1), (q2, r2) = _axial(grid, a), _axial(grid, b)
    return (abs(q1 - q2) + abs(r1 - r2) + abs((q1 + r1) - (q2 + r2))) // 2


def hex_walk(grid: HexGrid, a: int, b: int) -> list[int]:
    """Return the cells on the straight hex line from a to b, including both ends."""
    n = hex_distance(grid, a, b)
    if n <= 1:
        return [a, b] if a != b else [a]
    (q1, r1), (q2, r2) = _axial(grid, a), _axial(grid, b)
    out = []
    for i in range(n + 1):
        t = i / n
        x = q1 + (q2 - q1) * t + 1e-6
        z = r1 + (r2 - r1) * t + 1e-6
        y = -x - z
        rx, ry, rz = round(x), round(y), round(z)
        dx, dy, dz = abs(rx - x), abs(ry - y), abs(rz - z)
        if dx > dy and dx > dz:
            rx = -ry - rz
        elif dy <= dz:
            rz = -rx - ry
        cell = _from_axial(grid, rx, rz)
        if cell >= 0 and (not out or out[-1] != cell):
            out.append(cell)
    return out


def sample_cells(grid: HexGrid, pts: list[tuple[float, float]]) -> list[list[int]]:
    """Sample a projected line and return runs of distinct cells."""
    runs, run = [], []

    def add(x: float, y: float) -> None:
        cell = grid.cell_at(x, y)
        if cell >= 0 and (not run or run[-1] != cell):
            run.append(cell)

    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        steps = max(1, math.ceil(math.hypot(x1 - x0, y1 - y0) / SAMPLE_KM))
        for i in range(steps):
            t = i / steps
            add(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t)
    if pts:
        add(*pts[-1])
    if len(run) > 1:
        runs.append(run)
    return runs


def straighten(grid: HexGrid, run: list[int]) -> list[int]:
    """Remove corner-clipping detours that make a line zigzag between two rows."""
    out = []
    for cell in run:
        while len(out) >= 2 and cell in grid.neighbours(out[-2]):
            out.pop()
        if not out or out[-1] != cell:
            out.append(cell)
    return out


def links_of(grid: HexGrid, run: list[int]) -> list[tuple[int, int]]:
    if len(run) < 2:
        return []
    filled = [run[0]]
    for a, b in zip(run, run[1:]):
        filled.extend(hex_walk(grid, a, b)[1:])
    filled = straighten(grid, filled)
    out = []
    for a, b in zip(filled, filled[1:]):
        path = hex_walk(grid, a, b)
        for u, v in zip(path, path[1:]):
            if u != v:
                out.append((u, v) if u < v else (v, u))
    return out


def _route_key(name: str) -> tuple:
    digits = "".join(ch for ch in name if ch.isdigit())
    return (int(digits) if digits else 99999, name)


def _links(grid, proj, owner, lines, tier_of_line, name_of_line=None):
    out: dict[tuple[int, int], int] = {}
    names: dict[tuple[int, int], Counter] = defaultdict(Counter)
    for ln in lines:
        tier = tier_of_line(ln)
        if tier is None:
            continue
        pts = [proj(lon, lat) for lon, lat in ln["pts"]]
        nm = name_of_line(ln) if name_of_line else None
        for run in sample_cells(grid, pts):
            for pair in links_of(grid, run):
                a, b = pair
                if owner[a] < 0 and owner[b] < 0:
                    continue
                prev = out.get(pair, 9)
                if tier < prev:
                    out[pair] = tier
                    names[pair].clear()
                if tier == out.get(pair) and nm:
                    names[pair][nm] += 1
    return out, names


class Locator:
    """Place a lon/lat point: the nearest hex of Qatar and its zone and municipality."""

    def __init__(self, world):
        self.grid = HexGrid(**world["grid"])
        self.proj = map_projection(world["projection"])
        self.owner, self.county = world["owner"], world["county"]
        self.zones, self.states = world["counties"], world["states"]
        self.zone_nums = world["zones"]

    def nearest_land(self, cell, rings=SITE_RINGS):
        if cell < 0:
            return -1
        if self.owner[cell] >= 0:
            return cell
        seen, frontier = {cell}, [cell]
        for _ in range(rings):
            nxt = []
            for cur in frontier:
                for near in self.grid.neighbours(cur):
                    if near not in seen:
                        seen.add(near)
                        nxt.append(near)
            land = [n for n in nxt if self.owner[n] >= 0]
            if land:
                x, y = self.grid.center(*self.grid.col_row(cell))
                return min(land, key=lambda n: math.dist(self.grid.center(*self.grid.col_row(n)), (x, y)))
            frontier = nxt
        return -1

    def place(self, lon, lat, keep_water=False, rings=SITE_RINGS):
        x, y = self.proj(float(lon), float(lat))
        true = self.grid.cell_at(x, y)
        land = self.nearest_land(true, rings)
        if land < 0:
            return None
        cell = true if keep_water and true >= 0 else land
        k = self.county[land]
        st = self.owner[land]
        return {"x": round(x, 1), "y": round(y, 1), "cell": cell,
                "zone": self.zone_nums[k] if k >= 0 else None,
                "state": self.states[st]["abbr"] if st >= 0 else None}


PORTS = [  # name, OSM zone code that holds the polygon (the file leaves some ports unnamed), rule
    ("Hamad Port", "QAT005092651", "OSM sea_ports polygon 'New Doha Port' (Mesaieed Free Zone)"),
]


def build() -> None:
    osm = load_interim("qa_osm_hot")
    ov_payload = load_interim_payload("qa_osm_overpass")
    ov = ov_payload["data"]
    world = load_interim("_world")
    from .world import MUNICIPALITIES  # noqa: F401  (abbr order)

    grid = HexGrid(**world["grid"])
    proj = map_projection(world["projection"])
    owner = world["owner"]

    # world.json holds the unit lists the locator needs
    web = json.loads((Path(__file__).resolve().parents[2] / "web" / "data" / "world.json").read_text())
    web["zones"] = world["zones"]
    loc = Locator(web)

    rd = _links(grid, proj, owner, osm["roads"], lambda ln: 0 if ln["cls"] <= 1 else 1,
                lambda ln: ln.get("name"))
    roads = []
    for (a, b), cls in sorted(rd[0].items()):
        nm = rd[1][(a, b)].most_common(1)
        roads.append([a, b, cls, nm[0][0] if nm else None])

    lines_rail = []
    for el in ov["transit"]:
        if el["type"] != "way" or not el.get("geometry"):
            continue
        t = el.get("tags", {})
        lines_rail.append({"kind": t.get("railway"), "name": t.get("name"), "construction": t.get("construction"),
                           "pts": [[g["lon"], g["lat"]] for g in el["geometry"] if g]})
    rl = _links(grid, proj, owner, lines_rail, lambda ln: 0 if ln["kind"] == "subway" else 1 if ln["kind"] in ("light_rail", "tram") else None)
    rail = [[a, b, tier] for (a, b), tier in sorted(rl[0].items())]

    ports = []
    for k, p in enumerate(osm["ports"]):
        at = loc.place(p["lon"], p["lat"])
        if at is None:
            continue
        name = p["name"]
        if not name:
            zone = next((z for z in web["counties"] if z["geoid"] == p["zone_code"]), None)
            town = {"QAT005093": "Mesaieed", "QAT004079": "Al Ruwais"}.get((p["zone_code"] or "")[:9])
            name = f"Port of {town}" if town else None
        if name is None:
            continue
        name = {"New Doha Port": "Hamad Port"}.get(name, name)
        if name == "Qatar Economic Canal":
            continue
        ports.append({"id": f"port:{p['id']}", "name": name, "type": "seaport", "rank": len(ports) + 1,
                      "cargo_kt": None, "international_kt": None, "teu": None, "year": None, "status": "operating",
                      "operator": None, "ref": "https://www.openstreetmap.org/" + p["id"], **at})
    airports = []
    for a in osm["aerodromes"]:
        if a["name"] not in ("Hamad International Airport", "Doha International Airport"):
            continue
        at = loc.place(a["lon"], a["lat"])
        if at is None:
            continue
        airports.append({"id": f"airport:{a['id']}", "name": a["name"], "icao": {"Hamad International Airport": "OTHH", "Doha International Airport": "OTBD"}[a["name"]],
                         "iata": {"Hamad International Airport": "DOH", "Doha International Airport": "DIA"}[a["name"]],
                         "rank": len(airports) + 1, "passengers": None, "passengers_prev": None, "freight_t": None,
                         "year": None, "status": "operating" if a["name"].startswith("Hamad") else "closed to scheduled flights",
                         "ref": "https://www.openstreetmap.org/" + a["id"], **at})
    airports.sort(key=lambda a: a["name"] != "Hamad International Airport")
    for k, a in enumerate(airports):
        a["rank"] = k + 1

    # Areas and lines drawn as shapes: the aerodrome polygons with their runways, the port areas, the Ras Laffan docks and piers.
    def flat(pts):
        return [round(v, 2) for lon, lat in pts for v in proj(lon, lat)]

    def inside(ring, lon, lat):
        ins, j = False, len(ring) - 1
        for k in range(len(ring)):
            (xi, yi), (xj, yj) = ring[k], ring[j]
            if (yi > lat) != (yj > lat) and lon < (xj - xi) * (lat - yi) / (yj - yi) + xi:
                ins = not ins
            j = k
        return ins

    areas, lines = [], []
    wanted_air = {"Hamad International Airport": "airport:" , "Doha International Airport": "airport:"}
    for a in osm["aerodromes"]:
        if a["name"] in wanted_air and a.get("rings"):
            areas.append({"id": f"area:{a['id']}", "kind": "airport", "name": a["name"], "rings": [flat(r) for r in a["rings"]], "site": f"airport:{a['id']}"})
            for rw in osm["runways"]:
                mid = rw[len(rw) // 2]
                if any(inside(r, mid[0], mid[1]) for r in a["rings"]):
                    lines.append({"kind": "runway", "airport": a["name"], "pts": flat(rw)})
    for p in osm["ports"]:
        if not p.get("rings"):
            continue
        nm = {"New Doha Port": "Hamad Port"}.get(p["name"], p["name"])
        if not nm and (p["zone_code"] or "").startswith("QAT005093"):
            nm = "Port of Mesaieed"
        if nm in ("Hamad Port", "Port of Mesaieed"):
            areas.append({"id": f"area:{p['id']}", "kind": "port", "name": nm, "rings": [flat(r) for r in p["rings"]], "site": f"port:{p['id']}"})
    # Ras Laffan: the industrial city polygon (the largest industrial way), the docks, piers and breakwaters
    rl = ov["ras_laffan"]
    big = max((e for e in rl if e.get("tags", {}).get("landuse") == "industrial" and e.get("geometry")), key=lambda e: len(e["geometry"]), default=None)
    ras_site = None
    if big:
        ring = [(g["lon"], g["lat"]) for g in big["geometry"]]
        areas.append({"id": f"area:way/{big['id']}", "kind": "port", "name": "Ras Laffan Industrial City and port", "rings": [flat(ring)], "site": "port:ras_laffan"})
        ras_site = (sum(x for x, _ in ring) / len(ring), sum(y for _, y in ring) / len(ring))
    for e in rl:
        t = e.get("tags", {})
        geom = [(g["lon"], g["lat"]) for g in e.get("geometry") or []]
        if t.get("waterway") == "dock" and len(geom) >= 4:
            areas.append({"id": f"area:way/{e['id']}", "kind": "dock", "name": "Dock", "rings": [flat(geom)], "site": "port:ras_laffan"})
        elif t.get("man_made") in ("pier", "breakwater") and len(geom) >= 2:
            lines.append({"kind": t["man_made"], "pts": flat(geom)})
    if ras_site:
        at = loc.place(*ras_site, keep_water=False, rings=6)
        if at:
            ports.append({"id": "port:ras_laffan", "name": "Port of Ras Laffan", "type": "seaport", "rank": len(ports) + 1, "cargo_kt": None,
                          "international_kt": None, "teu": None, "year": None, "status": "operating", "operator": None,
                          "ref": f"https://www.openstreetmap.org/way/{big['id']}", **at})
    # The roads and rail as true lines (map km), drawn at every zoom by web/js/ext/sites. The hex links above remain for
    # the data files and for old consumers; the browser draws the lines instead, so roads do not wave between hexes.
    road_lines = []
    for rd_ in osm["roads"]:
        pts = flat([tuple(p) for p in rd_["pts"]])
        if len(pts) >= 4:
            road_lines.append({"cls": 0 if rd_["cls"] <= 1 else 1, "name": rd_.get("name"), "pts": pts})
    rail_lines = []
    for ln in lines_rail:
        if ln["kind"] in ("subway", "light_rail", "tram") and len(ln["pts"]) >= 2:
            rail_lines.append({"tier": 0 if ln["kind"] == "subway" else 1, "name": ln.get("name"), "pts": flat([tuple(p) for p in ln["pts"]])})
    write_web("infrastructure.json", {
        "version": 1,
        "vintage": {"roads": "OpenStreetMap export of 2026-11-04", "rail": ov_payload.get("vintage"),
                    "ports": "OpenStreetMap export of 2026-11-04", "airports": "OpenStreetMap export of 2026-11-04"},
        "sources": ["qa_osm_hot", "qa_osm_overpass"],
        "rules": RULES, "road_classes": ROAD_CLASSES, "rail_tiers": RAIL_TIERS,
        "roads": roads, "rail": rail, "ports": ports, "airports": airports, "areas": areas, "lines": lines, "road_lines": road_lines, "rail_lines": rail_lines, "totals": {},
    })
    print(f"    {len(roads)} road links, {len(rail)} rail links, {len(ports)} ports, {len(airports)} airports")


def check(web_dir) -> list[tuple[str, str]]:
    web_dir = Path(web_dir)
    path = web_dir / "infrastructure.json"
    if not path.exists():
        return [("NOTE", "infrastructure.json not built")]
    out = []
    fail = lambda message: out.append(("FAIL", f"infrastructure.json: {message}"))
    try:
        doc = json.loads(path.read_text())
        world = json.loads((web_dir / "world.json").read_text())
    except (OSError, ValueError) as exc:
        return [("FAIL", f"infrastructure.json: cannot read output: {exc}")]
    size = int(world["grid"]["cols"]) * int(world["grid"]["rows"])
    grid = HexGrid(**world["grid"])
    for key in ("version", "vintage", "sources", "rules", "roads", "rail", "ports", "airports"):
        if key not in doc:
            fail(f"missing key {key}")
    for label, rows in (("roads", doc.get("roads") or []), ("rail", doc.get("rail") or [])):
        bad = [row for row in rows if len(row) < 3 or not (0 <= row[0] < row[1] < size) or row[1] not in grid.neighbours(row[0])]
        if bad:
            fail(f"{len(bad)} malformed or non-neighbouring {label} links")
    for label in ("ports", "airports"):
        bad = [s.get("id") for s in doc.get(label) or [] if not isinstance(s.get("cell"), int) or not 0 <= s["cell"] < size]
        if bad:
            fail(f"{len(bad)} {label} have invalid cells")
    if not any(level == "FAIL" for level, _ in out):
        out.append(("PASS", f"infrastructure: {len(doc['roads'])} road links, {len(doc['rail'])} rail links, "
                            f"{len(doc['ports'])} ports, {len(doc['airports'])} airports"))
    return out
