"""OpenStreetMap exports of Qatar from the Humanitarian OpenStreetMap Team export service (HDX): roads, rail
stations, airports, sea ports, populated places and cultural places. Each feature carries the COD-AB zone code."""

from __future__ import annotations

import io
import json
import sqlite3
import struct
import tempfile
import zipfile

from ..core.geo import douglas_peucker_ll
from ..core.source import Source, SourceInfo

BASE = "https://production-raw-data-api.s3.amazonaws.com/ISO3/QAT"
THEMES = ["railways", "airports", "sea_ports", "populated_places", "cultural_places"]
ROADS = "roads/hotosm_qat_roads_osm_gpkg.zip"
ROAD_CLASSES = {"motorway": 0, "motorway_link": 0, "trunk": 1, "trunk_link": 1, "primary": 2, "primary_link": 2,
                "secondary": 3, "secondary_link": 3}
TOL_DEG = 0.00025  # about 28 m


def gpkg_lines(blob: bytes) -> list[list[tuple[float, float]]]:
    """Lines of a GeoPackage geometry blob (LineString or MultiLineString, 2D)."""
    flags = blob[3]
    env = {0: 0, 1: 32, 2: 48, 3: 48, 4: 64}.get((flags >> 1) & 7, 0)
    wkb = blob[8 + env:]
    end = "<" if wkb[0] == 1 else ">"
    gtype = struct.unpack(end + "I", wkb[1:5])[0] % 1000

    def line(buf, off):
        n = struct.unpack(end + "I", buf[off:off + 4])[0]
        pts = struct.unpack(end + f"{2 * n}d", buf[off + 4:off + 4 + 16 * n])
        return [(pts[2 * k], pts[2 * k + 1]) for k in range(n)], off + 4 + 16 * n

    if gtype == 2:
        pts, _ = line(wkb, 5)
        return [pts]
    if gtype == 5:
        n = struct.unpack(end + "I", wkb[5:9])[0]
        off, out = 9, []
        for _ in range(n):
            off += 5  # byte order + type of the member
            pts, off = line(wkb, off)
            out.append(pts)
        return out
    return []


def outer_rings(geom: dict) -> list[list[list[float]]]:
    """Outer rings (lon, lat) of a Polygon or MultiPolygon, rounded to 6 decimals (about 0.1 m)."""
    t, c = geom["type"], geom["coordinates"]
    polys = [c] if t == "Polygon" else c if t == "MultiPolygon" else []
    return [[[round(x, 6), round(y, 6)] for x, y, *_ in poly[0]] for poly in polys if poly]


