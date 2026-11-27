"""OpenStreetMap land polygons (osmdata.openstreetmap.de): the coastline of Qatar and its neighbours as it is mapped today."""

from __future__ import annotations

import struct
import zipfile

from ..core.geo import QA_LAT, QA_LON, douglas_peucker_ll
from ..core.source import Source, SourceInfo

URL = "https://osmdata.openstreetmap.de/download/land-polygons-complete-4326.zip"
ZIP = "land-polygons-complete-4326.zip"
PAD = 0.5  # degrees around the map window
TOL_DEG = 0.00003  # about 3 m: keeps the fronds of The Pearl and the runways of Hamad International


def iter_polygons(fh):
    """(bbox, rings) of every polygon record of a shapefile stream; rings are lists of (lon, lat)."""
    head = fh.read(100)
    if len(head) < 100:
        return
    while True:
        rec = fh.read(8)
        if len(rec) < 8:
            return
        _, clen = struct.unpack(">ii", rec)
        body = fh.read(2 * clen)
        st = struct.unpack("<i", body[:4])[0]
        if st != 5:
            continue
        bbox = struct.unpack("<4d", body[4:36])
        yield bbox, body


def parse_rings(body):
    nparts, npts = struct.unpack("<ii", body[36:44])
    starts = list(struct.unpack(f"<{nparts}i", body[44:44 + 4 * nparts])) + [npts]
    p0 = 44 + 4 * nparts
    coords = struct.unpack(f"<{2 * npts}d", body[p0:p0 + 16 * npts])
    return [[(coords[2 * k], coords[2 * k + 1]) for k in range(starts[j], starts[j + 1])] for j in range(nparts)]


def clip_ring(ring, x0, y0, x1, y1):
    """Sutherland-Hodgman clip of a closed ring (first point repeated) to a rectangle."""
    pts = ring[:-1] if ring[0] == ring[-1] else ring
    for edge in range(4):
        if not pts:
            break
        out = []
        n = len(pts)
        for k in range(n):
            cur, prev = pts[k], pts[k - 1]
            if edge == 0:
                ci, pi = cur[0] >= x0, prev[0] >= x0
                cross = lambda a, b: (x0, a[1] + (b[1] - a[1]) * (x0 - a[0]) / (b[0] - a[0]))
            elif edge == 1:
                ci, pi = cur[0] <= x1, prev[0] <= x1
                cross = lambda a, b: (x1, a[1] + (b[1] - a[1]) * (x1 - a[0]) / (b[0] - a[0]))
            elif edge == 2:
                ci, pi = cur[1] >= y0, prev[1] >= y0
                cross = lambda a, b: (a[0] + (b[0] - a[0]) * (y0 - a[1]) / (b[1] - a[1]), y0)
            else:
                ci, pi = cur[1] <= y1, prev[1] <= y1
                cross = lambda a, b: (a[0] + (b[0] - a[0]) * (y1 - a[1]) / (b[1] - a[1]), y1)
            if ci:
                if not pi:
                    out.append(cross(prev, cur))
                out.append(cur)
            elif pi:
                out.append(cross(prev, cur))
        pts = out
    return pts + pts[:1] if pts else []


class QaOsmLand(Source):
    info = SourceInfo(
        id="qa_osm_land",
        title="OpenStreetMap land polygons (complete, WGS84)",
        publisher="OpenStreetMap contributors, processed by FOSSGIS e.V. (osmdata.openstreetmap.de)",
        homepage="https://osmdata.openstreetmap.de/data/land-polygons.html",
        license="ODbL 1.0 (Open Database License). (c) OpenStreetMap contributors",
        description="Land polygons made from the OpenStreetMap coastline: the peninsula, Bahrain and the Saudi and UAE "
        "coasts, with reclaimed land such as The Pearl, Gewan Island, the Qetaifan islands, Lusail and the whole of Hamad "
        "International Airport and Hamad Port. The hex map takes land and sea from it, and the coast is drawn over the hexes "
        "as a vector at close zoom.",
        used_for=["Land and sea of every hex", "Coastline drawn at close zoom", "Small reclaimed islands"],
    )

    def fetch(self, force=False):
        self.download(URL, ZIP, force=force, expect_binary=True)

    def process(self):
        x0, y0, x1, y1 = QA_LON[0] - PAD, QA_LAT[0] - PAD, QA_LON[1] + PAD, QA_LAT[1] + PAD
        polys = []
        with zipfile.ZipFile(self.raw_dir / ZIP) as zf:
            name = next(n for n in zf.namelist() if n.endswith(".shp"))
            with zf.open(name) as fh:
                for (bx0, by0, bx1, by1), body in iter_polygons(fh):
                    if bx1 < x0 or bx0 > x1 or by1 < y0 or by0 > y1:
                        continue
                    rings = []
                    for r in parse_rings(body):
                        xs = [p[0] for p in r]
                        ys = [p[1] for p in r]
                        if min(xs) < x0 or max(xs) > x1 or min(ys) < y0 or max(ys) > y1:
                            r = clip_ring(r, x0, y0, x1, y1)
                            if len(r) < 4:
                                continue
                        pts = douglas_peucker_ll(r, TOL_DEG)
                        if len(pts) >= 4:
                            rings.append([[round(x, 6), round(y, 6)] for x, y in pts])
                    if rings:
                        polys.append(rings)
        with zipfile.ZipFile(self.raw_dir / ZIP) as zf:
            y, m, d = zf.getinfo(name).date_time[:3]
        day = f"{y:04d}-{m:02d}-{d:02d}"
        print(f"    {len(polys)} land polygons in the window")
        return {"vintage": f"OpenStreetMap land polygons, file dated {day}", "_files": [ZIP], "polygons": polys}
