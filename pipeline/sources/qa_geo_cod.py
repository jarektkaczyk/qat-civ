"""Qatar administrative boundaries (OCHA COD-AB, source: Planning and Statistics Authority): municipalities, zones and districts."""

from __future__ import annotations

import io
import json
import re
import zipfile

from ..core.geo import douglas_peucker_ll, geojson_rings
from ..core.source import Source, SourceInfo

URL = ("https://data.humdata.org/dataset/6a84f3b8-41cd-4769-a61f-6dbd5f61bd05/resource/"
       "1955adf8-4e4a-4a87-b3f0-0fbe6e761ca9/download/qat_admin_boundaries.geojson.zip")
ZIP = "qat_admin_boundaries.geojson.zip"
TOL_DEG = 0.00012  # about 13 m: keeps zone shapes, drops the vertex density of the 2015 survey


def _simplify(rings):
    out = []
    for r in rings:
        pts = douglas_peucker_ll(r + r[:1], TOL_DEG)[:-1]
        if len(pts) >= 3:
            out.append(pts)
    return out


class QaGeoCod(Source):
    info = SourceInfo(
        id="qa_geo_cod",
        title="Qatar subnational administrative boundaries (COD-AB v02)",
        publisher="OCHA Middle East and North Africa, from the Planning and Statistics Authority (Qatar)",
        homepage="https://data.humdata.org/dataset/cod-ab-qat",
        license="CC BY-IGO (Creative Commons Attribution for Intergovernmental Organisations)",
        description="Outlines of the 8 municipalities, the 91 statistical zones (numbered 1 to 98, plus one numbered 99 with no census record) and the 781 "
        "districts, as reviewed by OCHA on 30 April 2024 (boundaries created 30 November 2015). Zone numbers join "
        "the zone tables of the national open-data portal.",
        used_for=["Municipality and zone outlines", "Which zone and municipality each hex belongs to"],
    )

    def fetch(self, force=False):
        self.download(URL, ZIP, force=force, expect_binary=True)

    def process(self):
        zf = zipfile.ZipFile(self.raw_dir / ZIP)

        def feats(name):
            return json.loads(zf.read(name))["features"]

        municipalities = []
        for f in feats("qat_admin1.geojson"):
            p = f["properties"]
            municipalities.append({"code": p["adm1_pcode"], "name": p["adm1_name"], "name_ar": p["adm1_name1"],
                                   "area_km2": round(p["area_sqkm"], 1), "rings": _simplify(geojson_rings(f["geometry"]))})
        zones = []
        for f in feats("qat_admin2.geojson"):
            p = f["properties"]
            m = re.search(r"(\d+)\s*$", p["adm2_name"])
            num = int(m.group(1)) if m else None
            name = re.sub(r"\s*\d+\s*$", "", p["adm2_name"]).strip()
            if name in ("", "Zone"):
                name = f"Zone {num}"
            name_ar = re.sub(r"\s*\d+\s*$", "", p["adm2_name1"] or "").strip() or None
            zones.append({"code": p["adm2_pcode"], "zone": num, "name": name, "name_ar": name_ar,
                          "municipality": p["adm1_pcode"], "area_km2": round(p["area_sqkm"], 2),
                          "rings": _simplify(geojson_rings(f["geometry"]))})
        districts = []
        for f in feats("qat_admin3.geojson"):
            p = f["properties"]
            c = geojson_rings(f["geometry"])
            districts.append({"code": p["adm3_pcode"], "name": re.sub(r"\s*\d+\s*$", "", p["adm3_name"]).strip(),
                              "name_ar": p["adm3_name1"], "zone_code": p["adm2_pcode"],
                              "area_km2": round(p["area_sqkm"], 3),
                              "lon": round(p["center_lon"], 5), "lat": round(p["center_lat"], 5)})
        print(f"    {len(municipalities)} municipalities, {len(zones)} zones, {len(districts)} districts")
        return {
            "vintage": "COD-AB v02, reviewed 2024-04-30, boundaries of 2015-11-30",
            "_files": [ZIP],
            "municipalities": municipalities,
            "zones": zones,
            "districts": districts,
        }