def centroid(geom: dict) -> tuple[float, float] | None:
    t, c = geom["type"], geom["coordinates"]
    if t == "Point":
        return c[0], c[1]
    ring = c[0] if t == "Polygon" else c[0][0] if t == "MultiPolygon" else c if t == "LineString" else None
    if not ring:
        return None
    xs, ys = [p[0] for p in ring], [p[1] for p in ring]
    return (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2


class QaOsmHot(Source):
    info = SourceInfo(
        id="qa_osm_hot",
        title="OpenStreetMap exports of Qatar (HOT Export Tool on HDX)",
        publisher="OpenStreetMap contributors, exported by the Humanitarian OpenStreetMap Team",
        homepage="https://data.humdata.org/organization/hot",
        license="ODbL 1.0 (Open Database License). (c) OpenStreetMap contributors",
        description="Roads (motorway to secondary), rail and metro stations, airports, sea ports, populated places "
        "and cultural places of Qatar, exported on 2026-11-04.",
        used_for=["Road and rail layers", "Airports and sea ports", "Metro stations", "Town and place names"],
    )

    def _theme(self, t):
        return f"{t}/hotosm_qat_{t}_osm_geojson.zip"

    def fetch(self, force=False):
        for t in THEMES:
            self.download(f"{BASE}/{t}/hotosm_qat_{t}_osm_geojson.zip", self._theme(t), force=force, expect_binary=True)
        self.download(f"{BASE}/{ROADS}", ROADS, force=force, expect_binary=True)

    def _features(self, theme):
        with zipfile.ZipFile(self.raw_dir / self._theme(theme)) as zf:
            name = next(n for n in zf.namelist() if n.endswith(".geojson"))
            return json.loads(zf.read(name))["features"]

    def process(self):
        out = {}
        # roads
        roads = []
        with zipfile.ZipFile(self.raw_dir / ROADS) as zf, tempfile.TemporaryDirectory() as tmp:
            zf.extract("roads.gpkg", tmp)
            con = sqlite3.connect(f"{tmp}/roads.gpkg")
            marks = ",".join("?" * len(ROAD_CLASSES))
            for hw, name, name_en, name_ar, bridge, geom, zone in con.execute(
                    f"select highway, name, name_en, name_ar, bridge, geom, adm2_pcode from roads where highway in ({marks})",
                    list(ROAD_CLASSES)):
                for pts in gpkg_lines(geom):
                    pts = douglas_peucker_ll(pts, TOL_DEG)
                    if len(pts) >= 2:
                        roads.append({"cls": ROAD_CLASSES[hw], "hw": hw, "name": name_en or name,
                                      "name_ar": name_ar, "pts": [[round(x, 5), round(y, 5)] for x, y in pts]})
            con.close()
        out["roads"] = roads
        # stations
        stations = []
        for f in self._features("railways"):
            p = f["properties"]
            c = centroid(f["geometry"])
            if c and p.get("railway") == "station":
                stations.append({"id": p["id"], "name": p.get("name_en") or p.get("name_latin") or p.get("name"),
                                 "name_ar": p.get("name_ar") or p.get("name"), "lon": round(c[0], 5), "lat": round(c[1], 5),
                                 "zone_code": p.get("adm2_pcode")})
        out["stations"] = stations
        # airports: aerodromes and runways
        aerodromes, runways = [], []
        for f in self._features("airports"):
            p = f["properties"]
            c = centroid(f["geometry"])
            if p.get("aeroway") == "aerodrome" and c:
                aerodromes.append({"id": p["id"], "name": p.get("name_en") or p.get("name_latin") or p.get("name"),
                                   "name_ar": p.get("name_ar") or p.get("name"), "lon": round(c[0], 5),
                                   "lat": round(c[1], 5), "zone_code": p.get("adm2_pcode"),
                                   "rings": outer_rings(f["geometry"])})
            elif p.get("aeroway") == "runway" and f["geometry"]["type"] == "LineString":
                runways.append([[round(x, 5), round(y, 5)] for x, y, *_ in f["geometry"]["coordinates"]])
        out["aerodromes"], out["runways"] = aerodromes, runways
        # sea ports
        ports = []
        for f in self._features("sea_ports"):
            p = f["properties"]
            c = centroid(f["geometry"])
            if c:
                ports.append({"id": p["id"], "name": p.get("name") or p.get("name_latin"), "lon": round(c[0], 5),
                              "lat": round(c[1], 5), "zone_code": p.get("adm2_pcode"), "rings": outer_rings(f["geometry"])})
        out["ports"] = ports
        # populated places (place=* nodes with names)
        places = []
        for f in self._features("populated_places"):
            p = f["properties"]
            if f["geometry"]["type"] == "Point" and p.get("place") and (p.get("name_latin") or p.get("name")):
                c = f["geometry"]["coordinates"]
                places.append({"id": p["id"], "name": p.get("name_en") or p.get("name_latin") or p.get("name"),
                               "name_ar": p.get("name_ar") or p.get("name"), "place": p["place"],
                               "population": p.get("population"), "lon": round(c[0], 5), "lat": round(c[1], 5),
                               "zone_code": p.get("adm2_pcode")})
        out["places"] = places
        # cultural places: museums, forts, ruins, archaeological sites, castles, monuments
        sites = []
        for f in self._features("cultural_places"):
            p = f["properties"]
            kind = p.get("historic") if p.get("historic") in ("fort", "castle", "archaeological_site", "monument", "memorial") \
                else "museum" if p.get("tourism") == "museum" else None
            c = centroid(f["geometry"])
            if kind and c and (p.get("name_en") or p.get("name_latin") or p.get("name")):
                sites.append({"id": p["id"], "kind": kind, "name": p.get("name_en") or p.get("name_latin") or p.get("name"),
                              "name_ar": p.get("name_ar") or p.get("name"), "lon": round(c[0], 5), "lat": round(c[1], 5),
                              "zone_code": p.get("adm2_pcode")})
        out["sites"] = sites
        print("    " + ", ".join(f"{len(v)} {k}" for k, v in out.items()))
        return {"vintage": "OpenStreetMap, HOT export of 2026-11-04",
                "_files": [self._theme(t) for t in THEMES] + [ROADS], **out}
